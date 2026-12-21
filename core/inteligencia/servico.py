"""O motor de diagnóstico dentro do app (Etapa 4b): assíncrono, econômico e à prova de falhas.

Quando avalia:
• 1 avaliação completa alguns segundos DEPOIS de abrir (nunca atrasa a abertura nem trava a tela);
• depois de um lote aplicado/desfeito (por qualquer aba ou pelo Histórico): recoleta só o que pode
  ter mudado (energia, pendências, TRIM, espaço) e reaproveita o resto;
• depois de uma decisão sua (ignorar, adiar...): só reclassifica, sem consultar o Windows;
• quando há dados novos de memória/espaço (no máximo a cada 30 min, e só se houver ≥ 30 min novos);
• quando você clica em "Verificar agora".
Consultas caras (discos, registros do otimizador) ficam em cache e são as mesmas que a aba
Armazenamento usa — nada é consultado duas vezes.

Uma ação aplicada a partir de uma recomendação passa pelo fluxo NORMAL (ponto de restauração,
backup do original, sessão no Histórico V2). Aqui só registramos o vínculo (sessão ↔ recomendação)
e acompanhamos o resultado. Desfazer continua sendo pelo Histórico.
"""

import threading
import time

from core import aplicador
from core.inteligencia import fatos as _fatos
from core.inteligencia import resultados as RS
from core.inteligencia.motor import Motor, condicoes_do_pc, motivo_de

ATRASO_INICIAL_S = 8
INTERVALO_VERIFICACAO_S = 300        # checagem barata (só conta linhas no metricas.db)
REAVALIAR_DADOS_NOVOS_S = 1800
MINUTOS_NOVOS_MIN = 30
PARTES_APOS_LOTE = ["energia", "pendentes_app", "reinicio", "trim", "volumes"]
_TUDO = "tudo"


