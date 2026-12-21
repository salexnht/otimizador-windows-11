"""Base das funções de otimização.

Fluxo comum (implementado uma vez em Tweak):

    aplicar():  lê o estado atual → salva o ORIGINAL no backup (se ainda não houver)
                → altera → confere → registra no log.  Se der erro no meio,
                tenta voltar ao estado lido antes.
    desfazer(): pega o original do backup (ou o padrão do Windows, se não houver)
                → restaura → confere → registra no log → remove do backup.

No modo simulação nenhuma escrita acontece: cada passo é só registrado como
"[SIMULAÇÃO] faria: ...", e o estado "aplicado" é mantido em memória para a
interface refletir a mudança.

Tipos reutilizáveis:
    RegistryTweak  – lista de valores do registro (otimizado x padrão do Windows)
    ServiceTweak   – tipo de inicialização de um serviço
    CommandTweak   – qualquer coisa feita por comando (powercfg, appx...)
"""

import winreg
from dataclasses import dataclass, field
from typing import Callable

from core import backup, contexto, historico, logger, registro
from core.protecao import servico_protegido
from core.sistema import executar

# Abas
ABA_SEGURA = "segura"
ABA_AGRESSIVA = "agressiva"

# Níveis de risco
RISCO_BAIXO = "baixo"
RISCO_MEDIO = "medio"
RISCO_ALTO = "alto"


@dataclass
class Estado:
    aplicado: bool | None      # None = indeterminado
    detalhe: str               # texto do estado real, ex.: "HiberbootEnabled = 1"
    disponivel: bool = True    # False = não existe neste PC (serviço ausente etc.)
    simulado: bool = False     # True = estado vem do modo simulação, não do sistema


@dataclass
class Resultado:
    ok: bool
    mensagem: str
    passos: list[str] = field(default_factory=list)
    conflito: bool = False      # True = alterado fora do app; nada foi sobrescrito


