"""Reparos — consertos comuns do Windows, um de cada vez e SÓ quando você clica.

Escolhidos (14/12/2026) a partir do menu "Fix" do iGust, ficando só os de baixo risco e efeito conhecido:
arquivos corrompidos (DISM + SFC), rede (winsock/IP), cache de DNS, Windows Update travado, áudio,
Explorer/menu Iniciar, ícones e miniaturas, Microsoft Store.

Regras:
• cada reparo diz quando usar, o que faz (os comandos), quanto demora e se pede reinício;
• cada passo vai para o log (data/log.txt) com o resultado;
• um passo que falha não impede os seguintes (o resultado mostra qual falhou);
• modo simulação: só registra o que faria.
Nada aqui é "otimização": é para quando algo está com problema.
"""

import glob
import os
import time
from dataclasses import dataclass, field
from typing import Callable

from core import contexto, logger, sistema


@dataclass
class Passo:
    descricao: str
    args: list | None = None          # comando externo
    ps: str | None = None             # script do PowerShell
    func: Callable | None = None      # função Python (devolve texto de detalhe)
    timeout: int = 120
    codigos_ok: tuple = (0,)


@dataclass
class Reparo:
    id: str
    nome: str
    quando: str
    o_que_faz: str
    tempo: str
    passos: list
    requer_admin: bool = True
    requer_reinicio: bool = False
    aviso: str = ""


@dataclass
class ResultadoReparo:
    reparo: Reparo
    linhas: list = field(default_factory=list)       # [(ok, passo, detalhe)]

    @property
    def ok(self) -> bool:
        return all(ok for ok, _p, _d in self.linhas)


# ===================================================================== passos em Python
_EXPLORER_CACHE = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Explorer")


def _explorer_rodando() -> bool:
    import psutil
    return any((p.info["name"] or "").lower() == "explorer.exe" for p in psutil.process_iter(["name"]))


def _iniciar_explorer() -> str:
    """O Windows reinicia o Explorer sozinho; se não reiniciar, abre SEM privilégio de administrador
    (um Explorer elevado causa problemas de arrastar e soltar)."""
    for _ in range(16):
        if _explorer_rodando():
            return "Explorer reiniciado pelo Windows"
        time.sleep(0.5)
    s = sistema.executar(["runas", "/trustlevel:0x20000", "explorer.exe"], timeout=15)
    time.sleep(2)
    if _explorer_rodando():
        return "Explorer aberto de novo"
    raise RuntimeError(f"o Explorer não voltou sozinho ({s.texto()[:120]}). Pressione Ctrl+Shift+Esc → "
                       "Executar nova tarefa → explorer.exe")


def _apagar_caches_icones() -> str:
    alvos = [os.path.expandvars(r"%LOCALAPPDATA%\IconCache.db")]
    alvos += glob.glob(os.path.join(_EXPLORER_CACHE, "iconcache_*.db"))
    alvos += glob.glob(os.path.join(_EXPLORER_CACHE, "thumbcache_*.db"))
    apagados = pulados = 0
    for p in alvos:
        if not os.path.isfile(p):
            continue
        try:
            os.remove(p)
            apagados += 1
        except OSError:
            pulados += 1
    return f"{apagados} arquivo(s) de cache apagados" + (f", {pulados} em uso pulados" if pulados else "")


def _apagar_download_update() -> str:
    from core import limpeza
    alvo = next(a for a in limpeza.ALVOS if a.id == "update_download")
    alvo = limpeza.Alvo(alvo.id, alvo.nome, alvo.descricao, alvo.pastas, 0)      # tudo (serviço parado)
    r = limpeza.limpar(alvo, limpeza.medir(alvo))
    return r.mensagem


# ===================================================================== catálogo
def _ps_servico(acao: str, nomes: list[str]) -> str:
    return "; ".join(f"{acao}-Service -Name {n} -Force -ErrorAction Stop" if acao == "Stop"
                     else f"Start-Service -Name {n} -ErrorAction Stop" for n in nomes)