class Servico:
    def __init__(self, motor: Motor | None = None, coletor=None, relogio=time.time):
        self.motor = motor or Motor()
        self._coletor = coletor or _fatos.coletar
        self._relogio = relogio
        self._lock = threading.RLock()
        self._ouvintes: list = []
        self._parar = threading.Event()
        self._rodando = False
        self._pendente = None                       # pedido que chegou durante uma avaliação
        self._acoes_previstas: dict[str, dict] = {}  # ajuste -> recomendação que o motivou
        self._ocioso = threading.Event()
        self._ocioso.set()
        self.relatorio = None
        self.fatos = None
        self.estado = "parado"                      # parado | aguardando | avaliando | pronto | erro
        self.erro: str | None = None
        self.ultima: float | None = None
        self.custo = {"ultima_s": None, "ultima_cpu_ms": None, "completas": 0, "parciais": 0, "so_reclassificar": 0}

    # ========================================================= ciclo de vida
    def iniciar(self, atraso: float = ATRASO_INICIAL_S):
        if self._ao_terminar_lote not in aplicador.OUVINTES:
            aplicador.OUVINTES.append(self._ao_terminar_lote)
        self.estado = "aguardando"
        threading.Thread(target=self._laco, args=(atraso,), name="diagnostico", daemon=True).start()

    def parar(self):
        self._parar.set()
        if self._ao_terminar_lote in aplicador.OUVINTES:
            aplicador.OUVINTES.remove(self._ao_terminar_lote)

    def _laco(self, atraso):
        if self._parar.wait(atraso):
            return
        self._executar(None)
        while not self._parar.wait(INTERVALO_VERIFICACAO_S):
            try:
                if self._ha_dados_novos():
                    self._executar(["metricas", "volumes"])
            except Exception:
                pass

    def _ha_dados_novos(self) -> bool:
        from core import metricas
        if self.ultima is None or self._relogio() - self.ultima < REAVALIAR_DADOS_NOVOS_S:
            return False
        novos = metricas.consultar("ram.uso", self._relogio() - self.ultima, self._relogio())
        return len(novos) >= MINUTOS_NOVOS_MIN

    # ============================================================ ouvintes
    def assinar(self, fn):
        if fn not in self._ouvintes:
            self._ouvintes.append(fn)

    def cancelar(self, fn):
        if fn in self._ouvintes:
            self._ouvintes.remove(fn)

    def _avisar(self):
        for fn in list(self._ouvintes):
            try:
                fn(self)
            except Exception:
                pass

    # ============================================================ avaliar
    def solicitar(self, partes=None):
        """partes=None: coleta completa · lista: só essas partes · []: só reclassificar."""
        with self._lock:
            if self._rodando:
                self._juntar_pendente(partes)
                return
            self._rodando = True
            self._ocioso.clear()
        threading.Thread(target=self._executar, args=(partes, True), name="diagnostico", daemon=True).start()

    def verificar_agora(self):
        from core import detalhes
        detalhes.limpar_cache()
        self.solicitar(None)

    def aguardar(self, timeout: float = 60) -> bool:
        """Testes: espera terminar o que estiver em andamento."""
        return self._ocioso.wait(timeout)

    def _juntar_pendente(self, partes):
        if partes is None or self._pendente == _TUDO:
            self._pendente = _TUDO
        else:
            self._pendente = sorted(set(self._pendente or []) | set(partes))

    def _executar(self, partes, ja_reservado: bool = False):
        if not ja_reservado:
            with self._lock:
                if self._rodando:
                    self._juntar_pendente(partes)
                    return
                self._rodando = True
                self._ocioso.clear()
        try:
            while True:
                self.estado = "avaliando"
                self._avisar()
                t0, c0 = time.perf_counter(), time.thread_time()
                base = None if partes is None else self.fatos
                if base is None:
                    partes = None
                f = self._coletor(partes=partes, base=base)
                rel = self.motor.avaliar(f)
                try:
                    self._acompanhar_acoes(rel, f)
                except Exception as e:
                    rel.registro.setdefault("avisos", []).append(f"acompanhamento de ações falhou: {e}")
                with self._lock:
                    self.fatos, self.relatorio, self.erro = f, rel, None
                    self.ultima = self._relogio()
                    self.custo["ultima_s"] = round(time.perf_counter() - t0, 2)
                    self.custo["ultima_cpu_ms"] = round((time.thread_time() - c0) * 1000)
                    chave = "completas" if partes is None else ("so_reclassificar" if partes == [] else "parciais")
                    self.custo[chave] += 1
                    self.estado = "pronto"
                    proximo, self._pendente = self._pendente, None
                self._avisar()
                if proximo is None:
                    break
                partes = None if proximo == _TUDO else proximo
        except Exception as e:
            self.estado, self.erro = "erro", f"{type(e).__name__}: {e}"
            self._avisar()
        finally:
            with self._lock:
                self._rodando = False
                self._ocioso.set()

    # ============================================================ decisões
    def decidir(self, tipo: str, chave: str, motivo: str | None = None, **kw):
        """ignorar / adiar / silenciar / reativar. Grava e reclassifica (sem consultar o Windows)."""
        fn = getattr(self.motor, tipo)
        fn(chave, motivo, **kw) if tipo == "ignorar" else fn(chave, **kw)
        self.solicitar([])

    # ======================================================= ações e resultados
    def preparar_acao(self, r):
        """Chamado ANTES de aplicar o ajuste de uma recomendação (o vínculo é gravado quando o lote termina)."""
        if r.ajuste:
            self._acoes_previstas[r.ajuste] = {"chave": r.chave, "regra": r.regra, "motivo": motivo_de(r),
                                               "metricas": list(r.metricas_alvo)}

    def cancelar_acao(self, ajuste: str):
        """Você desistiu na confirmação: nada foi aplicado, nada é registrado."""
        self._acoes_previstas.pop(ajuste, None)

    def _ao_terminar_lote(self, info: dict):
        reg = self.motor.registro
        aplicados = {tid for tid, acao, ok in info.get("itens", []) if ok and acao == aplicador.APLICAR}
        desfeitos = {tid for tid, acao, ok in info.get("itens", []) if ok and acao == aplicador.DESFAZER}
        if reg.disponivel:
            for tid in aplicados & set(self._acoes_previstas):
                p = self._acoes_previstas.pop(tid)
                reg.registrar_acao(p["chave"], p["regra"], info.get("sessao"), tid, p["motivo"], p["metricas"],
                                   condicoes_do_pc(self.fatos) if self.fatos else {})
            for acao in reg.acoes():
                if acao["ajuste"] in desfeitos and not self._desfeita(acao):
                    reg.registrar_resultado(acao["id"], "estado", RS.DESFEITO,
                                            {"sessao": info.get("sessao"), "origem": info.get("origem")})
        self.solicitar(list(PARTES_APOS_LOTE))

    def _desfeita(self, acao) -> bool:
        res = [r for r in self.motor.registro.resultados(acao["id"]) if r["tipo"] == "estado"]
        return bool(res) and res[-1]["veredito"] == RS.DESFEITO

    def _acompanhar_acoes(self, rel, f):
        reg = self.motor.registro
        if not reg.disponivel:
            return
        from core import historico, metricas
        agora = f.agora
        for acao in reg.acoes():
            if self._desfeita(acao):
                continue
            reg.registrar_resultado(acao["id"], "estado", RS.veredito_estado(acao, rel, False), t=agora)
            if not acao["metricas"]:
                reg.registrar_resultado(acao["id"], "desempenho", RS.NAO_APLICAVEL, {
                    "texto": "Esta ação não tem uma métrica de desempenho associada: o efeito no desempenho não é "
                             "medido (resultado inconclusivo por definição)."}, t=agora)
                continue
            try:
                sessoes = historico.listar_sessoes(200)
            except Exception:
                sessoes = []
            externas = RS.mudancas_externas(sessoes, acao, condicoes_do_pc(f), agora)
            for m in acao["metricas"]:
                antes = metricas.consultar(m, RS.JANELA_S, acao["t"])
                depois = metricas.consultar(m, max(0, agora - acao["t"]), agora)
                comp = RS.comparar(antes, depois, externas)
                comp["metrica"] = m
                if reg.registrar_resultado(acao["id"], "desempenho", comp["veredito"], comp, t=agora) and \
                        comp["veredito"] == RS.SEM_DIFERENCA:
                    reg.registrar_aprendizado(acao["regra"], acao.get("condicoes") or {}, "sem_efeito", t=agora)

    def acompanhamento(self) -> list[dict]:
        """Para a tela: cada ação com o motivo original e o último resultado de cada tipo."""
        reg = self.motor.registro
        if not reg.disponivel:
            return []
        saida = []
        for a in reg.acoes():
            res = reg.resultados(a["id"])
            ultimo = {}
            for r in res:
                ultimo[r["tipo"]] = r
            saida.append({**a, "estado": ultimo.get("estado"), "desempenho": ultimo.get("desempenho"),
                          "historico_resultados": res})
        return saida