class Tweak:
    """Classe base. Subclasses implementam os métodos marcados com 'implementar'."""

    def __init__(self, id: str, nome: str, aba: str, risco: str = RISCO_BAIXO,
                 requer_reinicio: bool = False, descricao: str = "",
                 ganho: str = "", efeito_colateral: str = "", como_desfazer: str = ""):
        self.id = id
        self.nome = nome
        self.aba = aba
        self.risco = risco
        self.requer_reinicio = requer_reinicio
        self.descricao = descricao
        self.o_que_acontece = {
            "ganho": ganho,
            "efeito_colateral": efeito_colateral,
            "como_desfazer": como_desfazer,
        }
        self._sim_aplicado: bool | None = None
        # True = só entra nos botões automáticos quando o Hardware Analyzer recomenda para este PC
        self.so_com_analisador = False

    # ---------------------------------------------------------- implementar
    def capturar(self):
        """Lê o estado atual do sistema em formato serializável (JSON)."""
        raise NotImplementedError

    def padrao_windows(self):
        """Estado padrão do Windows, no mesmo formato de capturar()."""
        raise NotImplementedError

    def esta_aplicado(self, snapshot) -> bool | None:
        raise NotImplementedError

    def descrever(self, snapshot) -> str:
        return str(snapshot)

    def disponivel(self, snapshot) -> tuple[bool, str]:
        return True, ""

    def passos_aplicar(self) -> list[str]:
        """Descrição legível de cada alteração (usada na simulação e na confirmação)."""
        raise NotImplementedError

    def passos_restaurar(self, snapshot) -> list[str]:
        raise NotImplementedError

    def _aplicar_real(self) -> None:
        raise NotImplementedError

    def _restaurar_real(self, snapshot) -> None:
        raise NotImplementedError

    # ------------------------------------------------------------- comuns
    def get_estado(self) -> Estado:
        try:
            snap = self.capturar()
        except Exception as e:
            return Estado(None, f"Erro ao ler o estado: {e}")
        disp, motivo = self.disponivel(snap)
        if not disp:
            return Estado(None, motivo, disponivel=False)
        if contexto.simular() and self._sim_aplicado is not None:
            txt = "aplicado" if self._sim_aplicado else "desfeito"
            return Estado(self._sim_aplicado, f"(simulação: {txt}) real: {self.descrever(snap)}",
                          simulado=True)
        return Estado(self.esta_aplicado(snap), self.descrever(snap))

    def aplicar(self) -> Resultado:
        op = lambda ok, antes=None, depois=None, msg="": historico.registrar_operacao(  # noqa: E731
            self.id, self.nome, "aplicar", ok, antes, depois, msg, self.requer_reinicio)
        bloqueio = _bloqueio_conflito(self.id)
        if bloqueio:
            op(False, msg=bloqueio)
            return Resultado(False, bloqueio, conflito=True)
        from core import hardware_analyzer      # só APLICAR é vetado; desfazer nunca é bloqueado
        veto = hardware_analyzer.bloqueio(self.id)
        if veto:
            logger.registrar(self.nome, "?", "otimizado", False, veto)
            op(False, msg=veto)
            return Resultado(False, veto)
        try:
            atual = self.capturar()
        except Exception as e:
            logger.registrar(self.nome, "?", "otimizado", False, f"erro ao ler estado: {e}")
            op(False, msg=f"erro ao ler o estado: {e}")
            return Resultado(False, f"Não foi possível ler o estado atual: {e}")

        disp, motivo = self.disponivel(atual)
        if not disp:
            op(False, atual, msg=f"indisponível: {motivo}")
            return Resultado(False, f"Indisponível neste PC: {motivo}")

        passos = self.passos_aplicar()

        ja_aplicado = self.esta_aplicado(atual)
        if contexto.simular() and self._sim_aplicado is not None:
            ja_aplicado = self._sim_aplicado
        if ja_aplicado:
            logger.registrar(self.nome, self.descrever(atual), self.descrever(atual), True,
                             "já estava aplicado; nada alterado")
            op(True, atual, atual, "já estava aplicado; nada alterado")
            return Resultado(True, "Já estava aplicado.", [])

        # Guarda o original ANTES de qualquer escrita (só se ainda não houver).
        # Se já estava otimizado, não grava: o desfazer usará o padrão do Windows.
        salvou = False
        if not self.esta_aplicado(atual):
            salvou = backup.salvar_original(self.id, self.nome, atual)

        if contexto.simular():
            for p in passos:
                logger.info(self.nome, f"[SIMULAÇÃO] faria: {p}")
            logger.registrar(self.nome, self.descrever(atual), "otimizado", True, "simulação")
            self._sim_aplicado = True
            historico.marcar_aplicado(self.id, self.nome, None, self.requer_reinicio)
            op(True, atual, None, "simulação: nada foi alterado")
            return Resultado(True, "Simulado: nada foi alterado.", passos)

        try:
            self._aplicar_real()
            novo = self.capturar()
            ok = self.esta_aplicado(novo) is not False
        except Exception as e:
            logger.registrar(self.nome, self.descrever(atual), "otimizado", False, str(e))
            voltou = self._tentar_voltar(atual)
            op(False, atual, None, f"erro: {e}; reversão automática: {'OK' if voltou else 'FALHOU'}")
            # Se voltou ao estado anterior e o backup foi criado agora, não há o que desfazer.
            historico.marcar_falha(self.id, ainda_ha_o_que_desfazer=(not voltou) or (not salvou),
                                   mensagem=f"Erro ao aplicar: {e}")
            if voltou:
                return Resultado(False, f"Erro ao aplicar: {e}. O estado anterior foi restaurado.", passos)
            return Resultado(False, f"Erro ao aplicar: {e}. ATENÇÃO: a reversão automática também falhou; "
                                    f"use o Histórico ou o ponto de restauração.", passos)

        logger.registrar(self.nome, self.descrever(atual), self.descrever(novo), ok,
                         "" if ok else "conferência após aplicar não bateu")
        op(ok, atual, novo, "" if ok else "conferência após aplicar não confirmou o novo estado")
        if not ok:
            historico.marcar_falha(self.id, True, "A conferência após aplicar não confirmou o novo estado.")
            return Resultado(False, "A alteração foi feita, mas a conferência não confirmou o novo estado.",
                             passos)
        historico.marcar_aplicado(self.id, self.nome, novo, self.requer_reinicio)
        return Resultado(True, "Aplicado com sucesso.", passos)

    def desfazer(self, forcar: bool = False) -> Resultado:
        """Volta ao original salvo (ou ao padrão do Windows).

        Se a configuração foi alterada FORA do app depois de aplicada, NÃO sobrescreve:
        devolve Resultado(conflito=True). Só restaura nesse caso com forcar=True
        (o Histórico pede confirmação explícita ao usuário antes)."""
        op = lambda ok, antes=None, depois=None, msg="": historico.registrar_operacao(  # noqa: E731
            self.id, self.nome, "desfazer" if not forcar else "desfazer_forcado", ok, antes, depois, msg)
        bloqueio = _bloqueio_conflito(self.id)
        if bloqueio:            # nem forcar=True passa: falta saber QUAL é o original
            op(False, msg=bloqueio)
            return Resultado(False, bloqueio, conflito=True)
        original = backup.obter(self.id)
        origem = "backup"
        if original is None:
            original = self.padrao_windows()
            origem = "padrão do Windows"

        try:
            atual = self.capturar()
        except Exception as e:
            op(False, msg=f"erro ao ler o estado: {e}")
            return Resultado(False, f"Não foi possível ler o estado atual: {e}")

        disp, motivo = self.disponivel(atual)
        if not disp:
            op(False, atual, msg=f"indisponível: {motivo}")
            return Resultado(False, f"Indisponível neste PC: {motivo}")

        passos = self.passos_restaurar(original)

        if not contexto.simular() and origem == "backup":
            if self._iguais(atual, original):
                logger.registrar(self.nome, self.descrever(atual), self.descrever(atual), True,
                                 "desfazer: já estava no valor original; nada alterado")
                op(True, atual, atual, "já estava no valor original (mudado fora do app); nada alterado")
                backup.remover(self.id, "já estava no valor original ao desfazer")
                return Resultado(True, "Já estava no valor original; nada foi alterado.", [])
            if not forcar:
                it = _item_historico(self.id)
                esperado = it["esperado"] if it else None
                if esperado is not None and not self._iguais(atual, esperado):
                    msg = ("CONFLITO: esta configuração foi alterada fora do app depois de aplicada. "
                           "Nada foi sobrescrito. No Histórico você escolhe entre restaurar o original "
                           "ou manter como está.")
                    historico.definir_estado(self.id, historico.EXTERNO, "Alterado fora do app depois de aplicado.")
                    logger.registrar(self.nome, self.descrever(atual), "(não alterado)", False,
                                     "conflito: alterado fora do app; desfazer recusado")
                    op(False, atual, None, msg)
                    return Resultado(False, msg, passos, conflito=True)

        if contexto.simular():
            for p in passos:
                logger.info(self.nome, f"[SIMULAÇÃO] faria (desfazer, {origem}): {p}")
            logger.registrar(self.nome, self.descrever(atual), self.descrever(original), True,
                             f"simulação; origem: {origem}")
            self._sim_aplicado = False
            backup.remover(self.id)
            op(True, atual, original, f"simulação; origem: {origem}")
            return Resultado(True, f"Simulado (restauraria do {origem}): nada foi alterado.", passos)

        try:
            self._restaurar_real(original)
            novo = self.capturar()
        except Exception as e:
            logger.registrar(self.nome, self.descrever(atual), self.descrever(original), False,
                             f"origem: {origem}; erro: {e}")
            op(False, atual, None, f"origem: {origem}; erro: {e}")
            historico.marcar_falha(self.id, True, f"Erro ao desfazer: {e}")
            return Resultado(False, f"Erro ao desfazer: {e}", passos)

        ok = self._iguais(novo, original)
        logger.registrar(self.nome, self.descrever(atual), self.descrever(novo), ok,
                         f"desfazer; origem: {origem}")
        op(ok, atual, novo, f"origem: {origem}" + ("" if ok else "; conferência não confirmou o original"))
        if ok:
            backup.remover(self.id, f"desfeito (origem: {origem})")
            return Resultado(True, f"Desfeito (restaurado do {origem}).", passos)
        historico.marcar_falha(self.id, True, "A restauração não confirmou o valor original; backup mantido.")
        return Resultado(False, "A restauração foi feita, mas a conferência não confirmou o valor original. "
                                "O backup foi mantido.", passos)

    def _iguais(self, a, b) -> bool:
        return a == b

    def _tentar_voltar(self, snapshot) -> bool:
        try:
            self._restaurar_real(snapshot)
            logger.info(self.nome, "Reversão automática após erro: OK")
            return True
        except Exception as e:
            logger.info(self.nome, f"Reversão automática após erro FALHOU: {e}")
            return False


