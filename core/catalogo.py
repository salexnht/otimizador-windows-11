"""Catálogo das funções de otimização.

As instâncias são criadas UMA vez (cache) para que o estado do modo simulação
persista enquanto o app estiver aberto.
"""

import ctypes
import re
import winreg

from core import registro
from core.sistema import executar
from core.tweaks import (ABA_SEGURA, RISCO_BAIXO, CommandTweak, RegistryTweak,
                         RegValor, ServiceTweak)

HKCU, HKLM = "HKCU", "HKLM"
DW, SZ = winreg.REG_DWORD, winreg.REG_SZ

# ===================================================== Plano de energia
_EQUILIBRADO = "381b4222-f694-41f0-9685-ff5bb260df2e"


def _plano_capturar():
    s = executar(["powercfg", "/getactivescheme"])
    m = re.search(r"([0-9a-fA-F-]{36})\s*\((.+)\)", s.out)
    if not m:
        raise RuntimeError(f"powercfg não respondeu como esperado: {s.texto()[:120]}")
    return {"guid": m.group(1).lower(), "nome": m.group(2).strip()}


def _plano_ativar(guid: str):
    s = executar(["powercfg", "/setactive", guid])
    if not s.ok:
        raise RuntimeError(f"powercfg /setactive falhou: {s.texto()}")


def _plano_restaurar(snap):
    _plano_ativar(snap["guid"])


def _plano() -> CommandTweak:
    return CommandTweak(
        id="plano_equilibrado", nome="Plano de energia Equilibrado", aba=ABA_SEGURA,
        risco=RISCO_BAIXO, requer_reinicio=False,
        descricao="Ativa o plano Equilibrado, o recomendado pela Microsoft para a maioria dos PCs.",
        ganho="Nos processadores atuais (AMD e Intel) o Equilibrado já sobe o clock na hora em que "
              "precisa e economiza energia/temperatura parado. O 'Alto desempenho' costuma aumentar "
              "consumo e calor em repouso com pouco ou nenhum ganho em jogos.",
        efeito_colateral="Nenhum relevante.",
        como_desfazer="Desligue o interruptor: volta ao plano que estava ativo antes.",
        capturar_fn=_plano_capturar,
        esta_aplicado_fn=lambda s: s["guid"] == _EQUILIBRADO,
        aplicar_fn=lambda: _plano_ativar(_EQUILIBRADO),
        restaurar_fn=_plano_restaurar,
        padrao={"guid": _EQUILIBRADO, "nome": "Equilibrado"},
        passos_aplicar=[f"powercfg /setactive {_EQUILIBRADO} (Equilibrado)"],
        passos_restaurar_fn=lambda s: [f"powercfg /setactive {s['guid']} ({s.get('nome', '')})"],
        descrever_fn=lambda s: f"Plano ativo: {s.get('nome', s['guid'])}",
    )


# ===================================================== Hibernação
_POWER = r"SYSTEM\CurrentControlSet\Control\Power"


def hibernacao_ligada() -> bool:
    """Estado da hibernação (usado também pelo Diagnóstico). Ausente = ligada."""
    v = registro.ler(HKLM, _POWER, "HibernateEnabled")
    return (v["valor"] != 0) if v["existe"] else True


def _hib_capturar():
    return {"ligada": hibernacao_ligada()}


def _hib_definir(ligada: bool):
    s = executar(["powercfg", "/hibernate", "on" if ligada else "off"])
    if not s.ok:
        raise RuntimeError(f"powercfg /hibernate falhou: {s.texto()}")


def _hibernacao() -> CommandTweak:
    return CommandTweak(
        id="hibernacao_off", nome="Hibernação desligada", aba=ABA_SEGURA,
        risco=RISCO_BAIXO, requer_reinicio=False,
        descricao="Desliga a hibernação (powercfg /h off) e apaga o hiberfil.sys do C:.",
        ganho="Libera no C: o espaço do hiberfil.sys, que por padrão ocupa cerca de 40% da RAM "
              "(vários GB em PCs com bastante memória).",
        efeito_colateral="Some a opção 'Hibernar' do menu Ligar. A Inicialização Rápida também "
                         "deixa de funcionar (ela depende da hibernação).",
        como_desfazer="Desligue o interruptor: executa powercfg /h on. Atenção: isso recria o "
                      "hiberfil.sys e volta a ocupar esse espaço no C:.",
        capturar_fn=_hib_capturar,
        esta_aplicado_fn=lambda s: not s["ligada"],
        aplicar_fn=lambda: _hib_definir(False),
        restaurar_fn=lambda s: _hib_definir(s["ligada"]),
        padrao={"ligada": True},
        passos_aplicar=["powercfg /hibernate off (apaga o hiberfil.sys)"],
        passos_restaurar_fn=lambda s: [f"powercfg /hibernate {'on' if s['ligada'] else 'off'}"],
        descrever_fn=lambda s: "Hibernação ligada" if s["ligada"] else "Hibernação desligada",
    )


