"""Motor de diagnóstico: roda as regras, aplica confirmação, respeita suas decisões, registra e
monta o relatório. NUNCA altera o Windows: não chama nada que escreva no sistema.

• "Nada encontrado" e "não há evidência suficiente" são resultados VÁLIDOS (relatorio.tudo_certo).
• Uma regra com defeito vira "não avaliado (erro interno)" — as outras seguem.
• Sem o diagnostico.db, o motor funciona sem memória (sem confirmação entre aberturas e sem
  decisões), e o relatório diz isso.
"""

import platform
import time
from dataclasses import dataclass, field

from core.inteligencia import regras as _regras
from core.inteligencia.modelo import (ACHADO, INFORMATIVO, MANUTENCAO, NADA, NAO_AVALIADO, OBSERVANDO, PREFERENCIA,
                                      PROBLEMA, Resultado)
from core.inteligencia.registro import Memoria, Registro, RegistroIndisponivel

ABERTURA_ATUAL = time.time()          # identifica esta abertura do app (confirmação de regras de estado)

IGNORAR, ADIAR, SILENCIAR, REATIVAR, REAPARECEU, EXPIROU = (
    "ignorar", "adiar", "silenciar", "reativar", "reapareceu", "expirou")


@dataclass
class Relatorio:
    recomendacoes: list = field(default_factory=list)    # problemas e manutenções visíveis (mais grave primeiro)
    preferencias: list = field(default_factory=list)
    informacoes: list = field(default_factory=list)
    observando: list = field(default_factory=list)
    nao_avaliadas: list = field(default_factory=list)
    sem_achados: list = field(default_factory=list)      # verificado e nada encontrado
    ignoradas: list = field(default_factory=list)
    adiadas: list = field(default_factory=list)
    silenciadas: list = field(default_factory=list)
    bloqueadas: list = field(default_factory=list)       # aprendizado: resultado anterior sem efeito
    voltaram: dict = field(default_factory=dict)         # chave -> o que mudou
    saude_armazenamento: list = field(default_factory=list)
    regras_avaliadas: list = field(default_factory=list)
    tudo_certo: bool = False
    mensagem: str = ""
    registro: dict = field(default_factory=dict)
    recuperacao: dict | None = None
    custo_ms: float = 0.0

    def todos(self) -> list[Resultado]:
        return (self.recomendacoes + self.preferencias + self.informacoes + self.observando + self.nao_avaliadas +
                self.sem_achados + self.ignoradas + self.adiadas + self.silenciadas + self.bloqueadas)


def motivo_de(r: Resultado) -> dict:
    """Retrato completo de por que algo foi apontado (guardado no registro e nas ações)."""
    return {"situacao": r.situacao, "nivel": r.nivel, "tipo": r.tipo, "titulo": r.titulo, "resumo": r.resumo,
            "evidencias": [{"texto": e.texto, "origem": e.origem} for e in r.evidencias],
            "alternativa": r.alternativa, "retrato": r.retrato}


def condicoes_do_pc(fatos) -> dict:
    """Condições em que um resultado foi observado (para o aprendizado não generalizar demais)."""
    inv = fatos.inventario
    return {"cpu": getattr(getattr(inv, "cpu", None), "nome", None),
            "gpus": sorted(g.nome for g in getattr(inv, "gpus_reais", []) or []),
            "windows": platform.version()}


