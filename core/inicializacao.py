"""Programas da inicialização — mesmo mecanismo do Gerenciador de Tarefas.

O Gerenciador de Tarefas não apaga a entrada do programa: ele grava um valor
binário em ...\\Explorer\\StartupApproved\\<grupo>. O primeiro byte indica o estado:
par (02, 06) = habilitado, ímpar (03) = desabilitado. Valor ausente = habilitado.

Ativar/desativar usa StartupTweak (backup + log + desfazer, como as outras funções).
Obs.: apps da Microsoft Store com tarefa de inicialização própria não aparecem aqui.
"""

import os
import struct
import time
import winreg
from dataclasses import dataclass

from core import logger, registro
from core.tweaks import ABA_SEGURA, RISCO_BAIXO, RISCO_MEDIO, RegistryTweak, RegValor

_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN32 = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
_APROV = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"

# (rótulo, hive da origem, caminho da origem ou None p/ pasta, pasta, hive aprovado, grupo aprovado)
_ORIGENS = [
    ("Registro (usuário)", "HKCU", _RUN, None, "HKCU", "Run"),
    ("Registro (todos)", "HKLM", _RUN, None, "HKLM", "Run"),
    ("Registro (todos, 32 bits)", "HKLM", _RUN32, None, "HKLM", "Run32"),
    ("Pasta Inicializar (usuário)", None, None,
     os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"),
     "HKCU", "StartupFolder"),
    ("Pasta Inicializar (todos)", None, None,
     os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs\StartUp"),
     "HKLM", "StartupFolder"),
]


@dataclass
class ItemInicializacao:
    nome: str
    comando: str
    origem: str
    habilitado: bool
    aprov_hive: str       # onde fica o liga/desliga (StartupApproved)
    aprov_caminho: str
    aprov_nome: str


def desativado(leitura: dict) -> bool:
    """True se o valor do StartupApproved indica DESATIVADO (primeiro byte ímpar).
    Valor ausente, vazio ou ilegível = habilitado (é o que o Windows faz)."""
    if not leitura.get("existe") or not leitura.get("valor"):
        return False
    v = leitura["valor"]
    try:
        primeiro = bytes.fromhex(v)[0] if isinstance(v, str) else v[0]
    except (ValueError, IndexError, TypeError):
        return False
    return primeiro % 2 == 1


def _habilitado(hive: str, caminho: str, nome: str) -> bool:
    return not desativado(registro.ler(hive, caminho, nome))


def protecao(item: ItemInicializacao) -> str | None:
    """Motivo se o Hardware Analyzer diz que este programa é do trabalho (caixa, banco local, TEF, suporte)."""
    import re
    from core import hardware_analyzer
    candidatos = re.findall(r"([^\\/\"]+?\.exe)", item.comando or "", re.I) + [item.nome + ".exe"]
    for exe in candidatos:
        motivo = hardware_analyzer.processo_protegido(exe.strip())
        if motivo:
            return motivo
    return None


def nota(item: ItemInicializacao) -> tuple[str, str] | None:
    """Aviso especial para alguns programas: (nível, texto)."""
    motivo = protecao(item)
    if motivo:
        return ("aviso", f"Protegido pelo Hardware Analyzer ({motivo}): o app não desativa este programa.")
    n = (item.nome + " " + item.comando).lower()
    if "anydesk" in n or "parsec" in n:
        return ("aviso", "Acesso remoto: se não iniciar com o Windows, você NÃO conseguirá "
                         "acessar este PC de longe até abrir o programa manualmente.")
    if "securityhealth" in n:
        return ("info", "Só o ícone do Defender na bandeja. O Defender continua protegendo "
                        "normalmente mesmo desativado aqui.")
    if "lghub" in n or "g hub" in n:
        return ("info", "Sem ele, perfis/macros e iluminação do G HUB só valem depois de abrir o programa.")
    if "discord" in n or "steam" in n:
        return ("info", "Desativar só impede abrir sozinho; o programa funciona normal ao abrir.")
    return None