# ===================================================== Transparência e animações
_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
SPI_GETCLIENTAREAANIMATION = 0x1042
SPI_SETCLIENTAREAANIMATION = 0x1043
SPIF_UPDATEINIFILE, SPIF_SENDCHANGE = 0x01, 0x02
HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x001A, 0x0002


def _anim_ler() -> bool:
    v = ctypes.c_bool()
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(v), 0)
    return bool(v.value)


def _anim_definir(ligadas: bool):
    ok = ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETCLIENTAREAANIMATION, 0, ctypes.c_void_p(1 if ligadas else 0),
        SPIF_UPDATEINIFILE | SPIF_SENDCHANGE)
    if not ok:
        raise ctypes.WinError()


def _avisar_tema():
    """Avisa o Explorer de que a transparência mudou (aplica sem reiniciar)."""
    res = ctypes.c_size_t()
    ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0,
                                             "ImmersiveColorSet", SMTO_ABORTIFHUNG, 2000,
                                             ctypes.byref(res))


def _visual_capturar():
    return {"transparencia": registro.ler(HKCU, _PERSONALIZE, "EnableTransparency"),
            "animacoes": _anim_ler()}


def _visual_aplicado(s) -> bool:
    t = s["transparencia"]
    transp_on = t["valor"] != 0 if t["existe"] else True
    return not transp_on and not s["animacoes"]


def _visual_aplicar():
    registro.escrever(HKCU, _PERSONALIZE, "EnableTransparency", DW, 0)
    _avisar_tema()
    _anim_definir(False)


def _visual_restaurar(s):
    t = s["transparencia"]
    if t["existe"]:
        registro.escrever(HKCU, _PERSONALIZE, "EnableTransparency", t["tipo"] or DW, t["valor"])
    else:
        registro.apagar_valor(HKCU, _PERSONALIZE, "EnableTransparency")
    _avisar_tema()
    _anim_definir(s["animacoes"])


def _visual_descrever(s) -> str:
    t = s["transparencia"]
    transp = (t["valor"] != 0) if t["existe"] else True
    return (f"Transparência {'ligada' if transp else 'desligada'}, "
            f"animações {'ligadas' if s['animacoes'] else 'desligadas'}")


def _visual() -> CommandTweak:
    return CommandTweak(
        id="visual_reduzido", nome="Transparência e animações reduzidas", aba=ABA_SEGURA,
        risco=RISCO_BAIXO, requer_reinicio=False,
        descricao="Desliga o efeito de vidro (transparência) e as animações de janelas e menus.",
        ganho="Interface mais 'seca' e responsiva; menos trabalho para o DWM. No seu hardware o "
              "ganho de desempenho é pequeno — o principal é a sensação de rapidez.",
        efeito_colateral="Menu Iniciar, barra de tarefas e janelas ficam opacos e sem animação "
                         "de abrir/fechar. Não afeta jogos.",
        como_desfazer="Desligue o interruptor: volta exatamente como estava. Também dá para "
                      "mudar em Configurações > Acessibilidade > Efeitos visuais.",
        capturar_fn=_visual_capturar,
        esta_aplicado_fn=_visual_aplicado,
        aplicar_fn=_visual_aplicar,
        restaurar_fn=_visual_restaurar,
        padrao={"transparencia": {"existe": True, "tipo": DW, "valor": 1}, "animacoes": True},
        passos_aplicar=[f"Registro: HKCU\\{_PERSONALIZE}\\EnableTransparency = 0",
                        "SystemParametersInfo: animações de interface = desligadas"],
        passos_restaurar_fn=lambda s: [f"Voltar para: {_visual_descrever(s)}"],
        descrever_fn=_visual_descrever,
    )


# ===================================================== Mouse sem aceleração
SPI_GETMOUSE, SPI_SETMOUSE = 0x0003, 0x0004
_MOUSE_PADRAO = [6, 10, 1]          # limite 1, limite 2, aceleração (padrão do Windows)


def _mouse_ler() -> list[int]:
    v = (ctypes.c_int * 3)()
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_GETMOUSE, 0, v, 0):
        raise ctypes.WinError()
    return list(v)


def _mouse_definir(valores: list[int]):
    """Mesma chamada do Painel de Controle: vale na hora e fica gravada (HKCU\\Control Panel\\Mouse)."""
    v = (ctypes.c_int * 3)(*valores)
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_SETMOUSE, 0, v, SPIF_UPDATEINIFILE | SPIF_SENDCHANGE):
        raise ctypes.WinError()


def _mouse_descrever(s) -> str:
    return ("Aceleração do mouse (\"Aumentar precisão do ponteiro\") "
            + ("desligada" if s["valores"][2] == 0 else "ligada"))