def _bloqueio_conflito(tweak_id: str) -> str | None:
    """Mensagem de bloqueio se o item está em conflito de recuperação (aguardando o usuário)."""
    it = _item_historico(tweak_id)
    if it and it.get("estado") == historico.CONFLITO_RECUPERACAO:
        return ("Este item está em CONFLITO DE RECUPERAÇÃO: as cópias do histórico discordam sobre o "
                "valor original. Nada foi alterado. Escolha a versão correta na aba Histórico.")
    return None


def _item_historico(tweak_id: str):
    """Registro do item no histórico, ou None no modo legado."""
    try:
        return historico.item(tweak_id)
    except historico.ModoLegado:
        return None


# =============================================================== Registro
@dataclass
class RegValor:
    hive: str            # "HKLM" / "HKCU"
    caminho: str         # ex.: r"SOFTWARE\Policies\Microsoft\Dsh"
    nome: str            # nome do valor
    otimizado: object    # valor aplicado pela otimização
    padrao: object = None  # padrão do Windows; None = o valor não existe
    tipo: int = winreg.REG_DWORD
    # Como o Windows se comporta quando o valor NÃO existe (ex.: Modo de Jogo
    # ausente = ligado = 1). None = ausente nunca conta como otimizado.
    ausente_equivale: object = None

    @property
    def chave(self) -> str:
        return registro.caminho_completo(self.hive, self.caminho, self.nome)


