"""Botão "Otimizar agora" do Painel (pedido de 14/12/2026): um clique faz tudo o que você deixou configurado.

  1. fecha os programas que você escolheu, todos ao mesmo tempo: pedido normal de fechar (como clicar no X);
     o que só se escondeu perto do relógio / roda em segundo plano é fechado à força; o que continua com
     uma janela na tela (pode estar perguntando se quer salvar) só é forçado se você marcou "forçar";
  2. limpa os caches marcados (mesmas regras e proteções da aba Limpeza);
  3. limpa o cache de DNS (opcional);
  4. aplica os ajustes da Otimização Segura que faltam (opcional; com ponto de restauração — se o ponto
     não puder ser criado, os ajustes ficam de fora e o resto continua).

A configuração fica em data/rotina.json (na simulação, só na memória). Nada roda sozinho, sem custo em
repouso. Processos do Windows, drivers, antivírus e o próprio Otimizador nunca são fechados.
"""

import copy
import ctypes
import json
import os
import time
from ctypes import wintypes

from core import contexto, hardware_analyzer, limpeza, logger

ARQ = "rotina.json"
VERSAO = 1
ESPERA_FECHAR_S = 5

LIMPEZA_PADRAO = ["temp_usuario", "temp_windows", "update_download", "miniaturas"]
AVISO_LIMPEZA = {
    "shader_nvidia": "os jogos recompilam os shaders: as primeiras partidas podem ter travadas",
    "shader_directx": "os jogos recompilam os shaders: as primeiras partidas podem ter travadas",
    "lixeira": "o que estiver na Lixeira some de vez",
}

PADRAO = {"versao": VERSAO, "configurado": False, "fechar": [], "limpar": list(LIMPEZA_PADRAO),
          "dns": True, "ajustes": True, "comparar": True}

# Comuns de fechar antes de jogar (só SUGESTÃO na tela: nada vem marcado)
SUGERIDOS = {"epicgameslauncher.exe", "eadesktop.exe", "upc.exe", "ubisoftconnect.exe", "battle.net.exe",
             "onedrive.exe", "ms-teams.exe", "teams.exe", "spotify.exe", "skype.exe", "msedge.exe",
             "chrome.exe", "firefox.exe", "opera.exe", "brave.exe", "whatsapp.exe", "whatsapp.root.exe", "telegram.exe",
             "zoom.exe", "adobe desktop service.exe", "creative cloud.exe", "googledrivefs.exe", "dropbox.exe"}

# Nunca fechados (além de tudo que está dentro da pasta do Windows)
PROTEGIDOS = {
    "explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "wininit.exe", "services.exe", "lsass.exe",
    "svchost.exe", "smss.exe", "system", "registry", "idle", "system idle process", "sihost.exe",
    "ctfmon.exe", "taskhostw.exe", "runtimebroker.exe", "searchhost.exe", "startmenuexperiencehost.exe",
    "shellexperiencehost.exe", "textinputhost.exe", "applicationframehost.exe", "lockapp.exe",
    "securityhealthsystray.exe", "securityhealthservice.exe", "msmpeng.exe", "nissrv.exe", "audiodg.exe",
    "fontdrvhost.exe", "conhost.exe", "dllhost.exe", "smartscreen.exe", "wudfhost.exe", "dashost.exe",
    "spoolsv.exe", "taskmgr.exe", "otimizador.exe", "presentmon.exe", "python.exe", "pythonw.exe",
    "nvcontainer.exe", "nvdisplay.container.exe", "nvsphelper64.exe", "nvidia share.exe",
    "nvidia overlay.exe", "nvidia web helper.exe", "amdrsserv.exe", "radeonsoftware.exe", "atieclxx.exe",
    "rtkauduservice64.exe", "rtkaudioservice64.exe", "igfxem.exe", "igfxtray.exe", "msedgewebview2.exe",
    "widgetservice.exe", "phoneexperiencehost.exe", "gamebar.exe", "gamebarftserver.exe",
    "gameinputsvc.exe", "xboxpcappft.exe", "memcompression", "mpdefendercoreservice.exe",
    "defendersessionhelper.exe", "tabtip.exe", "windowspackagemanagerserver.exe", "libvirtualhid_broker.exe",
    "fpsoverlay.exe",
}

_mem = None          # configuração na simulação