def _mouse() -> CommandTweak:
    return CommandTweak(
        id="mouse_sem_aceleracao", nome="Mouse sem aceleração", aba=ABA_SEGURA,
        risco=RISCO_BAIXO, requer_reinicio=False,
        descricao="Desliga \"Aumentar precisão do ponteiro\": o ponteiro anda sempre a mesma distância "
                  "para o mesmo movimento da mão, não importa a velocidade.",
        ganho="Mira mais consistente nos jogos (memória muscular). Muitos jogos já ignoram a aceleração "
              "com entrada bruta (raw input), então o efeito aparece mais no Windows e em jogos sem ela. "
              "Não muda FPS.",
        efeito_colateral="Movimentos lentos ficam um pouco mais \"longos\" na área de trabalho; se achar o "
                         "ponteiro lento, ajuste a velocidade em Configurações > Bluetooth e dispositivos > Mouse.",
        como_desfazer="Desligue o interruptor: volta exatamente como estava. Também em Configurações > Mouse > "
                      "Configurações adicionais > Opções do ponteiro.",
        capturar_fn=lambda: {"valores": _mouse_ler()},
        esta_aplicado_fn=lambda s: s["valores"][2] == 0,
        aplicar_fn=lambda: _mouse_definir([0, 0, 0]),
        restaurar_fn=lambda s: _mouse_definir(list(s["valores"])),
        padrao={"valores": list(_MOUSE_PADRAO)},
        passos_aplicar=["SystemParametersInfo: aceleração do mouse = desligada (limites 0, 0, 0)"],
        passos_restaurar_fn=lambda s: [f"Voltar para: {_mouse_descrever(s)} (valores {s['valores']})"],
        descrever_fn=_mouse_descrever,
    )


# ===================================================== Teclas de Aderência (atalho Shift 5×)
SPI_GETSTICKYKEYS, SPI_SETSTICKYKEYS = 0x003A, 0x003B
SKF_HOTKEYACTIVE = 0x00000004
_ADERENCIA_PADRAO = 510             # flags padrão do Windows (atalho ligado)


class _STICKYKEYS(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwFlags", ctypes.c_uint)]


def _aderencia_ler() -> int:
    sk = _STICKYKEYS(ctypes.sizeof(_STICKYKEYS), 0)
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_GETSTICKYKEYS, sk.cbSize, ctypes.byref(sk), 0):
        raise ctypes.WinError()
    return int(sk.dwFlags)


def _aderencia_definir(flags: int):
    """Mesma chamada de Configurações > Acessibilidade: vale na hora e fica gravada."""
    sk = _STICKYKEYS(ctypes.sizeof(_STICKYKEYS), int(flags))
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_SETSTICKYKEYS, sk.cbSize, ctypes.byref(sk),
                                                      SPIF_UPDATEINIFILE | SPIF_SENDCHANGE):
        raise ctypes.WinError()


def _aderencia_descrever(s) -> str:
    return ("Atalho das Teclas de Aderência (Shift 5 vezes) "
            + ("ligado" if s["flags"] & SKF_HOTKEYACTIVE else "desligado"))


def _aderencia() -> CommandTweak:
    return CommandTweak(
        id="teclas_aderencia_off", nome="Atalho das Teclas de Aderência desligado", aba=ABA_SEGURA,
        risco=RISCO_BAIXO, requer_reinicio=False,
        descricao="Desliga o atalho que abre as Teclas de Aderência quando você aperta Shift 5 vezes.",
        ganho="Para de aparecer a janela das Teclas de Aderência no meio do jogo (e de minimizar o jogo) "
              "quando você aperta Shift várias vezes seguidas.",
        efeito_colateral="Nenhum. Se você usa as Teclas de Aderência, elas continuam disponíveis em "
                         "Configurações > Acessibilidade > Teclado; só o atalho some.",
        como_desfazer="Desligue o interruptor: volta exatamente como estava.",
        capturar_fn=lambda: {"flags": _aderencia_ler()},
        esta_aplicado_fn=lambda s: not (s["flags"] & SKF_HOTKEYACTIVE),
        aplicar_fn=lambda: _aderencia_definir(_aderencia_ler() & ~SKF_HOTKEYACTIVE),
        restaurar_fn=lambda s: _aderencia_definir(s["flags"]),
        padrao={"flags": _ADERENCIA_PADRAO},
        passos_aplicar=["SystemParametersInfo: atalho das Teclas de Aderência = desligado"],
        passos_restaurar_fn=lambda s: [f"Voltar para: {_aderencia_descrever(s)} (flags {s['flags']})"],
        descrever_fn=_aderencia_descrever,
    )


# ===================================================== Último acesso do NTFS
_FS = r"SYSTEM\CurrentControlSet\Control\FileSystem"
_ULTIMO_ACESSO = "NtfsDisableLastAccessUpdate"
_ULTIMO_ACESSO_PADRAO = 0x80000002   # "gerenciado pelo sistema" (padrão do Windows 11)


def _ultimo_acesso_aplicado(s) -> bool:
    # bit 0 ligado = atualização do último acesso DESLIGADA (1, 0x80000001 ou 0x80000003)
    return bool(s["existe"] and isinstance(s["valor"], int) and s["valor"] & 1)