REPAROS = [
    Reparo("arquivos", "Arquivos do Windows corrompidos",
           "Erros estranhos, telas azuis, apps do Windows que não abrem, atualização que falha sempre.",
           "DISM /RestoreHealth (conserta a \"cópia de reserva\" do Windows, pode baixar arquivos do Windows Update) "
           "e depois SFC /scannow (troca arquivos do sistema danificados pela cópia boa).",
           "10 a 40 minutos",
           [Passo("DISM: conferir e consertar a imagem do Windows",
                  ["dism.exe", "/Online", "/Cleanup-Image", "/RestoreHealth"], timeout=3600),
            Passo("SFC: conferir e consertar os arquivos do sistema", ["sfc.exe", "/scannow"], timeout=3600,
                  codigos_ok=(0, 1))],
           requer_reinicio=True,
           aviso="Não desligue o PC no meio. O resultado completo fica em C:\\Windows\\Logs\\CBS\\CBS.log."),
    Reparo("rede", "Rede e internet",
           "Internet caiu e não volta, \"sem acesso à internet\" com o cabo/Wi-Fi conectado, sites que não abrem.",
           "Limpa o cache de DNS e reinicia as configurações de rede do Windows (netsh winsock reset e "
           "netsh int ip reset).",
           "menos de 1 minuto + reinício",
           [Passo("Limpar o cache de DNS", ["ipconfig", "/flushdns"]),
            Passo("Reiniciar o Winsock", ["netsh", "winsock", "reset"]),
            Passo("Reiniciar a pilha TCP/IP", ["netsh", "int", "ip", "reset"], codigos_ok=(0, 1))],
           requer_reinicio=True,
           aviso="Se você configurou IP fixo à mão, ele volta para automático. VPNs e alguns antivírus podem "
                 "precisar ser reinstalados/reativados depois."),
    Reparo("dns", "Limpar cache de DNS",
           "Um site mudou de endereço ou não abre só neste PC.",
           "ipconfig /flushdns (o Windows esquece os endereços guardados e pergunta de novo).",
           "instantâneo",
           [Passo("Limpar o cache de DNS", ["ipconfig", "/flushdns"])], requer_admin=False),
    Reparo("update", "Windows Update travado",
           "Atualização parada em \"baixando\" ou \"pendente\", ou que falha sempre com o mesmo erro.",
           "Para o Windows Update e o BITS, apaga os instaladores baixados (SoftwareDistribution\\Download) e "
           "liga os serviços de novo. O Windows baixa de novo o que precisar.",
           "1 a 2 minutos",
           [Passo("Parar o Windows Update e o BITS", ps=_ps_servico("Stop", ["wuauserv", "bits"]), timeout=120),
            Passo("Apagar os instaladores baixados", func=_apagar_download_update, timeout=600),
            Passo("Ligar o BITS e o Windows Update", ps=_ps_servico("Start", ["bits", "wuauserv"]), timeout=120)]),
    Reparo("audio", "Som ou microfone sumiram",
           "Sem som, \"nenhum dispositivo de saída\", microfone não aparece (depois de conferir cabos e volume).",
           "Reinicia os serviços de áudio do Windows (AudioEndpointBuilder e Audiosrv).",
           "alguns segundos",
           [Passo("Reiniciar os serviços de áudio",
                  ps="Restart-Service -Name AudioEndpointBuilder -Force -ErrorAction Stop; "
                     "Start-Service -Name Audiosrv -ErrorAction Stop", timeout=60)],
           aviso="O som corta por 1 ou 2 segundos (chamadas no Discord podem reconectar)."),
    Reparo("explorer", "Menu Iniciar, barra de tarefas ou Explorer travados",
           "Menu Iniciar não abre, barra de tarefas congelada, pastas não respondem.",
           "Fecha o Explorer e deixa o Windows abrir de novo.",
           "alguns segundos",
           [Passo("Fechar o Explorer", ["taskkill", "/f", "/im", "explorer.exe"], codigos_ok=(0, 128)),
            Passo("Abrir o Explorer de novo", func=_iniciar_explorer, timeout=30)],
           requer_admin=False,
           aviso="As janelas de pastas abertas são fechadas (seus programas e arquivos não)."),
    Reparo("icones", "Ícones e miniaturas errados",
           "Ícones em branco ou trocados, miniaturas de fotos/vídeos que não aparecem ou estão erradas.",
           "Fecha o Explorer, apaga o cache de ícones e de miniaturas e abre o Explorer de novo; ele recria tudo.",
           "alguns segundos",
           [Passo("Fechar o Explorer", ["taskkill", "/f", "/im", "explorer.exe"], codigos_ok=(0, 128)),
            Passo("Apagar o cache de ícones e miniaturas", func=_apagar_caches_icones),
            Passo("Abrir o Explorer de novo", func=_iniciar_explorer, timeout=30)],
           requer_admin=False,
           aviso="As janelas de pastas abertas são fechadas; os ícones podem piscar até serem recriados."),
    Reparo("store", "Microsoft Store não abre ou não baixa",
           "A Store fecha sozinha, fica carregando para sempre ou os downloads não começam.",
           "wsreset: limpa o cache da Store (não desinstala nada, não apaga suas compras).",
           "até 1 minuto",
           [Passo("Limpar o cache da Microsoft Store", ["wsreset.exe", "-i"], timeout=180)],
           requer_admin=False),
]


