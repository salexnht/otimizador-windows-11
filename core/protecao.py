"""Lista de proteção: o que o aplicativo NUNCA pode alterar.

Qualquer ServiceTweak ou remoção de app que bata nessas listas é recusada no
momento em que é criada (erro de programação), antes de chegar ao sistema.
"""

# Serviços de rede, Xbox / Game Pass, Store, Windows Update, Defender e o
# mínimo do sistema. Nomes em minúsculas.
SERVICOS_PROTEGIDOS = {
    # Windows Update
    "wuauserv", "waasmedicsvc", "usosvc", "bits", "dosvc", "trustedinstaller",
    # Defender / segurança
    "windefend", "wdnissvc", "wdboot", "wdfilter", "securityhealthservice",
    "sense", "mpssvc", "bfe", "wscsvc", "cryptsvc",
    # Xbox / Game Pass / Gaming Services
    "xblauthmanager", "xblgamesave", "xboxnetapisvc", "xboxgipsvc",
    "gamingservices", "gamingservicesnet", "bcastdvruserservice",
    # Microsoft Store / apps
    "installservice", "clipsvc", "appxsvc", "licensemanager", "wlidsvc",
    "tokenbroker", "staterepository",
    # Rede
    "dhcp", "dnscache", "nlasvc", "netprofm", "nsi", "wlansvc", "wcmsvc",
    "lanmanworkstation", "lanmanserver", "iphlpsvc", "netman", "tcpip",
    "winhttpautoproxysvc", "dot3svc", "lmhosts", "netbt", "sharedaccess",
    # Núcleo do sistema
    "rpcss", "rpceptmapper", "dcomlaunch", "plugplay", "power", "eventlog",
    "schedule", "profsvc", "audiosrv", "audioendpointbuilder", "winmgmt",
    "brokerinfrastructure", "systemeventsbroker", "coremessagingregistrar",
}

# Prefixos de pacotes Appx que nunca serão removidos (Fase 5).
APPS_PROTEGIDOS_PREFIXOS = (
    "microsoft.xbox",               # Xbox, Game Bar, Identity Provider, overlays
    "microsoft.gamingapp",          # app Xbox
    "microsoft.gamingservices",
    "microsoft.windowsstore",
    "microsoft.storepurchaseapp",
    "microsoft.desktopappinstaller",  # winget
    "microsoft.windowsfeedbackhub",   # necessário no Insider
    "microsoft.vclibs", "microsoft.ui.xaml", "microsoft.net.",
    "microsoft.services.store",
    "microsoft.windowsappruntime", "microsoftwindows.",
    "microsoft.windows.",            # componentes do shell
    "microsoft.aad.", "microsoft.accountscontrol",
    "microsoft.secheal", "microsoft.windowsdefender",
    "microsoft.sechealthui",
    "nvidia", "logitech", "discord", "valve",
)


def servico_protegido(nome: str) -> bool:
    return nome.strip().lower() in SERVICOS_PROTEGIDOS


def app_protegido(nome_pacote: str) -> bool:
    return nome_pacote.strip().lower().startswith(APPS_PROTEGIDOS_PREFIXOS)