def _ultimo_acesso_aplicar():
    s = executar(["fsutil", "behavior", "set", "disableLastAccess", "1"])
    if not s.ok:
        raise RuntimeError(f"fsutil falhou: {s.texto()}")


def _ultimo_acesso_restaurar(s):
    if s["existe"]:
        registro.escrever(HKLM, _FS, _ULTIMO_ACESSO, s["tipo"] or DW, s["valor"])
    else:
        registro.apagar_valor(HKLM, _FS, _ULTIMO_ACESSO)


def _ultimo_acesso_descrever(s) -> str:
    if not s["existe"]:
        return "Último acesso: padrão do Windows"
    return f"Último acesso {'não é gravado' if _ultimo_acesso_aplicado(s) else 'é gravado'} (valor {s['valor']:#x})"


def _ultimo_acesso() -> CommandTweak:
    return CommandTweak(
        id="ultimo_acesso_off", nome="NTFS sem gravar o \"último acesso\"", aba=ABA_SEGURA,
        risco=RISCO_BAIXO, requer_reinicio=True,
        descricao="fsutil behavior set disableLastAccess 1: o Windows deixa de gravar no disco a data "
                  "de último acesso toda vez que um arquivo ou pasta é lido.",
        ganho="Um pouco menos de escrita no disco ao abrir pastas e arquivos (pequeno em SSD/NVMe, "
              "mais perceptível em HD).",
        efeito_colateral="A coluna \"Data de acesso\" do Explorador para de mudar. Quase nenhum programa "
                         "doméstico usa isso (alguns backups antigos usam).",
        como_desfazer="Desligue o interruptor e reinicie: volta o valor que estava antes.",
        capturar_fn=lambda: registro.ler(HKLM, _FS, _ULTIMO_ACESSO),
        esta_aplicado_fn=_ultimo_acesso_aplicado,
        aplicar_fn=_ultimo_acesso_aplicar,
        restaurar_fn=_ultimo_acesso_restaurar,
        padrao={"existe": True, "tipo": DW, "valor": _ULTIMO_ACESSO_PADRAO},
        passos_aplicar=["fsutil behavior set disableLastAccess 1"],
        passos_restaurar_fn=lambda s: [f"Voltar para: {_ultimo_acesso_descrever(s)}"],
        descrever_fn=_ultimo_acesso_descrever,
    )


# ===================================================== Registro (simples)
_CDM = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
_CDM_VALORES = [
    "SilentInstalledAppsEnabled",          # apps instalados sem pedir
    "SystemPaneSuggestionsEnabled",        # sugestões no Iniciar
    "SoftLandingEnabled",                  # dicas e truques
    "PreInstalledAppsEnabled",
    "OemPreInstalledAppsEnabled",
    "SubscribedContent-338388Enabled",     # sugestões no Iniciar
    "SubscribedContent-338389Enabled",     # dicas ao usar o Windows
    "SubscribedContent-310093Enabled",     # "boas-vindas" após atualizações
    "SubscribedContent-338393Enabled",     # conteúdo sugerido em Configurações
    "SubscribedContent-353694Enabled",
    "SubscribedContent-353696Enabled",
]