class RegistryTweak(Tweak):
    def __init__(self, valores: list[RegValor], **kw):
        super().__init__(**kw)
        self.valores = valores

    def capturar(self):
        return [{"chave": v.chave, **registro.ler(v.hive, v.caminho, v.nome)} for v in self.valores]

    def padrao_windows(self):
        return [{"chave": v.chave,
                 "existe": v.padrao is not None,
                 "tipo": v.tipo if v.padrao is not None else None,
                 "valor": v.padrao}
                for v in self.valores]

    def esta_aplicado(self, snapshot) -> bool:
        def efetivo(v, s):
            return s["valor"] if s["existe"] else v.ausente_equivale
        return all(efetivo(v, s) == v.otimizado for v, s in zip(self.valores, snapshot))

    def descrever(self, snapshot) -> str:
        partes = []
        for v, s in zip(self.valores, snapshot):
            partes.append(f"{v.nome}={s['valor'] if s['existe'] else '(não existe)'}")
        return "; ".join(partes)

    def passos_aplicar(self) -> list[str]:
        return [f"Registro: {v.chave} = {v.otimizado} ({registro.NOMES_TIPO.get(v.tipo, v.tipo)})"
                for v in self.valores]

    def passos_restaurar(self, snapshot) -> list[str]:
        out = []
        for s in snapshot:
            if s["existe"]:
                out.append(f"Registro: {s['chave']} = {s['valor']}")
            else:
                out.append(f"Registro: apagar {s['chave']}")
        return out

    def _aplicar_real(self) -> None:
        for v in self.valores:
            registro.escrever(v.hive, v.caminho, v.nome, v.tipo, v.otimizado)

    def _restaurar_real(self, snapshot) -> None:
        for v, s in zip(self.valores, snapshot):
            if s["existe"]:
                registro.escrever(v.hive, v.caminho, v.nome, s["tipo"] or v.tipo, s["valor"])
            else:
                registro.apagar_valor(v.hive, v.caminho, v.nome)

    def _iguais(self, a, b) -> bool:
        # Compara só existência e valor (o tipo pode vir None do padrão quando não existe)
        return [(x["existe"], x["valor"]) for x in a] == [(y["existe"], y["valor"]) for y in b]


