"""Aba Programas: lista o que está instalado, classifica cada programa conforme o perfil DESTE PC
(Hardware Analyzer) e desinstala vários de uma vez.

Classificação (nivel):
  bloqueado ........ "Não desinstalar": recomendação forte, NÃO uma trava (a pessoa pode desinstalar mesmo
                     assim, com uma confirmação a mais). Protegido por você ou pelo analisador (caixa, TEF,
                     banco local, suporte remoto), drivers, bibliotecas que outros programas usam (Visual C++,
                     .NET, WebView2…) e peças do Windows. Só o próprio otimizador fica travado (travado=True):
                     ele não consegue se desinstalar enquanto está aberto.
  nao_recomendado .. pode, mas com aviso (ex.: utilitário do fabricante num notebook, Java num PC comum).
  neutro ........... é seu e só você sabe se usa.
  recomendado ...... sem utilidade para este perfil (propaganda que vem com o Windows, testes de fábrica,
                     "otimizadores" que rodam em segundo plano; jogos e lojas de jogos num caixa).

Desinstalar:
  • sem ponto de restauração: ele não traz um programa de volta (só reinstalando), então só custaria tempo;
  • um de cada vez (o Windows Installer não deixa dois ao mesmo tempo);
  • sozinho quando dá (MSI, Inno Setup, QuietUninstallString, apps da Store); senão abre o desinstalador do
    próprio programa e espera você terminar;
  • confere depois se o programa sumiu mesmo;
  • em simulação, só registra o que faria.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import winreg
from dataclasses import dataclass, field

from core import contexto, hardware_analyzer, historico, logger, protegidos
from core.protecao import app_protegido
from core.sistema import aspas_ps, powershell

BLOQUEADO, NAO_RECOMENDADO, NEUTRO, RECOMENDADO = "bloqueado", "nao_recomendado", "neutro", "recomendado"
ORDEM = {RECOMENDADO: 0, NEUTRO: 1, NAO_RECOMENDADO: 2, BLOQUEADO: 3}
ESPERA_INTERATIVO_S = 15 * 60       # desinstalador com janela: quanto esperar você terminar
CREATE_NO_WINDOW = 0x08000000

_CHAVES = ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM"),
           (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", "HKLM32"),
           (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", "HKCU"))


# ===================================================================== regras (extensível: só listas)
def _re(*palavras: str) -> re.Pattern:
    return re.compile("|".join(palavras), re.I)


R_PROPRIO = _re(r"otimizador windows", r"hardware analyzer")
R_RUNTIME = _re(r"visual c\+\+", r"redistributable", r"vcredist", r"\.net (framework|runtime|desktop)",
                r"microsoft \.net", r"desktop runtime", r"asp\.net", r"directx", r"webview2",
                r"\bruntime\b", r"windows sdk", r"software development kit", r"gameinput", r"openal",
                r"vulkan", r"physx", r"speech (platform|recognition)", r"anti-?cheat|easyanticheat|battleye|denuvo",
                r"pawnio", r"virtualhid", r"redist")
R_WINDOWS = _re(r"microsoft edge\b", r"update health tools", r"pc health check", r"application ?compatibility",
                r"experi[eê]ncia local|language ?experience|local experience pack", r"handwriting|manuscrita",
                r"(av1|avc|hevc|heif|vp9|webp|raw|mpeg-?2|webmedia|webm)\w*?(video|image)?\w*?extension", r"winappruntime",
                r"winget|package manager|desktopappinstaller", r"crossdevice|vínculo|phone link", r"web experience")
R_DRIVER = _re(r"\bdriver", r"\bdrivers\b", r"chipset", r"controlador", r"firmware", r"management engine",
               r"serial io", r"rapid storage", r"optane", r"high definition audio", r"realtek",
               r"radeon software", r"amd software", r"nvidia (graphics|hd audio|control panel|app)", r"geforce",
               r"intel\(r\)|intel®|intel graphics|intel arc", r"touchpad|synaptics|elan smart|precision pad",
               r"bluetooth", r"wi-?fi|wireless lan|wlan", r"thunderbolt", r"usb 3", r"dolby", r"waves maxx",
               r"conexant", r"smart ?card|leitor de cart", r"impressora|printer|scanner")
R_PERIFERICO_CAIXA = _re(r"\belgin\b", r"bematech", r"epson tm", r"daruma", r"\bsweda\b", r"gertec", r"tanca",
                         r"control ?id", r"\bzebra\b", r"honeywell", r"datalogic", r"\bsat\b", r"\bmfe\b",
                         r"sitef", r"\btef\b", r"pin ?pad", r"nfc-?e", r"nfce", r"emissor", r"sefaz",
                         r"certificado digital", r"safenet", r"safenet authentication")
R_BANCO = _re(r"firebird", r"mysql", r"mariadb", r"postgres", r"sql server", r"interbase", r"sqlite")
R_JAVA = _re(r"\bjava\b", r"\bjre\b", r"\bjdk\b", r"openjdk", r"temurin", r"corretto")
R_REMOTO = _re(r"anydesk", r"teamviewer", r"rustdesk", r"supremo", r"ammyy", r"splashtop", r"vnc",
               r"chrome remote desktop", r"quick ?assist")
R_ANTIVIRUS_TESTE = _re(r"mcafee", r"norton", r"avast", r"\bavg\b", r"avira", r"panda dome", r"bitdefender",
                        r"kaspersky", r"eset", r"trend micro", r"total ?av", r"pc matic", r"360 total")
R_FABRICANTE_NOTEBOOK = _re(r"lenovo vantage", r"lenovo (system|power|hotkey|utility)", r"dell power manager",
                            r"dell (optimizer|command)", r"hp (support assistant|hotkey|system event|programmable)",
                            r"myasus", r"armoury crate", r"asus (system control|battery)", r"acer (quick access|care)",
                            r"samsung settings", r"msi center", r"dragon center", r"clevo|control center")
R_PROPAGANDA = _re(r"wildtangent", r"booking\.com", r"expressvpn", r"candy ?crush", r"bubble witch", r"farm heroes",
                   r"march of empires", r"hidden city", r"royal match", r"tiktok", r"\binstagram\b", r"facebook",
                   r"\blinkedin\b", r"disney\+?", r"prime ?video", r"\bnetflix\b", r"spotify promo",
                   r"webadvisor", r"utorrent", r"bittorrent", r"ask toolbar", r"yahoo", r"conduit", r"bing bar",
                   r"solitaire", r"clipchamp", r"microsoft (notícias|news|clima|weather|start)\b", r"\bdicas\b|get started",
                   r"obter ajuda|get help", r"office hub|microsoft 365 \(office", r"power automate", r"\bpessoas\b|^people$",
                   r"feedback hub|hub de comentários", r"filmes e tv|movies & tv", r"mapas|maps$",
                   r"bingnews|bingweather|bingsearch|getstarted|gethelp|microsoftsolitaire|officehub|zunevideo|windowsmaps")
R_OTIMIZADOR_DE_FUNDO = _re(r"ccleaner", r"driver booster", r"driver easy", r"advanced systemcare", r"iobit",
                            r"wise care", r"reimage", r"restoro", r"pc optimizer", r"pc cleaner", r"avast cleanup",
                            r"avg tuneup", r"glary", r"razer cortex", r"segurazo", r"outbyte", r"slimware")
R_JOGOS = _re(r"\bsteam\b", r"epic games", r"\bea app\b", r"electronic arts", r"origin\b", r"ubisoft",
              r"battle\.net", r"riot (client|vanguard)", r"league of legends", r"valorant", r"roblox", r"minecraft",
              r"gog galaxy", r"\bxbox\b", r"free fire|bluestacks|ldplayer|gameloop", r"\bjogo\b|\bgame\b")
R_PASTA_JOGO = _re(r"steamapps", r"steam://uninstall", r"\\epic games\\", r"gog galaxy\\games", r"\\gog games",
                   r"ubisoft game launcher\\games", r"\\ea games", r"origin games", r"riot games", r"xboxgames",
                   r"battle\.net\\", r"\\games\\")
R_LAZER = _re(r"\bspotify\b", r"\bdiscord\b", r"\btwitch\b", r"\bdeezer\b", r"\bvlc\b", r"kmplayer", r"\bobs studio\b",
              r"whatsapp|telegram")       # no caixa: neutro com observação (WhatsApp costuma ser do trabalho)


@dataclass
class Perfil:
    conhecido: bool = False
    caixa: bool = False
    tipo: str | None = None              # desktop / notebook / mini_pc / workstation …
    portatil: bool = False
    fraco: bool = False
    rotulo: str = "sem análise do PC"
    exes_protegidos: dict = field(default_factory=dict)   # {exe: motivo} do analisador


def perfil_atual() -> Perfil:
    doc = hardware_analyzer.carregar()
    if not doc:
        return Perfil()
    disp, perf, prot = doc.get("dispositivo") or {}, doc.get("perfil") or {}, doc.get("protecoes") or {}
    classe = (perf.get("classe_desempenho") or (doc.get("desempenho") or {}).get("classe") or "").lower()
    p = Perfil(conhecido=True, caixa=bool(prot.get("modo_pdv_ativo")), tipo=disp.get("tipo"),
               portatil=bool(disp.get("portatil")) or disp.get("tipo") == "notebook",
               fraco=classe in ("fraco", "basico", "básico", "muito_fraco", "entrada"))
    partes = [disp.get("rotulo") or (disp.get("tipo") or "PC")]
    if p.caixa:
        partes.insert(0, "Máquina de caixa (PDV)")
    if p.fraco:
        partes.append("PC fraco")
    p.rotulo = " · ".join(partes)
    for x in prot.get("processos_nunca_fechar") or []:
        if x.get("processo"):
            p.exes_protegidos[str(x["processo"]).lower()] = x.get("motivo") or "protegido pelo Hardware Analyzer"
    return p


def classificar(prog: dict, perfil: Perfil) -> tuple[str, str]:
    """(nivel, motivo) de um programa {nome, editor, local, exes, tipo, pacote} para este perfil."""
    nome = prog.get("nome") or ""
    texto = f"{nome} {prog.get('editor') or ''} {prog.get('pacote') or ''}"

    if protegidos.programa_protegido(nome):
        return BLOQUEADO, "Protegido por você"
    meus = protegidos.exes_protegidos()
    for exe in prog.get("exes") or []:
        if exe in meus:
            return BLOQUEADO, f"Protegido por você ({exe})"
        if exe in perfil.exes_protegidos:
            return BLOQUEADO, f"Protegido pelo Hardware Analyzer: {perfil.exes_protegidos[exe]}"
    if R_PROPRIO.search(nome):
        return BLOQUEADO, "É o próprio otimizador"
    if R_OTIMIZADOR_DE_FUNDO.search(nome):
        return RECOMENDADO, "\"Otimizador\" que roda em segundo plano: pesa mais do que ajuda (este app já faz isso)"
    if prog.get("tipo") == "store" and app_protegido(prog.get("pacote") or ""):
        return BLOQUEADO, "Peça do Windows ou da loja"
    if R_WINDOWS.search(texto):
        return BLOQUEADO, "Peça do Windows (abrir fotos e vídeos, idioma, navegador do sistema, instalador de apps)"
    if R_RUNTIME.search(nome):
        return BLOQUEADO, "Biblioteca usada por outros programas (tirar pode fazer outros programas pararem de abrir)"
    if R_PERIFERICO_CAIXA.search(texto):
        if perfil.caixa:
            return BLOQUEADO, "Periférico/serviço do caixa (impressora, leitor, SAT, TEF, certificado)"
        return NAO_RECOMENDADO, "Parece de periférico de trabalho (impressora fiscal, leitor, SAT, TEF ou certificado)"
    if R_DRIVER.search(nome):
        return BLOQUEADO, "Driver ou peça do hardware"
    if R_BANCO.search(nome):
        if perfil.caixa:
            return BLOQUEADO, "Banco de dados: o sistema do caixa pode guardar as vendas nele"
        return NAO_RECOMENDADO, "Banco de dados: algum programa pode depender dele"
    if R_JAVA.search(nome):
        if perfil.caixa:
            return BLOQUEADO, "Java: muitos sistemas de caixa e de emissão fiscal precisam dele"
        return NAO_RECOMENDADO, "Java: alguns programas (bancos, sistemas de empresa) precisam dele"
    if R_REMOTO.search(nome):
        if perfil.caixa:
            return BLOQUEADO, "Acesso remoto: o suporte do caixa usa para atender"
        return NAO_RECOMENDADO, "Acesso remoto: se alguém dá suporte neste PC, ele usa"
    if R_FABRICANTE_NOTEBOOK.search(nome):
        if perfil.portatil:
            return NAO_RECOMENDADO, "Do fabricante do notebook: controla bateria, teclas de função e ventoinha"
        return NEUTRO, "Utilitário do fabricante"
    if R_PROPAGANDA.search(texto):
        return RECOMENDADO, "Propaganda ou app de teste que vem instalado"
    if R_ANTIVIRUS_TESTE.search(nome):
        return NEUTRO, "Antivírus: se for só o teste que veio de fábrica, pode tirar (o Windows Defender assume). " \
                       "Se você pagou por ele, mantenha"
    if prog.get("jogo") or R_JOGOS.search(texto):
        if perfil.caixa:
            return RECOMENDADO, "Jogo ou loja de jogos num computador de caixa"
        return NEUTRO, "Jogo ou loja de jogos"
    if R_LAZER.search(nome):
        if perfil.caixa and not re.search(r"whatsapp|telegram", nome, re.I):
            return RECOMENDADO, "Lazer num computador de caixa: ocupa memória e pode abrir sozinho"
        return NEUTRO, "Pode ser usado no trabalho"
    if not perfil.conhecido:
        return NEUTRO, "Só você sabe se usa (o PC ainda não foi analisado)"
    return NEUTRO, "Só você sabe se usa"


# ===================================================================== leitura
def _ler(chave, nome, padrao=None):
    try:
        return winreg.QueryValueEx(chave, nome)[0]
    except OSError:
        return padrao


def _exes_da_pasta(local: str | None, icone: str | None) -> list[str]:
    exes = set()
    if icone:
        c = str(icone).split(",")[0].strip().strip('"')
        if c.lower().endswith(".exe"):
            exes.add(os.path.basename(c).lower())
            local = local or os.path.dirname(c)
    if local and os.path.isdir(local):
        try:
            for i, n in enumerate(os.listdir(local)):
                if i > 300:
                    break
                if n.lower().endswith(".exe") and not n.lower().startswith(("unins", "uninst")):
                    exes.add(n.lower())
        except OSError:
            pass
    return sorted(exes)


def _data(txt) -> str | None:
    t = str(txt or "")
    return f"{t[6:8]}/{t[4:6]}/{t[:4]}" if re.fullmatch(r"\d{8}", t) else None


def _win32() -> list[dict]:
    vistos, saida = set(), []
    for raiz, sub, rot in _CHAVES:
        try:
            k = winreg.OpenKey(raiz, sub, 0, winreg.KEY_READ)
        except OSError:
            continue
        with k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    nome_chave = winreg.EnumKey(k, i)
                    with winreg.OpenKey(k, nome_chave) as app:
                        nome = _ler(app, "DisplayName")
                        unins = _ler(app, "UninstallString")
                        if not nome or not unins or _ler(app, "SystemComponent") == 1 or _ler(app, "ParentKeyName"):
                            continue
                        if str(_ler(app, "ReleaseType", "")).lower() in ("update", "hotfix", "security update"):
                            continue
                        if re.match(r"(security )?update for|\(kb\d+\)|^kb\d+", str(nome), re.I):
                            continue
                        chave_dup = (str(nome).lower(), str(_ler(app, "DisplayVersion") or ""))
                        if chave_dup in vistos:
                            continue
                        vistos.add(chave_dup)
                        local = _ler(app, "InstallLocation")
                        tam = _ler(app, "EstimatedSize")
                        saida.append({
                            "id": f"{rot}\\{nome_chave}", "tipo": "win32", "nome": str(nome).strip(),
                            "editor": str(_ler(app, "Publisher") or "").strip(),
                            "versao": str(_ler(app, "DisplayVersion") or ""),
                            "tamanho": int(tam) * 1024 if isinstance(tam, int) and tam > 0 else None,
                            "data": _data(_ler(app, "InstallDate")),
                            "local": str(local) if local else None,
                            "exes": _exes_da_pasta(str(local) if local else None, _ler(app, "DisplayIcon")),
                            "_unins": str(unins), "_quiet": _ler(app, "QuietUninstallString"),
                            "_msi": _ler(app, "WindowsInstaller") == 1, "_chave": nome_chave,
                            "jogo": bool(R_PASTA_JOGO.search(f"{local or ''} {unins}")),
                        })
                except OSError:
                    continue
    return saida


_PS_STORE = r"""
$r = foreach ($pk in Get-AppxPackage -PackageTypeFilter Main -ErrorAction SilentlyContinue |
    Where-Object { -not $_.IsFramework -and -not $_.NonRemovable -and $_.SignatureKind -ne "System" }) {
  $nome = $null
  try { [xml]$m = Get-Content -LiteralPath (Join-Path $pk.InstallLocation "AppxManifest.xml") -Encoding UTF8 -ErrorAction Stop
        $nome = $m.Package.Properties.DisplayName
        $editor = $m.Package.Properties.PublisherDisplayName } catch {}
  if (-not $nome -or $nome -like "ms-resource:*") { $nome = $null }
  if ($editor -like "ms-resource:*") { $editor = $null }
  [pscustomobject]@{p=$pk.Name; f=$pk.PackageFullName; n=$nome; e=$editor; v=$pk.Version.ToString()} }