# ======================================================================= configuração
def _caminho():
    return os.path.join(contexto.pasta_dados(), ARQ)


def carregar() -> dict:
    global _mem
    if contexto.simular() and _mem is not None:
        return copy.deepcopy(_mem)
    cfg = copy.deepcopy(PADRAO)
    try:
        with open(_caminho(), encoding="utf-8") as f:
            lido = json.load(f)
        if isinstance(lido, dict):
            for k in PADRAO:
                if k in lido and isinstance(lido[k], type(PADRAO[k])):
                    cfg[k] = lido[k]
            cfg["fechar"] = [{"nome": str(x["nome"]).lower(), "rotulo": str(x.get("rotulo") or x["nome"]),
                              "forcar": bool(x.get("forcar"))}
                             for x in cfg["fechar"] if isinstance(x, dict) and x.get("nome")]
            cfg["limpar"] = [x for x in cfg["limpar"] if isinstance(x, str)]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return cfg


def salvar(cfg: dict) -> None:
    global _mem
    cfg = copy.deepcopy(cfg)
    cfg["versao"] = VERSAO
    cfg["configurado"] = True
    if contexto.simular():
        _mem = cfg
        return
    os.makedirs(contexto.pasta_dados(), exist_ok=True)
    tmp = _caminho() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _caminho())


def esquecer_memoria():
    global _mem
    _mem = None


def resumo(cfg: dict) -> str:
    partes = []
    if cfg["fechar"]:
        partes.append(f"fecha {len(cfg['fechar'])} programa(s)")
    if cfg["limpar"]:
        partes.append("limpa caches")
    if cfg["ajustes"]:
        partes.append("aplica ajustes seguros")
    return (", ".join(partes) or "nada configurado").capitalize()


# ======================================================================= processos
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_u32.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
_u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_u32.IsWindowVisible.argtypes = [wintypes.HWND]
_u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
WM_CLOSE = 0x0010


def _janelas(pids: set) -> list[tuple[int, int, bool]]:
    """[(hwnd, pid, visível)] das janelas de topo destes processos (visíveis ou não, como o taskkill)."""
    saida = []

    def cb(h, _l):
        pid = wintypes.DWORD()
        _u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids:
            saida.append((h, pid.value, bool(_u32.IsWindowVisible(h))))
        return True
    _u32.EnumWindows(_ENUM(cb), 0)
    return saida


def _pasta_windows() -> str:
    return os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows")) + os.sep


def _meus_pids() -> set:
    import psutil
    pids = {os.getpid()}
    try:
        p = psutil.Process()
        pids |= {x.pid for x in p.parents()} | {x.pid for x in p.children(recursive=True)}
    except Exception:
        pass
    return pids


def protegido(nome: str, exe: str | None) -> bool:
    n = (nome or "").lower()
    if n in PROTEGIDOS:
        return True
    if hardware_analyzer.processo_protegido(n):     # programa de caixa, banco local, TEF, suporte remoto…
        return True
    return bool(exe) and os.path.normcase(exe).startswith(_pasta_windows())


def programas_abertos() -> list[dict]:
    """Programas do seu usuário que podem ser fechados, agrupados por executável, do que mais usa RAM ao
    que menos: [{nome, rotulo, ram, n, janela, sugerido}]. Só leitura."""
    import psutil
    try:
        eu = psutil.Process().username()
    except Exception:
        eu = None
    meus = _meus_pids()
    grupos = {}
    for p in psutil.process_iter(["pid", "name", "exe", "username", "memory_info"]):
        i = p.info
        nome = (i.get("name") or "").lower()
        if not nome or i["pid"] in meus or protegido(nome, i.get("exe")):
            continue
        if eu and i.get("username") != eu:          # só os seus (sem dono legível = do sistema)
            continue
        g = grupos.setdefault(nome, {"nome": nome, "rotulo": os.path.splitext(i.get("name") or nome)[0],
                                      "ram": 0, "n": 0, "pids": set(), "janela": False,
                                      "sugerido": nome in SUGERIDOS})
        g["ram"] += (i.get("memory_info").rss if i.get("memory_info") else 0)
        g["n"] += 1
        g["pids"].add(i["pid"])
    vis = {pid for _h, pid, v in _janelas({pid for g in grupos.values() for pid in g["pids"]}) if v}
    for g in grupos.values():
        g["janela"] = bool(g["pids"] & vis)
        del g["pids"]
    return sorted(grupos.values(), key=lambda g: -g["ram"])