def _registro_simples() -> list[tuple[str, RegistryTweak]]:
    return [
        ("Energia e desempenho", RegistryTweak(
            id="fast_startup_off", nome="Inicialização Rápida desligada", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Faz o 'Desligar' ser um desligamento completo (HiberbootEnabled = 0).",
            ganho="Cada ligada começa do zero: drivers e serviços são recarregados, o contador de "
                  "tempo ligado zera e problemas acumulados somem. Com NVMe o boot continua rápido.",
            efeito_colateral="O boot a partir do PC desligado pode levar alguns segundos a mais.",
            como_desfazer="Desligue o interruptor: volta o valor anterior (ou 1, o padrão).",
            valores=[RegValor(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager\Power",
                              "HiberbootEnabled", otimizado=0, padrao=1, ausente_equivale=1)])),

        ("Energia e desempenho", RegistryTweak(
            id="modo_jogo", nome="Modo de Jogo ligado", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Garante que o Modo de Jogo do Windows esteja ativo.",
            ganho="Durante o jogo o Windows dá prioridade ao processo do jogo e segura o Windows "
                  "Update de instalar drivers e reiniciar. Ajuda a evitar travadinhas.",
            efeito_colateral="Praticamente nenhum. Em casos raros, programas em segundo plano "
                             "(como OBS gravando) recebem um pouco menos de prioridade.",
            como_desfazer="Desligue o interruptor: volta ao valor anterior.",
            valores=[RegValor(HKCU, r"Software\Microsoft\GameBar", "AutoGameModeEnabled",
                              otimizado=1, padrao=None, ausente_equivale=1)])),

        ("Energia e desempenho", RegistryTweak(
            id="hags_on", nome="Agendamento de GPU acelerado por hardware", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=True,
            descricao="Liga o HAGS (HwSchMode = 2): a placa de vídeo gerencia a própria fila de trabalho. "
                      "Se o valor não existe, o Windows usa o padrão do driver (que já pode ser ligado); "
                      "confira em Configurações > Sistema > Tela > Elementos gráficos.",
            ganho="Reduz um pouco a latência e o uso de CPU em jogos; é exigido pelo DLSS Frame "
                  "Generation das RTX 40/50.",
            efeito_colateral="Em alguns jogos/drivers antigos pode causar travadas; se notar isso, "
                             "desfaça. Só funciona se a GPU e o driver suportarem.",
            como_desfazer="Desligue o interruptor e reinicie: volta ao valor anterior.",
            valores=[RegValor(HKLM, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                              "HwSchMode", otimizado=2, padrao=None)])),

        ("Energia e desempenho", RegistryTweak(
            id="atraso_inicializacao_off", nome="Programas de inicialização sem atraso", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=True,
            descricao="StartupDelayInMSec = 0: o Windows deixa de esperar cerca de 10 segundos depois do "
                      "login antes de abrir os programas de inicialização.",
            ganho="O PC fica pronto para usar mais cedo depois de ligar (Discord, Steam etc. abrem junto).",
            efeito_colateral="Logo após o login o disco e a CPU trabalham mais de uma vez só. Em HD lento "
                             "a área de trabalho pode demorar um pouco mais para responder.",
            como_desfazer="Desligue o interruptor: o valor é removido e o atraso volta no próximo login.",
            valores=[RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize",
                              "StartupDelayInMSec", otimizado=0, padrao=None)])),

        ("Energia e desempenho", RegistryTweak(
            id="edge_segundo_plano_off", nome="Edge sem rodar em segundo plano", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Políticas recomendadas do Edge StartupBoostEnabled = 0 e BackgroundModeEnabled = 0: "
                      "o Edge para de abrir escondido no login e de continuar rodando depois de fechado.",
            ganho="Libera a RAM e a CPU que o Edge usa em segundo plano quando você não está com ele aberto.",
            efeito_colateral="O Edge pode levar 1 ou 2 segundos a mais para abrir. Extensões e apps do Edge "
                             "não rodam com ele fechado. Se você já tinha mudado essas opções no Edge, "
                             "a sua escolha continua valendo.",
            como_desfazer="Desligue o interruptor: as políticas são removidas (vale ao reabrir o Edge).",
            valores=[RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Edge\Recommended", n,
                              otimizado=0, padrao=None)
                     for n in ("StartupBoostEnabled", "BackgroundModeEnabled")])),

        ("Privacidade e anúncios", RegistryTweak(
            id="widgets_off", nome="Widgets desligados", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=True,
            descricao="Política AllowNewsAndInterests = 0: remove o painel de Widgets (notícias, clima).",
            ganho="Menos processos do WebView rodando em segundo plano e nada de notícias na "
                  "barra de tarefas.",
            efeito_colateral="O botão e o painel de Widgets somem (Win+W para de funcionar).",
            como_desfazer="Desligue o interruptor e reinicie: a política é removida.",
            valores=[RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Dsh",
                              "AllowNewsAndInterests", otimizado=0, padrao=None)])),

        ("Privacidade e anúncios", RegistryTweak(
            id="sugestoes_off", nome="Anúncios, sugestões e apps silenciosos desligados",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Desliga o ContentDeliveryManager: sugestões no Iniciar, dicas, telas de "
                      "'boas-vindas' e instalação automática de apps patrocinados.",
            ganho="Para de instalar apps (Candy Crush, TikTok etc.) sozinho e de mostrar "
                  "propaganda no Iniciar e em Configurações.",
            efeito_colateral="Nenhum. Apps patrocinados JÁ instalados continuam lá (remova pela "
                             "aba Agressiva ou manualmente).",
            como_desfazer="Desligue o interruptor: cada valor volta ao que era.",
            valores=[RegValor(HKCU, _CDM, n, otimizado=0, padrao=None, ausente_equivale=1)
                     for n in _CDM_VALORES])),

        ("Privacidade e anúncios", RegistryTweak(
            id="terminar_configurar_off", nome="Sem a tela \"Vamos terminar de configurar\"",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="ScoobeSystemSettingEnabled = 0: o Windows para de mostrar, depois de atualizações, "
                      "a tela cheia que oferece conta Microsoft, OneDrive, Microsoft 365 e Game Pass.",
            ganho="Nada de tela de propaganda no meio do login depois de uma atualização.",
            efeito_colateral="Nenhum.",
            como_desfazer="Desligue o interruptor (ou Configurações > Sistema > Notificações > "
                          "Configurações adicionais).",
            valores=[RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\UserProfileEngagement",
                              "ScoobeSystemSettingEnabled", otimizado=0, padrao=None, ausente_equivale=1)])),

        ("Privacidade e anúncios", RegistryTweak(
            id="iniciar_recomendacoes_off", nome="Menu Iniciar sem \"Recomendado\" e avisos de conta",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Desliga no Iniciar os arquivos recentes, os apps mais usados, as recomendações "
                      "(dicas e apps sugeridos) e os avisos da conta Microsoft.",
            ganho="Menu Iniciar mais limpo, sem propaganda, e o Windows deixa de registrar quais "
                  "arquivos e apps você abre para mostrar ali.",
            efeito_colateral="Também some a lista de arquivos recentes do Explorador (Acesso rápido) e "
                             "das listas de atalhos (clique direito nos ícones da barra). É a mesma opção "
                             "de Configurações > Personalização > Iniciar.",
            como_desfazer="Desligue o interruptor: cada valor volta ao que era.",
            valores=[RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", n,
                              otimizado=0, padrao=None, ausente_equivale=1)
                     for n in ("Start_TrackDocs", "Start_TrackProgs", "Start_IrisRecommendations",
                               "Start_AccountNotifications")])),

        ("Privacidade e anúncios", RegistryTweak(
            id="entrega_p2p_off", nome="Atualizações sem enviar para outros PCs (P2P)",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Política DODownloadMode = 0: a Otimização de Entrega baixa as atualizações só da "
                      "Microsoft e não usa a sua internet para enviá-las a outros computadores.",
            ganho="O upload da sua internet não é usado pelo Windows Update em segundo plano (menos "
                  "risco de ping alto em jogo online).",
            efeito_colateral="Em casa com vários PCs, cada um baixa as atualizações sozinho em vez de "
                             "compartilhar pela rede local. A tela da Otimização de Entrega mostra "
                             "\"gerenciado pela organização\".",
            como_desfazer="Desligue o interruptor: a política é removida.",
            valores=[RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization",
                              "DODownloadMode", otimizado=0, padrao=None)])),

        ("Privacidade e anúncios", RegistryTweak(
            id="adid_off", nome="ID de publicidade desligado", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Desliga o identificador usado por apps para propaganda personalizada.",
            ganho="Apps deixam de cruzar seu uso para anúncios direcionados.",
            efeito_colateral="Nenhum: os anúncios continuam existindo, só não são personalizados.",
            como_desfazer="Desligue o interruptor (ou Configurações > Privacidade > Geral).",
            valores=[RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo",
                              "Enabled", otimizado=0, padrao=None, ausente_equivale=1)])),

        ("Privacidade e anúncios", RegistryTweak(
            id="bing_busca_off", nome="Sugestões do Bing na busca do Iniciar desligadas",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=True,
            descricao="Política DisableSearchBoxSuggestions: a busca do Iniciar procura só no PC.",
            ganho="Busca mais rápida e sem resultados da web misturados; nada do que você digita "
                  "vai para o Bing.",
            efeito_colateral="Sem resultados da web no Iniciar. A caixa de busca do Explorador "
                             "também deixa de mostrar as pesquisas recentes.",
            como_desfazer="Desligue o interruptor e reinicie (ou saia e entre na conta).",
            valores=[RegValor(HKCU, r"Software\Policies\Microsoft\Windows\Explorer",
                              "DisableSearchBoxSuggestions", otimizado=1, padrao=None)])),

        ("Privacidade e anúncios", RegistryTweak(
            id="pesquisa_nuvem_off", nome="Pesquisa na nuvem desligada",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=True,
            descricao="Política AllowCloudSearch = 0: a busca do Iniciar deixa de consultar a sua "
                      "conta Microsoft, OneDrive e Outlook na nuvem.",
            ganho="Busca do Iniciar só no PC (complementa o item do Bing): mais privacidade e "
                  "resultados sem atraso de rede.",
            efeito_colateral="Arquivos que estão só no OneDrive (não baixados) e e-mails deixam de "
                             "aparecer na busca do Iniciar. A busca de arquivos do PC continua igual.",
            como_desfazer="Desligue o interruptor e reinicie: a política é removida.",
            valores=[RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
                              "AllowCloudSearch", otimizado=0, padrao=None)])),

        ("Privacidade e anúncios", RegistryTweak(
            id="historico_atividades_off", nome="Histórico de atividades desligado",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=True,
            descricao="Políticas EnableActivityFeed, PublishUserActivities e UploadUserActivities = 0: "
                      "o Windows para de registrar e enviar à Microsoft os apps e arquivos que você abre.",
            ganho="Mais privacidade e um pouco menos de trabalho em segundo plano registrando atividades.",
            efeito_colateral="Some o histórico de atividades (\"continuar de onde parou\" entre "
                             "dispositivos). A lista de arquivos recentes do Explorador NÃO é afetada.",
            como_desfazer="Desligue o interruptor e reinicie: as políticas são removidas.",
            valores=[RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\System", n,
                              otimizado=0, padrao=None)
                     for n in ("EnableActivityFeed", "PublishUserActivities", "UploadUserActivities")])),

        ("Privacidade e anúncios", RegistryTweak(
            id="copilot_off", nome="Copilot desligado (política)", aba=ABA_SEGURA,
            risco=RISCO_BAIXO, requer_reinicio=True,
            descricao="Política TurnOffWindowsCopilot = 1 (usuário e máquina).",
            ganho="Remove o Copilot integrado onde a política ainda é respeitada.",
            efeito_colateral="AVISO: em builds novas (Windows 11 recentes) o Copilot virou um app "
                             "comum da Store e esta política pode não ter efeito. Nesse caso, "
                             "desinstale o app Copilot pela aba Agressiva ou por Configurações.",
            como_desfazer="Desligue o interruptor e reinicie: as políticas são removidas.",
            valores=[RegValor(HKCU, r"Software\Policies\Microsoft\Windows\WindowsCopilot",
                              "TurnOffWindowsCopilot", otimizado=1, padrao=None),
                     RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot",
                              "TurnOffWindowsCopilot", otimizado=1, padrao=None)])),

        ("Conforto", RegistryTweak(
            id="finalizar_tarefa_barra", nome="\"Finalizar tarefa\" na barra de tarefas",
            aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=False,
            descricao="Liga a opção do Windows 11 que põe \"Finalizar tarefa\" no clique direito dos "
                      "ícones da barra de tarefas.",
            ganho="Fecha na hora um programa ou jogo travado, sem abrir o Gerenciador de Tarefas.",
            efeito_colateral="Nenhum. Finalizar a tarefa fecha sem salvar, como no Gerenciador.",
            como_desfazer="Desligue o interruptor (ou Configurações > Sistema > Para desenvolvedores).",
            valores=[RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
                                    r"\TaskbarDeveloperSettings",
                              "TaskbarEndTask", otimizado=1, padrao=None)])),
    ]