def por_id(id_: str) -> Reparo:
    return next(r for r in REPAROS if r.id == id_)


def descrever_passo(p: Passo) -> str:
    if p.args:
        return " ".join(p.args)
    if p.ps:
        return f"PowerShell: {p.ps}"
    return p.descricao


# ===================================================================== execução
def _rodar(p: Passo) -> tuple[bool, str]:
    if p.func is not None:
        return True, p.func() or "ok"
    if p.ps is not None:
        s = sistema.powershell(p.ps, timeout=p.timeout)
    else:
        s = sistema.executar(p.args, timeout=p.timeout)
    texto = s.texto().replace("\x00", "")                      # o SFC escreve em UTF-16
    linhas = [l.strip() for l in texto.splitlines() if l.strip() and not set(l.strip()) <= set("=.%[] 0123456789")]
    resumo = " · ".join(linhas[-3:])[:400] if linhas else ""
    ok = s.rc in p.codigos_ok
    return ok, (resumo or ("ok" if ok else f"código {s.rc}"))


def executar(reparo: Reparo, progresso=lambda i, n, txt: None, admin: bool | None = None) -> ResultadoReparo:
    r = ResultadoReparo(reparo)
    simular = contexto.simular()
    if reparo.requer_admin and not simular:
        if admin is None:
            from core.admin import eh_admin
            admin = eh_admin()
        if not admin:
            r.linhas.append((False, reparo.nome, "precisa do app aberto como administrador; nada foi feito"))
            return r
    n = len(reparo.passos)
    for i, p in enumerate(reparo.passos):
        progresso(i, n, p.descricao + "…")
        if simular:
            logger.info(f"Reparo: {reparo.nome}", f"[SIMULAÇÃO] faria: {descrever_passo(p)}")
            r.linhas.append((True, p.descricao, f"Simulado: {descrever_passo(p)}"))
            continue
        try:
            ok, detalhe = _rodar(p)
        except Exception as e:
            ok, detalhe = False, f"{type(e).__name__}: {e}"
        logger.registrar(f"Reparo: {reparo.nome}", p.descricao, "executado", ok, detalhe)
        r.linhas.append((ok, p.descricao, detalhe))
    progresso(n, n, "Concluído")
    return r