# ----------------------------------------------------------------------- programas instalados
_PS_ATALHOS = r"""
$sh = New-Object -ComObject WScript.Shell
$pastas = @("$env:ProgramData\Microsoft\Windows\Start Menu\Programs", "$env:APPDATA\Microsoft\Windows\Start Menu\Programs",
            "$env:USERPROFILE\Desktop", "$env:PUBLIC\Desktop")
$r = foreach ($p in $pastas) { if (Test-Path -LiteralPath $p) {
  Get-ChildItem -LiteralPath $p -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object {
    try { $l = $sh.CreateShortcut($_.FullName); [pscustomobject]@{n=$_.BaseName; a=$l.TargetPath; g=$l.Arguments} } catch {} } } }
# apps da Microsoft Store instalados por você (os do sistema têm SignatureKind = System)
# fora: peças do sistema, Xbox/Game Pass (protegidos pelo app) e a segurança do Windows
$fora = "WinAppRuntime|DesktopAppInstaller|StorePurchaseApp|Xbox|Gaming|SecHealthUI|Handwriting|LanguageExperience|VCLibs|UI\.Xaml|\.NET|WebExperience|Services\.Store"
$st = foreach ($pk in Get-AppxPackage -ErrorAction SilentlyContinue | Where-Object { $_.SignatureKind -eq "Store" -and -not $_.IsFramework -and $_.Name -notmatch $fora }) {
  try { [xml]$m = Get-Content -LiteralPath (Join-Path $pk.InstallLocation "AppxManifest.xml") -ErrorAction Stop
        foreach ($ap in @($m.Package.Applications.Application)[0]) { if ($ap.Executable) {
          $nome = $m.Package.Properties.DisplayName
          if ($nome -like "ms-resource:*") { $nome = $pk.Name.Split(".")[-1] }
          [pscustomobject]@{n=$nome; a=(Join-Path $pk.InstallLocation $ap.Executable); g=""} } } } catch {} }
@($r) + @($st) | ConvertTo-Json -Compress
"""
# instaladores, desinstaladores e utilitários de manutenção: não são "programas abertos" para fechar
_NAO_PROGRAMA = ("unins", "uninst", "setup", "install", "update.exe", "updater", "reset", "crashhandler",
                 "crashreport", "elevate", "kernelmodule", "redist", "-amd64", "-win64", "-x64.exe")
_EXCLUIR_PALAVRAS_SEGURANCA = ("defender", "avast", "avg", "kaspersky", "eset", "bitdefender", "norton",
                               "mcafee", "malwarebytes", "sophos", "trendmicro", "webroot",
                               # anti-cheats: fechar pode quebrar o jogo ou dar banimento por "adulteração"
                               "anti-cheat", "anticheat", "easyanticheat", "battleye", "vanguard", "vgc", "faceit")


NOMES_AMIGAVEIS = {"ScreenSketch": "Ferramenta de Captura", "WindowsAlarms": "Relógio",
                   "WindowsCalculator": "Calculadora", "WindowsNotepad": "Bloco de Notas",
                   "WindowsTerminal": "Terminal", "ZuneMusic": "Media Player", "Photos": "Fotos",
                   "XFast : PC Optimizer": "XFast"}


def _exe_de_atalho(alvo: str, args: str) -> str | None:
    """Nome do executável que o atalho realmente abre (o Discord usa Update.exe --processStart Discord.exe)."""
    import re
    m = re.search(r"--processStart\s+\"?([^\s\"]+\.exe)", args or "", re.I)
    if m:
        return m.group(1)
    return os.path.basename(alvo) if alvo and alvo.lower().endswith(".exe") else None


def _vale_listar(nome: str, caminho: str | None) -> bool:
    n = nome.lower()
    if any(x in n for x in _NAO_PROGRAMA) or protegido(n, caminho):
        return False
    c = (caminho or "").lower()
    return not any(x in c or x in n for x in _EXCLUIR_PALAVRAS_SEGURANCA)


