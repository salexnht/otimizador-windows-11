"""Funções da aba Otimização Agressiva (exceto remoção de apps → core/apps.py).

Instâncias criadas uma vez (cache), como em catalogo.py.
"""

import json
import time
import winreg

from core import registro
from core.sistema import powershell
from core.tweaks import (ABA_AGRESSIVA, RISCO_ALTO, RISCO_MEDIO, ComboTweak,
                         RegistryTweak, RegValor, ServiceTweak)

HKCU, HKLM = "HKCU", "HKLM"
DW = winreg.REG_DWORD


def _parte_servico(servico, otimizado, padrao):
    return ServiceTweak(servico, otimizado, padrao, id=f"_parte_{servico}", nome=servico,
                        aba=ABA_AGRESSIVA)


def _parte_registro(valores):
    return RegistryTweak(valores, id="_parte_reg", nome="registro", aba=ABA_AGRESSIVA)


# ===================================================== Serviços pesados
def _sysmain() -> ServiceTweak:
    return ServiceTweak(
        "SysMain", "disabled", "auto", id="svc_sysmain", nome="SysMain (Superfetch) desativado",
        aba=ABA_AGRESSIVA, risco=RISCO_MEDIO, requer_reinicio=False,
        descricao="Serviço que pré-carrega na RAM os programas que você mais usa.",
        ganho="Menos leitura de disco e uso de CPU em segundo plano logo após ligar o PC. "
              "Em PCs com SSD e bastante RAM o pré-carregamento faz pouca diferença.",
        efeito_colateral="Programas abertos pela primeira vez após ligar podem demorar uma "
                         "fração de segundo a mais. Jogos não são afetados.",
        como_desfazer="Desligue o interruptor: volta ao tipo anterior e o serviço é iniciado.")


def _wsearch() -> ServiceTweak:
    return ServiceTweak(
        "WSearch", "disabled", "delayed-auto", id="svc_wsearch",
        nome="Windows Search (indexação) desativado",
        aba=ABA_AGRESSIVA, risco=RISCO_MEDIO, requer_reinicio=False,
        descricao="Serviço que indexa arquivos, e-mails e configurações para a busca.",
        ganho="Acaba com a indexação em segundo plano (disco e CPU), principalmente depois de "
              "copiar muitos arquivos ou instalar jogos grandes.",
        efeito_colateral="A busca do menu Iniciar e do Explorador fica BEM mais lenta e pode não "
                         "achar o conteúdo dentro de arquivos. Abrir apps pelo nome no Iniciar "
                         "continua funcionando, só demora um pouco mais.",
        como_desfazer="Desligue o interruptor: o serviço volta e reconstrói o índice sozinho "
                      "(pode levar alguns minutos).")


# ===================================================== Telemetria
def _aviso_insider_telemetria() -> str:
    """O aviso do Insider só aparece com força para quem está no programa Insider."""
    from core.diagnostico import info_insider
    try:
        insider, _canal = info_insider()
    except Exception:
        insider = False
    base = ("O Programa Windows Insider EXIGE os dados de diagnóstico opcionais: com isto aplicado, o "
            "Windows Update provavelmente PARA de oferecer novas builds Insider e o Configurações mostra "
            "um aviso. O Hub de Comentários também perde parte dos diagnósticos anexados.")
    if insider:
        return "ATENÇÃO — ESTE PC ESTÁ NO WINDOWS INSIDER. " + base
    return ("Este PC não está no Insider, então o efeito prático é pequeno. Se um dia entrar no "
            "programa: " + base[0].lower() + base[1:])


def _telemetria() -> ComboTweak:
    return ComboTweak(
        [_parte_servico("DiagTrack", "disabled", "auto"),
         _parte_registro([RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                                   "AllowTelemetry", otimizado=1, padrao=None)])],
        id="telemetria_min", nome="Telemetria no mínimo (DiagTrack desativado)",
        aba=ABA_AGRESSIVA, risco=RISCO_ALTO, requer_reinicio=True,
        descricao="Desativa o serviço 'Experiências do Usuário Conectado e Telemetria' (DiagTrack) "
                  "e define a política de dados de diagnóstico como 'Obrigatórios' (AllowTelemetry = 1).",
        ganho="Menos envio de dados de uso à Microsoft e um serviço a menos rodando o tempo todo.",
        efeito_colateral=_aviso_insider_telemetria(),
        como_desfazer="Desligue o interruptor e reinicie: o serviço volta e a política é removida. "
                      "Depois confira em Configurações > Privacidade > Diagnóstico se 'Enviar dados "
                      "opcionais' está ligado (o Insider precisa disso).")