# =============================================================== Serviços
_START = {0: "boot", 1: "system", 2: "auto", 3: "demand", 4: "disabled"}
_NOMES_INICIO = {
    "auto": "Automático", "delayed-auto": "Automático (atraso)",
    "demand": "Manual", "disabled": "Desativado", "boot": "Boot", "system": "Sistema",
}


class ServiceTweak(Tweak):
    def __init__(self, servico: str, inicio_otimizado: str, inicio_padrao: str,
                 parar_ao_aplicar: bool = True, **kw):
        if servico_protegido(servico):
            raise ValueError(f"Serviço protegido não pode ser alterado: {servico}")
        assert inicio_otimizado in ("demand", "disabled")
        super().__init__(**kw)
        self.servico = servico
        self.inicio_otimizado = inicio_otimizado
        self.inicio_padrao = inicio_padrao
        self.parar_ao_aplicar = parar_ao_aplicar

    @property
    def _chave(self) -> str:
        return rf"SYSTEM\CurrentControlSet\Services\{self.servico}"

    def capturar(self):
        if not registro.chave_existe("HKLM", self._chave):
            return {"existe": False, "inicio": None}
        start = registro.ler("HKLM", self._chave, "Start")
        atraso = registro.ler("HKLM", self._chave, "DelayedAutostart")
        inicio = _START.get(start["valor"], str(start["valor"]))
        if inicio == "auto" and atraso["existe"] and atraso["valor"] == 1:
            inicio = "delayed-auto"
        return {"existe": True, "inicio": inicio}

    def padrao_windows(self):
        return {"existe": True, "inicio": self.inicio_padrao}

    def disponivel(self, snapshot):
        if not snapshot["existe"]:
            return False, f"Serviço '{self.servico}' não está instalado neste PC."
        return True, ""

    def esta_aplicado(self, snapshot) -> bool:
        return snapshot["inicio"] == self.inicio_otimizado

    def descrever(self, snapshot) -> str:
        if not snapshot.get("existe"):
            return "não instalado"
        return f"{self.servico}: {_NOMES_INICIO.get(snapshot['inicio'], snapshot['inicio'])}"

    def passos_aplicar(self) -> list[str]:
        p = [f"Serviço {self.servico}: inicialização → {_NOMES_INICIO[self.inicio_otimizado]}"]
        if self.parar_ao_aplicar and self.inicio_otimizado == "disabled":
            p.append(f"Serviço {self.servico}: parar agora")
        return p

    def passos_restaurar(self, snapshot) -> list[str]:
        return [f"Serviço {self.servico}: inicialização → "
                f"{_NOMES_INICIO.get(snapshot['inicio'], snapshot['inicio'])}"]

    def _sc_config(self, inicio: str) -> None:
        s = executar(["sc.exe", "config", self.servico, "start=", inicio])
        if not s.ok:
            raise RuntimeError(f"sc config falhou ({s.rc}): {s.texto()}")

    def _aplicar_real(self) -> None:
        self._sc_config(self.inicio_otimizado)
        if self.parar_ao_aplicar and self.inicio_otimizado == "disabled":
            executar(["sc.exe", "stop", self.servico])  # erro aqui não é grave

    def _restaurar_real(self, snapshot) -> None:
        self._sc_config(snapshot["inicio"])
        if snapshot["inicio"] in ("auto", "delayed-auto"):
            executar(["sc.exe", "start", self.servico])  # pode já estar rodando