def listar() -> list[ItemInicializacao]:
    itens = []
    for rotulo, hive, caminho, pasta, ahive, grupo in _ORIGENS:
        aprov = f"{_APROV}\\{grupo}"
        if caminho:
            for nome, valor, _tipo in registro.listar_valores(hive, caminho):
                if not nome:
                    continue
                itens.append(ItemInicializacao(nome, str(valor), rotulo,
                                               _habilitado(ahive, aprov, nome),
                                               ahive, aprov, nome))
        elif pasta and os.path.isdir(pasta):
            for arq in sorted(os.listdir(pasta)):
                if arq.lower() == "desktop.ini":
                    continue
                itens.append(ItemInicializacao(os.path.splitext(arq)[0], os.path.join(pasta, arq),
                                               rotulo, _habilitado(ahive, aprov, arq),
                                               ahive, aprov, arq))
    return itens


# ------------------------------------------------------------------ alteração
def _valor_desativado() -> str:
    """03 00 00 00 + FILETIME de agora (o que o Gerenciador de Tarefas grava), em hex."""
    ft = int((time.time() + 11644473600) * 10_000_000)
    return "03000000" + struct.pack("<Q", ft).hex()


class StartupTweak(RegistryTweak):
    """'Aplicado' = programa DESATIVADO na inicialização."""

    def __init__(self, item: ItemInicializacao):
        self.item = item
        grupo = item.aprov_caminho.rsplit("\\", 1)[-1]
        n = nota(item)
        efeito = "Ele só roda quando você abrir manualmente."
        if n:
            efeito += " " + n[1]
        super().__init__(
            id=f"startup::{item.aprov_hive}::{grupo}::{item.aprov_nome}",
            nome=f"Inicialização: {item.nome}",
            aba=ABA_SEGURA, risco=RISCO_MEDIO if n and n[0] == "aviso" else RISCO_BAIXO,
            requer_reinicio=False,
            descricao=f"{item.origem} — {item.comando}",
            ganho="O programa deixa de abrir sozinho junto com o Windows.",
            efeito_colateral=efeito,
            como_desfazer="Ligue o interruptor de novo: volta ao estado anterior.",
            valores=[RegValor(item.aprov_hive, item.aprov_caminho, item.aprov_nome,
                              otimizado="03000000" + "00" * 8, padrao=None,
                              tipo=winreg.REG_BINARY)],
        )

    def esta_aplicado(self, snapshot) -> bool:
        return desativado(snapshot[0])

    def aplicar(self):
        motivo = protecao(self.item)
        if motivo:
            from core.tweaks import Resultado
            msg = f"Não desativado: protegido pelo Hardware Analyzer ({motivo})."
            logger.registrar(self.nome, "ativo", "desativado", False, msg)
            return Resultado(False, msg)
        return super().aplicar()

    def descrever(self, snapshot) -> str:
        return "Desativado na inicialização" if self.esta_aplicado(snapshot) else "Ativo na inicialização"

    def passos_aplicar(self) -> list[str]:
        return [f"Registro: {self.valores[0].chave} = 03… (desativado, igual ao Gerenciador de Tarefas)"]

    def _aplicar_real(self) -> None:
        v = self.valores[0]
        registro.escrever(v.hive, v.caminho, v.nome, winreg.REG_BINARY, _valor_desativado())


_cache_startup: dict[str, StartupTweak] = {}


def tweaks_inicializacao() -> list[StartupTweak]:
    """Relê a lista e devolve um StartupTweak por item (instâncias reaproveitadas)."""
    saida = []
    for item in listar():
        t = StartupTweak(item)
        if t.id in _cache_startup:
            _cache_startup[t.id].item = item
            t = _cache_startup[t.id]
        else:
            _cache_startup[t.id] = t
        saida.append(t)
    return saida