# ===================================================== Apps em segundo plano
def _segundo_plano() -> RegistryTweak:
    return RegistryTweak(
        id="apps_segundo_plano_off", nome="Apps da Store em segundo plano desligados",
        aba=ABA_AGRESSIVA, risco=RISCO_MEDIO, requer_reinicio=True,
        descricao="Impede que apps da Microsoft Store (UWP) rodem em segundo plano para o seu "
                  "usuário. Programas normais (Steam, Discord, OBS, G HUB...) não são afetados.",
        ganho="Menos processos de apps da Store acordando sozinhos para sincronizar e notificar.",
        efeito_colateral="Apps da Store, INCLUSIVE o app Xbox, deixam de mandar notificações "
                         "(convites, conquistas, downloads concluídos) enquanto estão fechados. "
                         "O Game Pass, os downloads e o Gaming Services continuam funcionando.",
        como_desfazer="Desligue o interruptor e reinicie (ou saia e entre na conta).",
        valores=[
            RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications",
                     "GlobalUserDisabled", otimizado=1, padrao=None, ausente_equivale=0),
            RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Search",
                     "BackgroundAppGlobalToggle", otimizado=0, padrao=None, ausente_equivale=1),
        ])


# ===================================================== Game Bar / DVR
def _game_dvr() -> RegistryTweak:
    return RegistryTweak(
        id="gamedvr_off", nome="Xbox Game Bar e gravação (Game DVR) desligados",
        aba=ABA_AGRESSIVA, risco=RISCO_MEDIO, requer_reinicio=True,
        descricao="Desliga a captura em segundo plano do Game DVR e a abertura da Game Bar pelo "
                  "botão Xbox do controle. O app Game Bar NÃO é desinstalado e o Modo de Jogo "
                  "continua ligado.",
        ganho="Remove a gravação em segundo plano, que pode custar alguns FPS e causar "
              "travadinhas em alguns jogos.",
        efeito_colateral="Win+Alt+R (gravar) e Win+Alt+PrtScn (print de jogo) deixam de funcionar; "
                         "o botão Xbox do controle não abre mais a Game Bar. Nas builds novas o "
                         "Win+G AINDA abre o painel (só que sem gravação). OBS Studio, NVIDIA App "
                         "(ShadowPlay) e o Game Pass NÃO são afetados.",
        como_desfazer="Desligue o interruptor e reinicie: cada valor volta ao que era.",
        valores=[
            RegValor(HKCU, r"System\GameConfigStore", "GameDVR_Enabled",
                     otimizado=0, padrao=1, ausente_equivale=1),
            RegValor(HKCU, r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled",
                     otimizado=0, padrao=None, ausente_equivale=1),
            RegValor(HKCU, r"Software\Microsoft\GameBar", "UseNexusForGameBarEnabled",
                     otimizado=0, padrao=None, ausente_equivale=1),
            RegValor(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR",
                     otimizado=0, padrao=None),
        ])


# ===================================================== Atalho Win+G
_ADVANCED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"


class AtalhoWinGTweak(RegistryTweak):
    """DisabledHotkeys é uma lista de letras (Win+letra desativados). Acrescenta 'G'
    preservando as letras que já existirem; desfazer volta o valor original inteiro."""

    def esta_aplicado(self, snapshot) -> bool:
        s = snapshot[0]
        return bool(s["existe"] and isinstance(s["valor"], str) and "G" in s["valor"].upper())

    def _aplicar_real(self) -> None:
        atual = registro.ler(HKCU, _ADVANCED, "DisabledHotkeys")
        letras = atual["valor"] if atual["existe"] and isinstance(atual["valor"], str) else ""
        if "G" not in letras.upper():
            letras += "G"
        registro.escrever(HKCU, _ADVANCED, "DisabledHotkeys", winreg.REG_SZ, letras)