# ===================================================== Serviços
def _servicos() -> list[ServiceTweak]:
    comum = dict(aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=False)
    return [
        ServiceTweak(
            "Fax", "disabled", "demand", id="svc_fax", nome="Serviço Fax desativado",
            descricao="Serviço de envio e recebimento de fax.",
            ganho="Um serviço a menos que pode ser iniciado à toa.",
            efeito_colateral="Não será possível enviar/receber fax pelo Windows.",
            como_desfazer="Desligue o interruptor: volta ao tipo de inicialização anterior.", **comum),
        ServiceTweak(
            "MapsBroker", "demand", "delayed-auto", id="svc_maps",
            nome="Gerenciador de Mapas Baixados em Manual",
            descricao="Serviço que atualiza mapas offline (MapsBroker). Passa de Automático para Manual.",
            ganho="Deixa de iniciar a cada boot; só roda se algum app de mapas precisar.",
            efeito_colateral="Mapas offline não se atualizam sozinhos em segundo plano.",
            como_desfazer="Desligue o interruptor: volta para Automático (atraso).", **comum),
        ServiceTweak(
            "RetailDemo", "disabled", "demand", id="svc_retaildemo",
            nome="Serviço de Demonstração de Loja desativado",
            descricao="Modo de demonstração usado em PCs de vitrine.",
            ganho="Garante que esse serviço nunca seja iniciado.",
            efeito_colateral="Nenhum para uso doméstico.",
            como_desfazer="Desligue o interruptor: volta para Manual.", **comum),
    ]