@($r) | ConvertTo-Json -Compress
"""
NOMES_STORE = {"microsoft.bingnews": "Notícias (Microsoft Start)", "microsoft.bingweather": "Clima",
               "microsoft.getstarted": "Dicas", "microsoft.gethelp": "Obter Ajuda",
               "microsoft.microsoftsolitairecollection": "Microsoft Solitaire Collection",
               "microsoft.microsoftofficehub": "Microsoft 365 (Office Hub)", "microsoft.zunevideo": "Filmes e TV",
               "microsoft.people": "Pessoas", "microsoft.windowsmaps": "Mapas", "microsoft.todos": "Microsoft To Do",
               "microsoft.powerautomatedesktop": "Power Automate", "clipchamp.clipchamp": "Clipchamp",
               "microsoft.windowscalculator": "Calculadora", "microsoft.windowsnotepad": "Bloco de Notas",
               "microsoft.windowsterminal": "Terminal", "microsoft.screensketch": "Ferramenta de Captura",
               "microsoft.windowsalarms": "Relógio", "microsoft.zunemusic": "Media Player",
               "microsoft.paint": "Paint", "microsoft.windowscamera": "Câmera",
               "microsoft.windowssoundrecorder": "Gravador de Som", "microsoft.yourphone": "Vincular ao Celular"}


def _store() -> list[dict]:
    s = powershell(_PS_STORE, timeout=90)
    if not s.ok or not s.out.strip():
        return []
    try:
        dados = json.loads(s.out)
    except ValueError:
        return []
    saida = []
    for x in dados if isinstance(dados, list) else [dados]:
        pac = str(x.get("p") or "")
        if not pac or not x.get("f"):
            continue
        nome = NOMES_STORE.get(pac.lower()) or x.get("n") or pac.split(".")[-1]
        saida.append({"id": "store\\" + x["f"], "tipo": "store", "nome": str(nome), "pacote": pac,
                      "editor": str(x.get("e") or ""), "versao": str(x.get("v") or ""), "tamanho": None,
                      "data": None, "local": None, "exes": [], "_full": x["f"]})
    return saida


def listar() -> dict:
    """{perfil, programas: [...]} — só leitura (~1–3 s por causa dos apps da Store)."""
    perfil = perfil_atual()
    progs = []
    try:
        progs += _win32()
    except Exception as e:
        logger.info("Programas", f"não foi possível ler os programas instalados: {e}")
    try:
        progs += _store()
    except Exception as e:
        logger.info("Programas", f"não foi possível ler os apps da Store: {e}")
    for p in progs:
        p["nivel"], p["motivo"] = classificar(p, perfil)
        p["travado"] = bool(R_PROPRIO.search(p["nome"]))
        p["modo"] = _modo(p)
    progs.sort(key=lambda p: (ORDEM[p["nivel"]], p["nome"].lower()))
    return {"perfil": perfil, "programas": progs}


def publico(p: dict) -> dict:
    """Sem os campos internos (comandos), para a tela."""
    return {k: v for k, v in p.items() if not k.startswith("_")}


# ===================================================================== como desinstalar
_GUID = re.compile(r"\{[0-9A-F-]{36}\}", re.I)


def _modo(p: dict) -> str:
    """'sozinho' (sem janela) ou 'janela' (abre o desinstalador do programa)."""
    if p["tipo"] == "store":
        return "sozinho"
    if p.get("_quiet"):
        return "sozinho"
    u = p.get("_unins") or ""
    if (p.get("_msi") or "msiexec" in u.lower()) and (_GUID.search(u) or _GUID.fullmatch(p.get("_chave") or "")):
        return "sozinho"
    if (p.get("_chave") or "").lower().endswith("_is1"):           # Inno Setup
        return "sozinho"
    return "janela"


def comando(p: dict) -> str:
    """Linha de comando que desinstala (sem executar)."""
    if p["tipo"] == "store":
        return f"Remove-AppxPackage -Package {aspas_ps(p['_full'])}"
    if p.get("_quiet"):
        return str(p["_quiet"])
    u = (p.get("_unins") or "").strip()
    if p.get("_msi") or "msiexec" in u.lower():
        g = _GUID.search(u) or _GUID.fullmatch(p.get("_chave") or "")
        if g:
            return f"msiexec.exe /x {g.group(0)} /qn /norestart"
    if (p.get("_chave") or "").lower().endswith("_is1"):
        return f"{u} /VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
    return u


def _ainda_instalado(p: dict) -> bool:
    if p["tipo"] == "store":
        s = powershell(f"if (Get-AppxPackage -Name {aspas_ps(p['pacote'])} -ErrorAction SilentlyContinue) "
                       "{ 'sim' } else { 'nao' }", timeout=60)
        return "sim" in (s.out or "")
    rot, _, chave = p["id"].partition("\\")
    for raiz, sub, r in _CHAVES:
        if r == rot:
            try:
                winreg.CloseKey(winreg.OpenKey(raiz, sub + "\\" + chave))
                return True
            except OSError:
                return False
    return False


def _rodar(cmd: str, timeout: int, janela: bool) -> int | None:
    flags = 0 if janela else CREATE_NO_WINDOW
    try:
        return subprocess.run(cmd, timeout=timeout, creationflags=flags, capture_output=not janela).returncode
    except subprocess.TimeoutExpired:
        return None


def desinstalar(ids: list[str], progresso=lambda i, n, t: None, cancelado=lambda: False) -> dict:
    """Desinstala os ids escolhidos (já confirmados na tela). {linhas: [(ok, nome, detalhe)], reiniciar}."""
    dados = listar()
    por_id = {p["id"]: p for p in dados["programas"]}
    escolhidos, linhas = [], []
    for i in ids:
        p = por_id.get(i)
        if p is None:
            linhas.append((False, i.split("\\")[-1], "não está mais instalado"))
        elif p.get("travado"):                                  # confere de novo na hora: nunca confiar na tela
            linhas.append((False, p["nome"], "não desinstalado: " + p["motivo"] +
                           " (desinstale pelas Configurações do Windows com ele fechado)"))
        else:
            escolhidos.append(p)
    if not escolhidos:
        return {"linhas": linhas, "reiniciar": False, "ok": 0, "total": len(ids)}

    n = len(escolhidos)
    sessao = historico.iniciar_sessao("Programas", f"Desinstalar {len(escolhidos)} programa(s)", len(escolhidos))

    ok_total, reiniciar = 0, False
    for k, p in enumerate(escolhidos, start=1):
        if cancelado():
            linhas.append((False, p["nome"], "não feito: você cancelou o restante"))
            continue
        cmd = comando(p)
        janela = p["modo"] == "janela"
        progresso(k - 1, n, (f"Abrindo o desinstalador de {p['nome']} — siga a janela dele…" if janela
                         else f"Desinstalando {p['nome']}…"))
        if contexto.simular():
            msg = f"[SIMULAÇÃO] faria: {cmd}"
            logger.info("Programas", msg)
            linhas.append((True, p["nome"], msg))
            historico.registrar_operacao("programa:" + p["nome"], p["nome"], "desinstalar", True, mensagem=msg)
            ok_total += 1
            continue
        logger.info("Programas", f"desinstalando {p['nome']}: {cmd}")
        try:
            if p["tipo"] == "store":
                s = powershell(cmd + " -ErrorAction Stop", timeout=300)
                codigo = 0 if s.ok else 1
            else:
                codigo = _rodar(cmd, ESPERA_INTERATIVO_S if janela else 900, janela)
            if janela:      # muitos desinstaladores se copiam para a pasta temporária e voltam na hora
                fim = time.time() + ESPERA_INTERATIVO_S
                while _ainda_instalado(p) and time.time() < fim and not cancelado():
                    progresso(k - 1, n, f"Esperando você terminar o desinstalador de {p['nome']}…")
                    time.sleep(2)
            saiu = not _ainda_instalado(p)
            if codigo in (3010, 1641):
                reiniciar = True
            if saiu:
                det = "desinstalado" + (" (pede reinício)" if codigo in (3010, 1641) else "")
            elif codigo is None:
                det = "o desinstalador demorou demais; confira em Configurações › Aplicativos"
            elif janela:
                det = "continua instalado (o desinstalador foi fechado ou cancelado)"
            else:
                det = f"continua instalado (código {codigo})"
        except Exception as e:
            saiu, det = False, f"erro: {e}"
        linhas.append((saiu, p["nome"], det))
        historico.registrar_operacao("programa:" + p["nome"], p["nome"], "desinstalar", saiu,
                                     antes={"versao": p.get("versao"), "editor": p.get("editor")},
                                     mensagem=det, requer_reinicio=reiniciar)
        ok_total += 1 if saiu else 0

    progresso(n, n, "Concluído")
    historico.finalizar_sessao(sessao, "concluida", ok=ok_total, falhas=len(escolhidos) - ok_total)
    logger.info("Programas", f"fim: {ok_total} de {len(escolhidos)} desinstalado(s)")
    return {"linhas": linhas, "reiniciar": reiniciar, "ok": ok_total, "total": len(ids)}