def _atalho_wing() -> AtalhoWinGTweak:
    return AtalhoWinGTweak(
        id="atalho_wing_off", nome="Atalho Win+G desativado",
        aba=ABA_AGRESSIVA, risco=RISCO_MEDIO, requer_reinicio=True,
        descricao="Faz o Windows ignorar a tecla Win+G (valor DisabledHotkeys do Explorador), "
                  "para a Game Bar não abrir sem querer. Só tira o atalho: a Game Bar continua "
                  "instalada e nada do Xbox é alterado.",
        ganho="Conforto: a Game Bar deixa de pular na tela ao apertar Win+G no meio do jogo. "
              "Não muda desempenho (com a gravação desligada ela já não pesa).",
        efeito_colateral="Win+G não abre mais a Game Bar; ela ainda abre pelo menu Iniciar. "
                         "Em algumas builds Insider o Windows pode ignorar essa configuração.",
        como_desfazer="Desligue o interruptor e reinicie: o valor volta ao que era.",
        valores=[RegValor(HKCU, _ADVANCED, "DisabledHotkeys", otimizado="G", padrao=None,
                          tipo=winreg.REG_SZ)])


# ===================================================== Integridade de memória
_HVCI = r"SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity"
_cache_execucao = {"t": 0.0, "v": None}


def hvci_em_execucao() -> bool | None:
    """True/False se a Integridade de memória está ATIVA agora (Win32_DeviceGuard)."""
    if time.time() - _cache_execucao["t"] < 30:
        return _cache_execucao["v"]
    s = powershell("(Get-CimInstance -Namespace root\\Microsoft\\Windows\\DeviceGuard "
                   "-ClassName Win32_DeviceGuard).SecurityServicesRunning | ConvertTo-Json -Compress",
                   timeout=30)
    v = None
    if s.ok and s.out.strip():
        try:
            d = json.loads(s.out.strip())
            v = 2 in (d if isinstance(d, list) else [d])
        except ValueError:
            pass
    _cache_execucao.update(t=time.time(), v=v)
    return v


class HVCITweak(RegistryTweak):
    def disponivel(self, snapshot):
        travado = registro.ler(HKLM, _HVCI, "Locked")
        if travado["existe"] and travado["valor"] == 1:
            return False, ("A Integridade de memória está TRAVADA pelo firmware (UEFI lock). "
                           "Só dá para desligar pela Central de Segurança do Windows/BIOS.")
        return True, ""

    def descrever(self, snapshot) -> str:
        base = super().descrever(snapshot)
        rodando = hvci_em_execucao()
        if rodando is None:
            return base
        configurado_off = self.esta_aplicado(snapshot)
        txt = f"{base} — em execução agora: {'SIM' if rodando else 'não'}"
        if configurado_off and rodando:
            txt += " (reinicie para valer)"
        elif not configurado_off and not rodando:
            txt += " (reinicie para valer)"
        return txt


def _hvci() -> HVCITweak:
    return HVCITweak(
        id="hvci_off", nome="Integridade de memória (HVCI) desligada",
        aba=ABA_AGRESSIVA, risco=RISCO_ALTO, requer_reinicio=True,
        descricao="Desliga a 'Integridade de memória' do Isolamento de Núcleo (Segurança do Windows "
                  "> Segurança do dispositivo). Valor: HypervisorEnforcedCodeIntegrity\\Enabled = 0.",
        ganho="Remove uma camada de virtualização que verifica cada driver: em alguns jogos isso "
              "dá alguns % de FPS e menos travadinhas. Também libera o driver de kernel do "
              "Cheat Engine (DBK), que a Integridade de memória bloqueia.",
        efeito_colateral="REDUZ A SEGURANÇA: drivers maliciosos ou vulneráveis passam a conseguir "
                         "rodar no kernel. A Segurança do Windows vai mostrar um aviso amarelo. "
                         "Alguns anti-cheats (ex.: FACEIT, Vanguard/Valorant) podem EXIGIR que "
                         "ela esteja ligada. O Defender continua funcionando normalmente.",
        como_desfazer="Desligue o interruptor e reinicie (ou ligue de novo em Segurança do Windows "
                      "> Segurança do dispositivo > Detalhes do isolamento de núcleo).",
        valores=[RegValor(HKLM, _HVCI, "Enabled", otimizado=0, padrao=1, ausente_equivale=0)])


# ===================================================== Montagem
_cache: list | None = None


def tweaks_agressivos() -> list[tuple[str, object]]:
    global _cache
    if _cache is None:
        _cache = [
            ("Serviços pesados", _sysmain()),
            ("Serviços pesados", _wsearch()),
            ("Privacidade", _telemetria()),
            ("Segundo plano e jogos", _segundo_plano()),
            ("Segundo plano e jogos", _game_dvr()),
            ("Segundo plano e jogos", _atalho_wing()),
            ("Segurança", _hvci()),
        ]
    return _cache