# ===================================================== Máquina de trabalho (caixa / PDV)
# Configurações do plano de energia ATIVO, só na tomada (CA). A bateria (CC) nunca é tocada.
# Entram nos botões automáticos apenas quando o Hardware Analyzer os recomenda (so_com_analisador).
_SUB_USB, _USB_SUSP = "2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226"
_SUB_SONO, _SONO_APOS = "238c9fa8-0aad-41ed-83f4-97be242c8f20", "29f6c1db-86da-48c5-9fdb-f2b67b1f44da"
_SUB_DISCO, _DISCO_APOS = "0012ee47-9041-4b5d-9b77-535fba8b1442", "6738e2c4-e8a5-4a42-b16a-e040e769756e"


def _ca_capturar(sub: str, conf: str) -> dict:
    plano = _plano_capturar()
    s = executar(["powercfg", "/query", plano["guid"], sub, conf])
    hexes = re.findall(r":\s*0x([0-9a-fA-F]+)\s*$", s.out, re.M)
    if not s.ok or len(hexes) < 2:
        return {"guid": plano["guid"], "plano": plano["nome"], "ca": None}
    return {"guid": plano["guid"], "plano": plano["nome"], "ca": int(hexes[-2], 16)}


def _ca_definir(guid: str, sub: str, conf: str, valor: int) -> None:
    s = executar(["powercfg", "/setacvalueindex", guid, sub, conf, str(int(valor))])
    if not s.ok:
        raise RuntimeError(f"powercfg /setacvalueindex falhou: {s.texto()}")
    ativo = _plano_capturar()["guid"]
    if ativo == guid:      # reaplica o plano ativo para a mudança valer na hora
        s = executar(["powercfg", "/setactive", guid])
        if not s.ok:
            raise RuntimeError(f"powercfg /setactive falhou: {s.texto()}")