def _do_registro() -> list[tuple[str, str, str]]:
    """(rótulo, nome do exe, caminho) dos programas instalados: o ícone do desinstalador costuma ser o exe."""
    import winreg
    saida = []
    for raiz, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                      (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                      (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")):
        try:
            k = winreg.OpenKey(raiz, sub)
        except OSError:
            continue
        with k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as app:
                        nome = winreg.QueryValueEx(app, "DisplayName")[0]
                        icone = winreg.QueryValueEx(app, "DisplayIcon")[0]
                except OSError:
                    continue
                caminho = str(icone).split(",")[0].strip().strip('"')
                if caminho.lower().endswith(".exe"):
                    saida.append((str(nome), os.path.basename(caminho), caminho))
    return saida


def programas_instalados() -> list[dict]:
    """Programas instalados (atalhos do menu Iniciar e da Área de Trabalho + registro de programas), um por
    executável: [{nome, rotulo, caminho}]. Só leitura (~1 s: o PowerShell lê os atalhos)."""
    from core.sistema import powershell
    achados = {}

    def add(rotulo, exe, caminho):
        if not exe or not _vale_listar(exe, caminho):
            return
        chave = exe.lower()
        atual = achados.get(chave)
        if atual is None or len(rotulo) < len(atual["rotulo"]):
            achados[chave] = {"nome": chave, "rotulo": rotulo, "caminho": caminho}

    try:
        s = powershell(_PS_ATALHOS, timeout=60)
        dados = json.loads(s.out) if s.ok and s.out.strip() else []
        for x in dados if isinstance(dados, list) else [dados]:
            alvo, args, rot = x.get("a") or "", x.get("g") or "", x.get("n") or ""
            if rot.lower().startswith(("uninstall", "desinstalar")):
                continue
            exe = _exe_de_atalho(alvo, args)
            if exe:
                add(rot.replace(" - Atalho", "").strip(), exe,
                    alvo if os.path.basename(alvo).lower() == exe.lower() else os.path.join(os.path.dirname(alvo), exe))
    except Exception as e:
        logger.info("Otimizar agora", f"não foi possível ler os atalhos ({e})")
    try:
        for rot, exe, caminho in _do_registro():
            if exe.lower() not in achados:
                add(rot, exe, caminho)
    except Exception:
        pass
    for a in achados.values():
        a["rotulo"] = NOMES_AMIGAVEIS.get(a["rotulo"], a["rotulo"])
    return sorted(achados.values(), key=lambda a: a["rotulo"].lower())


def _postar_fechar(hwnd) -> None:
    _u32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def _matar(proc) -> None:
    proc.kill()


def _procs_de(nome: str, meus: set) -> list:
    import psutil
    return [p for p in psutil.process_iter(["pid", "name", "exe", "memory_info"])
            if (p.info.get("name") or "").lower() == nome and p.pid not in meus
            and not protegido(nome, p.info.get("exe"))]


def _ram(procs) -> int:
    return sum(p.info["memory_info"].rss for p in procs if p.info.get("memory_info"))


def fechar_programas(itens: list[dict], espera_s: float = ESPERA_FECHAR_S, espera_volta_s: float = 3.0) -> list:
    """Fecha vários programas DE UMA VEZ. [(item, ok, detalhe, bytes de RAM)] só dos que estavam abertos.

    1. pede para fechar todos ao mesmo tempo (WM_CLOSE em todas as janelas de topo, como o taskkill sem /f);
    2. espera até espera_s;
    3. o que continuou aberto:
       • SEM janela visível (foi para perto do relógio, ou roda em segundo plano) → fechado à força;
       • COM janela visível → pode estar perguntando se quer salvar: fica aberto;
    Programas marcados com "Finalizar tarefa" pulam o pedido: são encerrados na hora (o que não foi salvo
    se perde), como "Finalizar tarefa" no Gerenciador de Tarefas;
    4. confere se algum voltou a abrir sozinho (iniciado por um serviço ou pelo Windows) e avisa."""
    import psutil
    meus = _meus_pids()
    grupos = []
    for it in itens:
        procs = _procs_de(it["nome"].lower(), meus)
        if procs:
            grupos.append((it, procs, _ram(procs)))
    if not grupos:
        return []
    if contexto.simular():
        for it, procs, _r in grupos:
            logger.info("Otimizar agora", f"[SIMULAÇÃO] faria: fechar {it['nome']} ({len(procs)} processo(s))")
        return [(it, True, f"Simulado: fecharia {len(procs)} processo(s)", 0) for it, procs, _r in grupos]

    # "Finalizar tarefa" (como no Gerenciador de Tarefas): encerra já, sem pedir para fechar nem esperar
    finalizar = [p for it, procs, _r in grupos if it.get("forcar") for p in procs]
    for p in finalizar:
        try:
            _matar(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    gentis = [p for it, procs, _r in grupos if not it.get("forcar") for p in procs]
    for h, _pid, _v in (_janelas({p.pid for p in gentis}) if gentis else []):
        try:
            _postar_fechar(h)
        except Exception:
            pass
    _, vivos = psutil.wait_procs(gentis + finalizar, timeout=espera_s if gentis else 3)
    vivos_pids = {p.pid for p in vivos}
    com_janela = {pid for _h, pid, v in _janelas(vivos_pids) if v}

    forcados, mantidos = {}, {}
    for it, procs, _r in grupos:
        restantes = [p for p in procs if p.pid in vivos_pids]
        if not restantes:
            continue
        if it.get("forcar") or not any(p.pid in com_janela for p in restantes):   # finalizar: 2ª tentativa
            for p in restantes:
                try:
                    _matar(p)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            forcados[it["nome"]] = restantes
        else:
            mantidos[it["nome"]] = restantes
    if forcados:
        _, ainda = psutil.wait_procs([p for r in forcados.values() for p in r], timeout=3)
        ainda_pids = {p.pid for p in ainda}
    else:
        ainda_pids = set()
    if (forcados or finalizar) and espera_volta_s:
        time.sleep(espera_volta_s)

    saida = []
    for it, procs, ram in grupos:
        nome = it["nome"]
        originais = {p.pid for p in procs}
        if nome in mantidos:
            fechados = [p for p in procs if p.pid not in vivos_pids]
            det = ("continua aberto com uma janela na tela: pode estar perguntando se quer salvar algo. Marque "
                   "\"Finalizar tarefa\" na configuração para fechar na hora")
            saida.append((it, False, det, _ram(fechados)))
            logger.registrar("Otimizar agora", f"{nome} aberto", "continuou aberto", False, det)
            continue
        sobrou = [p for p in forcados.get(nome, []) if p.pid in ainda_pids]
        if sobrou:
            det = "o Windows não deixou fechar (protegido ou de outro usuário)"
            saida.append((it, False, det, 0))
            logger.registrar("Otimizar agora", f"{nome} aberto", "continuou aberto", False, det)
            continue
        if it.get("forcar"):
            det = "tarefa finalizada"
        else:
            det = "fechado" if nome not in forcados else "fechado (estava em segundo plano ou não respondeu)"
        novos = ([p for p in _procs_de(nome, meus) if p.pid not in originais]
                 if nome in forcados or it.get("forcar") else [])
        if novos:
            det += "; mas abriu de novo sozinho (é iniciado por um serviço ou pelo Windows)"
        saida.append((it, not novos, det, ram))
        logger.registrar("Otimizar agora", f"{nome} aberto", det, not novos)
    return saida


def fechar_programa(nome: str, forcar: bool = False, espera_s: float = ESPERA_FECHAR_S) -> tuple[bool, str, int]:
    """Um programa só (atalho de fechar_programas)."""
    r = fechar_programas([{"nome": nome, "rotulo": nome, "forcar": forcar}], espera_s)
    return (True, "não estava aberto", 0) if not r else r[0][1:]


# ======================================================================= execução
def executar(cfg: dict, progresso=lambda i, n, txt: None, admin: bool | None = None,
             ligar_protecao=lambda msg: False) -> dict:
    """Roda tudo o que está configurado. Devolve {linhas: [(ok, título, detalhe)], ram, bytes,
    fechados, requer_reinicio}."""
    from core.admin import eh_admin
    from core.formato import formatar_bytes
    admin = eh_admin() if admin is None else admin
    simular = contexto.simular()
    linhas, ram_total, bytes_total, fechados, reiniciar = [], 0, 0, 0, False
    alvos = [a for a in limpeza.ALVOS if a.id in cfg["limpar"]]
    n = len(cfg["fechar"]) + len(alvos) + (1 if cfg["dns"] else 0) + (1 if cfg["ajustes"] else 0)
    i = 0
    logger.info("Otimizar agora", "início: " + resumo(cfg))

    # o Hardware Analyzer pode ter descoberto que um programa da lista é do trabalho (ex.: o caixa).
    # Na 1ª vez neste PC a análise pode estar rodando: espera, para não fechar o caixa antes de saber.
    if cfg["fechar"] and not hardware_analyzer.aguardar_analise():
        linhas.append((False, "Fechar programas", "pulado: a análise deste PC ainda não terminou (por segurança "
                                                  "nenhum programa foi fechado)"))
        cfg = dict(cfg, fechar=[])
    a_fechar = []
    for item in cfg["fechar"]:
        motivo = hardware_analyzer.processo_protegido(item["nome"])
        if motivo:
            linhas.append((True, f"Manter {item['rotulo']} aberto", f"protegido pelo Hardware Analyzer: {motivo}"))
            logger.info("Otimizar agora", f"{item['nome']} não foi fechado: protegido ({motivo})")
        else:
            a_fechar.append(item)
    if a_fechar:
        progresso(i, n, f"Fechando {len(a_fechar)} programa(s)…")
        try:
            res = fechar_programas(a_fechar)
        except Exception as e:
            res = [({"rotulo": "Programas"}, False, f"erro: {e}", 0)]
        for item, ok, det, ram in res:
            linhas.append((ok, f"Fechar {item['rotulo']}", det + (f" · {formatar_bytes(ram)} de RAM" if ram else "")))
            fechados += 1 if ok or det.startswith("fechado") else 0
            ram_total += ram
    i += len(cfg["fechar"])

    for a in alvos:
        progresso(i, n, f"Limpando: {a.nome}…")
        i += 1
        if a.requer_admin and not admin and not simular:
            linhas.append((False, a.nome, "precisa do app aberto como administrador; ficou de fora"))
            continue
        try:
            m = limpeza.medir(a)
            if m.n == 0:
                linhas.append((True, a.nome, "já estava limpo"))
                continue
            r = limpeza.limpar(a, m)
            bytes_total += r.bytes_liberados
            linhas.append((r.ok, a.nome, r.mensagem))
        except Exception as e:
            linhas.append((False, a.nome, f"erro: {e}"))

    if cfg["dns"]:
        progresso(i, n, "Limpando o cache de DNS…")
        i += 1
        from core import reparos
        r = reparos.executar(reparos.por_id("dns"), admin=admin)
        linhas.append((r.ok, "Cache de DNS", "limpo" if r.ok and not simular else r.linhas[-1][2]))

    if cfg["ajustes"]:
        progresso(i, n, "Conferindo os ajustes seguros…")
        i += 1
        from core import otimizacao_maxima
        try:
            plano = otimizacao_maxima.planejar(admin)
            plano.limpeza = []
            if not plano.pendentes:
                linhas.append((True, "Ajustes seguros", f"todos já aplicados ({len(plano.ja_aplicados)})"))
            elif not admin and not simular:
                linhas.append((False, "Ajustes seguros", f"{len(plano.pendentes)} pendente(s): precisam de "
                                                         "administrador"))
            else:
                res = otimizacao_maxima.executar(plano, lambda a, b, t: progresso(i - 1, n, t),
                                                 confirmar_sem_ponto=lambda _m: False,
                                                 ligar_protecao=ligar_protecao)
                if res is None:
                    linhas.append((False, "Ajustes seguros", "não aplicados: o ponto de restauração não pôde ser "
                                                             "criado (aplique pela aba Ajustes se quiser)"))
                else:
                    ok = sum(1 for a in res["ajustes"] if a["ok"])
                    linhas.append((ok == len(res["ajustes"]), "Ajustes seguros",
                                   f"{ok} de {len(res['ajustes'])} aplicado(s); desfazíveis pelo Histórico"))
                    reiniciar = res["requer_reinicio"]
        except Exception as e:
            linhas.append((False, "Ajustes seguros", f"erro: {e}"))

    progresso(n, n, "Concluído")
    logger.info("Otimizar agora", f"fim: {fechados} programa(s) fechado(s), {formatar_bytes(bytes_total)} limpos")
    return {"linhas": linhas, "ram": ram_total, "bytes": bytes_total, "fechados": fechados,
            "requer_reinicio": reiniciar}