# =============================================================== Combinado
class ComboTweak(Tweak):
    """Junta várias partes (outros tweaks) numa função só, ex.: serviço + política.

    O snapshot é a lista dos snapshots das partes; 'aplicado' = todas aplicadas.
    As partes não são usadas sozinhas (não têm backup próprio).
    """

    def __init__(self, partes: list[Tweak], **kw):
        super().__init__(**kw)
        self.partes = partes

    def capturar(self):
        return [p.capturar() for p in self.partes]

    def padrao_windows(self):
        return [p.padrao_windows() for p in self.partes]

    def disponivel(self, snapshot):
        for p, s in zip(self.partes, snapshot):
            ok, motivo = p.disponivel(s)
            if not ok:
                return ok, motivo
        return True, ""

    def esta_aplicado(self, snapshot):
        estados = [p.esta_aplicado(s) for p, s in zip(self.partes, snapshot)]
        if all(e is True for e in estados):
            return True
        return None if any(e is None for e in estados) else False

    def descrever(self, snapshot) -> str:
        return "; ".join(p.descrever(s) for p, s in zip(self.partes, snapshot))

    def passos_aplicar(self) -> list[str]:
        return [x for p in self.partes for x in p.passos_aplicar()]

    def passos_restaurar(self, snapshot) -> list[str]:
        return [x for p, s in zip(self.partes, snapshot) for x in p.passos_restaurar(s)]

    def _aplicar_real(self) -> None:
        for p in self.partes:
            p._aplicar_real()

    def _restaurar_real(self, snapshot) -> None:
        for p, s in zip(self.partes, snapshot):
            p._restaurar_real(s)

    def _iguais(self, a, b) -> bool:
        return all(p._iguais(x, y) for p, x, y in zip(self.partes, a, b))


# =============================================================== Comandos
class CommandTweak(Tweak):
    """Função baseada em comandos. Recebe as operações como funções.

    capturar_fn()            -> snapshot serializável
    esta_aplicado_fn(snap)   -> bool | None
    aplicar_fn()             -> executa a otimização (lança exceção em erro)
    restaurar_fn(snap)       -> volta ao snapshot (lança exceção em erro)
    padrao                   -> snapshot do padrão do Windows
    """

    def __init__(self, capturar_fn: Callable, esta_aplicado_fn: Callable,
                 aplicar_fn: Callable, restaurar_fn: Callable, padrao,
                 passos_aplicar: list[str], passos_restaurar_fn: Callable,
                 descrever_fn: Callable = str, disponivel_fn: Callable | None = None, **kw):
        super().__init__(**kw)
        self._capturar = capturar_fn
        self._esta_aplicado = esta_aplicado_fn
        self._aplicar = aplicar_fn
        self._restaurar = restaurar_fn
        self._padrao = padrao
        self._passos_aplicar = passos_aplicar
        self._passos_restaurar = passos_restaurar_fn
        self._descrever = descrever_fn
        self._disponivel = disponivel_fn

    def capturar(self):
        return self._capturar()

    def padrao_windows(self):
        return self._padrao

    def esta_aplicado(self, snapshot):
        return self._esta_aplicado(snapshot)

    def descrever(self, snapshot) -> str:
        return self._descrever(snapshot)

    def disponivel(self, snapshot):
        return self._disponivel(snapshot) if self._disponivel else (True, "")

    def passos_aplicar(self) -> list[str]:
        return list(self._passos_aplicar)

    def passos_restaurar(self, snapshot) -> list[str]:
        return self._passos_restaurar(snapshot)

    def _aplicar_real(self) -> None:
        self._aplicar()

    def _restaurar_real(self, snapshot) -> None:
        self._restaurar(snapshot)