def _ajuste_ca(id: str, nome: str, sub: str, conf: str, otimizado: int, padrao: int, fmt, **textos) -> CommandTweak:
    t = CommandTweak(
        id=id, nome=nome, aba=ABA_SEGURA, risco=RISCO_BAIXO, requer_reinicio=False,
        capturar_fn=lambda: _ca_capturar(sub, conf),
        esta_aplicado_fn=lambda s: None if s["ca"] is None else s["ca"] == otimizado,
        disponivel_fn=lambda s: (True, "") if s["ca"] is not None else
        (False, "esta configuração não existe (ou está oculta) no plano de energia ativo"),
        aplicar_fn=lambda: _ca_definir(_plano_capturar()["guid"], sub, conf, otimizado),
        restaurar_fn=lambda s: _ca_definir(s["guid"], sub, conf, s["ca"] if s.get("ca") is not None else padrao),
        padrao={"guid": "SCHEME_CURRENT", "plano": "plano ativo", "ca": padrao},
        passos_aplicar=[f"powercfg /setacvalueindex <plano ativo> {sub} {conf} {otimizado} (só na tomada)",
                        "powercfg /setactive <plano ativo> (para valer na hora)"],
        passos_restaurar_fn=lambda s: [f"powercfg /setacvalueindex {s['guid']} {sub} {conf} {s.get('ca')}"],
        descrever_fn=lambda s: f"Na tomada: {fmt(s['ca'])} (plano {s.get('plano')})",
        **textos)
    t.so_com_analisador = True
    return t


def _tempo(seg) -> str:
    if seg is None:
        return "não lido"
    return "nunca" if seg == 0 else f"após {seg // 60} min" if seg >= 60 else f"após {seg} s"


def _trabalho() -> list[CommandTweak]:
    return [
        _ajuste_ca(
            "usb_suspensao_seletiva_off", "Suspensão seletiva USB desligada (na tomada)", _SUB_USB, _USB_SUSP, 0, 1,
            lambda v: "não lido" if v is None else ("ligada" if v == 1 else "desligada"),
            descricao="Impede o Windows de 'adormecer' portas USB paradas para economizar energia. Só na tomada.",
            ganho="Leitor de código de barras, impressora de cupom, pinpad e SAT por USB deixam de 'sumir' depois de "
                  "um tempo parados.",
            efeito_colateral="Consumo um pouco maior na tomada (desprezível em desktop). A bateria não é afetada.",
            como_desfazer="Desligue o interruptor: volta ao valor anterior do plano de energia."),
        _ajuste_ca(
            "suspensao_automatica_off_tomada", "Nunca suspender automaticamente (na tomada)", _SUB_SONO, _SONO_APOS,
            0, 1800, _tempo,
            descricao="O PC não entra em suspensão sozinho quando está na tomada. Desligar a tela continua normal.",
            ganho="O caixa responde na hora depois de uma pausa; leitor, SAT, TEF e banco de dados não perdem a "
                  "conexão ao 'acordar'.",
            efeito_colateral="O PC fica ligado até alguém desligar. Na bateria nada muda.",
            como_desfazer="Desligue o interruptor: volta ao tempo anterior."),
        _ajuste_ca(
            "desligar_disco_off_tomada", "Não desligar o disco por inatividade (na tomada)", _SUB_DISCO, _DISCO_APOS,
            0, 1200, _tempo,
            descricao="O HD não para de girar depois de um tempo sem uso (na tomada).",
            ganho="Sem a travada de alguns segundos na primeira venda depois de uma pausa (HD voltando a girar).",
            efeito_colateral="Consumo um pouco maior com o PC parado.",
            como_desfazer="Desligue o interruptor: volta ao tempo anterior."),
    ]


# ===================================================== Montagem
_cache: dict[str, list] = {}


def tweaks_seguros() -> list[tuple[str, object]]:
    """[(nome do grupo, tweak)] na ordem de exibição."""
    if "segura" not in _cache:
        reg = _registro_simples()
        energia = [t for g, t in reg if g == "Energia e desempenho"]
        privac = [t for g, t in reg if g == "Privacidade e anúncios"]
        lista = [("Energia e desempenho", _plano())]
        lista += [("Energia e desempenho", energia[0]), ("Energia e desempenho", _hibernacao())]
        lista += [("Energia e desempenho", t) for t in energia[1:]]
        lista += [("Energia e desempenho", _ultimo_acesso())]
        lista += [("Privacidade e anúncios", t) for t in privac]
        lista += [("Visual", _visual())]
        lista += [("Mouse", _mouse())]
        lista += [("Conforto", _aderencia())]
        lista += [("Conforto", t) for g, t in reg if g == "Conforto"]
        lista += [("Serviços sem uso", t) for t in _servicos()]
        lista += [("Máquina de trabalho (caixa)", t) for t in _trabalho()]
        _cache["segura"] = lista
    return _cache["segura"]


def todos() -> dict[str, object]:
    """{id: tweak} das funções fixas das abas Segura e Agressiva (usado pelo Histórico)."""
    from core.catalogo_agressivo import tweaks_agressivos
    return {t.id: t for _g, t in tweaks_seguros() + tweaks_agressivos()}