class Motor:
    def __init__(self, registro: Registro | None = None, abertura: float | None = None, lista_regras=None):
        self.registro = registro or Registro()
        self.abertura = abertura or ABERTURA_ATUAL
        self.regras = lista_regras or _regras.REGRAS
        self._por_id = {r.id: r for r in self.regras}

    # =========================================================== avaliar
    def avaliar(self, fatos) -> Relatorio:
        t0 = time.perf_counter()
        rel = Relatorio()
        self.registro.abrir()
        rel.registro = dict(self.registro.status)
        rel.recuperacao = self.registro.recuperacao
        mem, execucao = Memoria(disponivel=False), None
        if self.registro.disponivel:
            try:
                execucao = self.registro.nova_execucao(self.abertura)
                mem = self.registro.memoria(fatos.agora)
            except Exception as e:
                rel.registro = {"modo": "indisponivel", "avisos": [f"{type(e).__name__}: {e}"]}
                mem, execucao = Memoria(disponivel=False), None

        resultados: list[tuple] = []
        for regra in self.regras:
            rel.regras_avaliadas.append(regra.id)
            try:
                rs = regra.avaliar(fatos, mem) or []
            except Exception as e:                    # defeito numa regra não derruba o motor
                rs = [Resultado(regra.id, "*", NAO_AVALIADO, motivo=f"erro interno ao avaliar: {type(e).__name__}: {e}")]
            for r in rs:
                r.titulo = r.titulo or regra.nome
                resultados.append((regra, r))

        eventos, processados = [], []
        condicoes = condicoes_do_pc(fatos)
        for regra, r in resultados:
            ant = mem.achados.get(r.chave)
            ativo_antes = bool(ant and ant.get("ativo") and ant.get("situacao") in (ACHADO, OBSERVANDO))
            aberturas = 0
            if r.situacao in (ACHADO, OBSERVANDO):
                if ativo_antes and ant.get("ultima_execucao") == execucao:
                    aberturas = ant.get("aberturas") or 1          # mesma abertura: não conta de novo
                else:
                    aberturas = (ant.get("aberturas") or 0) + 1 if ativo_antes else 1
                if r.situacao == ACHADO and aberturas < r.confirmar_aberturas and mem.disponivel:
                    r.situacao = OBSERVANDO
                    r.motivo = "confirma na próxima abertura do app (descarta uma leitura errada momentânea)"
                if r.situacao == ACHADO and aberturas < r.confirmar_aberturas and not mem.disponivel:
                    r.situacao = OBSERVANDO
                    r.motivo = "sem o registro de diagnósticos não dá para confirmar entre aberturas"
                if not ativo_antes:            # o MOTIVO ORIGINAL fica guardado (eventos só acrescentam)
                    eventos.append((fatos.agora, r.chave, "apareceu", motivo_de(r)))
                elif ant.get("situacao") != r.situacao or ant.get("nivel") != r.nivel:
                    eventos.append((fatos.agora, r.chave, "mudou", {"de": [ant.get("situacao"), ant.get("nivel")],
                                                                     "para": [r.situacao, r.nivel]}))
                elif (r.gravidade or 0) > (ant.get("gravidade") or 0):
                    eventos.append((fatos.agora, r.chave, "piorou", {"de": ant.get("gravidade"), "para": r.gravidade}))
            processados.append((regra, r, aberturas))

        vistos = {r.chave for _g, r, _a in processados if r.situacao in (ACHADO, OBSERVANDO)}
        # Achado anterior que não apareceu agora:
        #  • a regra disse "nada" para o MESMO objeto → resolvido (e decisões antigas expiram: se voltar, é nova situação);
        #  • a regra não conseguiu avaliar (sensor falhou) → mantém como estava (uma falha não "resolve" nada);
        #  • o objeto sumiu (disco removido etc.) → sai da lista, sem mexer nas decisões.
        resolvidos_expirar = []
        for chave, ant in mem.achados.items():
            if not ant.get("ativo") or chave in vistos:
                continue
            regra_id = chave.split("|", 1)[0]
            da_regra = [r for _g, r, _a in processados if r.regra == regra_id]
            if any(r.chave == chave and r.situacao == NADA for r in da_regra):
                eventos.append((fatos.agora, chave, "resolvido", {"titulo": ant.get("titulo")}))
                if (mem.decisoes.get(chave) or {}).get("decisao") in (IGNORAR, SILENCIAR, ADIAR):
                    resolvidos_expirar.append(chave)
            elif any(r.situacao == NAO_AVALIADO for r in da_regra) or not da_regra:
                vistos.add(chave)                       # sem leitura agora: não conclui nada
            else:
                eventos.append((fatos.agora, chave, "sumiu", {"titulo": ant.get("titulo")}))

        reapareceram = []
        for regra, r, _a in processados:
            self._classificar(rel, regra, r, mem, fatos, condicoes, reapareceram)

        if execucao is not None:
            try:
                self.registro.salvar(execucao, fatos.agora, [(r, a) for _g, r, a in processados], vistos, eventos)
                for chave, retrato, texto in reapareceram:
                    self.registro.registrar_decisao(chave, REAPARECEU, texto, retrato, t=fatos.agora)
                for chave in resolvidos_expirar:
                    self.registro.registrar_decisao(chave, EXPIROU, "o problema foi resolvido", None, t=fatos.agora)
            except Exception as e:
                rel.registro.setdefault("avisos", []).append(f"não foi possível registrar esta avaliação: {e}")

        rel.recomendacoes.sort(key=lambda r: -(r.gravidade or 0))
        rel.tudo_certo = not rel.recomendacoes
        rel.mensagem = self._mensagem(rel)
        rel.custo_ms = round((time.perf_counter() - t0) * 1000, 1)
        return rel

    def _classificar(self, rel: Relatorio, regra, r: Resultado, mem: Memoria, fatos, condicoes, reapareceram):
        if r.area_saude is not None:
            rel.saude_armazenamento.append(dict(r.area_saude, chave=r.chave, silenciado=False))
        if r.situacao == NADA:
            rel.sem_achados.append(r)
            return
        if r.situacao == NAO_AVALIADO:
            rel.nao_avaliadas.append(r)
            return
        if r.situacao == OBSERVANDO:
            rel.observando.append(r)
            return
        # ---- ACHADO: aprendizado e suas decisões
        if any(a["regra"] == r.regra and a["veredito"] in ("sem_efeito", "piorou")
               and all(condicoes.get(k) == v for k, v in (a["condicoes"] or {}).items()) for a in mem.aprendizado):
            r.motivo = "não recomendado de novo: numa vez anterior, nas mesmas condições, não teve efeito ou piorou"
            rel.bloqueadas.append(r)
            return
        dec = mem.decisoes.get(r.chave)
        tipo_dec = dec["decisao"] if dec else None
        if tipo_dec in (IGNORAR, SILENCIAR):
            mudou, texto = regra.relevante(dec.get("retrato") or {}, r.retrato)
            if mudou:                                 # volta UMA vez, dizendo o que mudou
                rel.voltaram[r.chave] = texto
                reapareceram.append((r.chave, r.retrato, texto))
            elif tipo_dec == IGNORAR:
                rel.ignoradas.append(r)
                return
            else:                                     # silenciado: some dos avisos, fica na área de saúde
                for linha in rel.saude_armazenamento:
                    if linha["chave"] == r.chave:
                        linha["silenciado"] = True
                rel.silenciadas.append(r)
                return
        elif tipo_dec == ADIAR and dec.get("ate") and fatos.agora < dec["ate"]:
            rel.adiadas.append(r)
            return
        {PROBLEMA: rel.recomendacoes, MANUTENCAO: rel.recomendacoes, PREFERENCIA: rel.preferencias,
         INFORMATIVO: rel.informacoes}.get(r.tipo, rel.informacoes).append(r)

    @staticmethod
    def _mensagem(rel: Relatorio) -> str:
        nao = len({r.regra for r in rel.nao_avaliadas})
        partes = []
        if rel.tudo_certo:
            if rel.sem_achados or rel.informacoes or rel.preferencias:
                partes.append("Nenhum problema encontrado.")
            else:
                partes.append("Não há evidência suficiente para recomendar nenhuma mudança.")
            n_ok = len({r.regra for r in rel.sem_achados})
            if n_ok:
                partes.append(f"{n_ok} verificação(ões) sem achados")
        else:
            partes.append(f"{len(rel.recomendacoes)} recomendação(ões).")
        if rel.observando:
            partes.append(f"{len(rel.observando)} em observação (ainda faltam dados)")
        if nao:
            partes.append(f"{nao} regra(s) com partes não avaliadas (veja o motivo de cada uma)")
        if rel.registro.get("modo") == "indisponivel":
            partes.append("registro de diagnósticos indisponível: sem memória entre aberturas")
        return partes[0] + (" " + "; ".join(partes[1:]) + "." if len(partes) > 1 else "")

    # ======================================================== suas decisões
    def _retrato_atual(self, chave: str) -> dict:
        m = self.registro.memoria(time.time())
        return (m.achados.get(chave) or {}).get("retrato") or {}

    def ignorar(self, chave: str, motivo: str | None = None):
        self.registro.abrir()
        self.registro.registrar_decisao(chave, IGNORAR, motivo, self._retrato_atual(chave))

    def adiar(self, chave: str, dias: int = 7, agora: float | None = None):
        self.registro.abrir()
        agora = agora or time.time()
        self.registro.registrar_decisao(chave, ADIAR, None, self._retrato_atual(chave), ate=agora + dias * 86400)

    def silenciar(self, chave: str):
        regra = self._por_id.get(chave.split("|", 1)[0])
        if not regra or not regra.silenciavel:
            raise ValueError("só os avisos de saúde do disco podem ser silenciados")
        self.registro.abrir()
        self.registro.registrar_decisao(chave, SILENCIAR, None, self._retrato_atual(chave))

    def reativar(self, chave: str):
        self.registro.abrir()
        self.registro.registrar_decisao(chave, REATIVAR, None, None)


def avaliar_agora(motor: Motor | None = None):
    """Coleta real (só leitura) + avaliação. Retorna (relatorio, fatos)."""
    from core.inteligencia.fatos import coletar
    fatos = coletar()
    return (motor or Motor()).avaliar(fatos), fatos


__all__ = ["Motor", "Relatorio", "RegistroIndisponivel", "avaliar_agora", "IGNORAR", "ADIAR", "SILENCIAR", "REATIVAR"]
