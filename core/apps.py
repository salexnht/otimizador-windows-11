"""Remoção de apps pré-instalados (só para o usuário atual).

- Só aparecem os candidatos que estão INSTALADOS ou que o app removeu (há backup).
- Nada que bata em protecao.app_protegido() pode ser removido (checado 2 vezes:
  ao montar a lista e imediatamente antes do Remove-AppxPackage).
- Desfazer NÃO é automático: abre a Microsoft Store na busca do app para você
  reinstalar com um clique.
"""

import json
import os
import threading
import time
from urllib.parse import quote

from core import backup, contexto, historico, logger
from core.protecao import app_protegido
from core.sistema import aspas_ps, powershell
from core.tweaks import ABA_AGRESSIVA, RISCO_BAIXO, RISCO_MEDIO, Resultado, Tweak

# (nome do pacote, nome amigável, busca na Store, observação)
CANDIDATOS = [
    ("Microsoft.BingNews", "Notícias (Microsoft Start)", "Microsoft Notícias", ""),
    ("Microsoft.BingWeather", "Clima", "Microsoft Clima", ""),
    ("Microsoft.BingSearch", "Bing Search", "Bing Search", ""),
    ("Clipchamp.Clipchamp", "Clipchamp (editor de vídeo)", "Clipchamp", ""),
    ("Microsoft.MicrosoftSolitaireCollection", "Microsoft Solitaire Collection",
     "Microsoft Solitaire Collection", ""),
    ("Microsoft.Getstarted", "Dicas", "Dicas Microsoft", ""),
    ("Microsoft.Todos", "Microsoft To Do", "Microsoft To Do", ""),
    ("Microsoft.PowerAutomateDesktop", "Power Automate", "Power Automate", ""),
    ("Microsoft.Copilot", "Copilot (app)", "Microsoft Copilot", ""),
    ("Microsoft.WindowsMaps", "Mapas", "Mapas do Windows", ""),
    ("Microsoft.MicrosoftOfficeHub", "Microsoft 365 (Office Hub)", "Microsoft 365", ""),
    ("Microsoft.GetHelp", "Obter Ajuda", "Obter Ajuda", ""),
    ("Microsoft.549981C3F5F10", "Cortana", "Cortana", ""),
    ("Microsoft.People", "Pessoas", "Microsoft Pessoas", ""),
    ("Microsoft.WindowsAlarms", "Alarmes e Relógio", "Relógio do Windows",
     "Remove também os alarmes, timers e o relógio mundial."),
    ("Microsoft.Windows.DevHome", "Dev Home", "Dev Home",
     "Descontinuado pela Microsoft; não é usado pelo sistema."),
]

# Exceções explícitas ao prefixo protegido 'microsoft.windows.' (componentes do shell).
_EXCECOES_PROTECAO = {"microsoft.windows.devhome"}

_lock = threading.Lock()
_instalados: dict[str, dict] = {}
_lido_em = 0.0


def _protegido(nome: str) -> bool:
    return nome.lower() not in _EXCECOES_PROTECAO and app_protegido(nome)


def _ler_instalados(forcar: bool = False) -> dict[str, dict]:
    """{nome: {"full": PackageFullName, "versao": ...}} dos candidatos instalados (cache 5 s)."""
    global _instalados, _lido_em
    with _lock:
        if not forcar and time.time() - _lido_em < 5:
            return _instalados
        nomes = ",".join(aspas_ps(n) for n, *_ in CANDIDATOS)
        s = powershell(
            f"$n = @({nomes}); Get-AppxPackage | Where-Object {{ $n -contains $_.Name -and "
            f"-not $_.NonRemovable }} | ForEach-Object {{ [pscustomobject]@{{ nome = $_.Name; "
            f"full = $_.PackageFullName; versao = [string]$_.Version }} }} | ConvertTo-Json -Compress",
            timeout=90)
        if not s.ok:
            raise RuntimeError(f"Get-AppxPackage falhou: {s.texto()[:200]}")
        dados = json.loads(s.out) if s.out.strip() else []
        if isinstance(dados, dict):
            dados = [dados]
        _instalados = {d["nome"]: {"full": d["full"], "versao": d["versao"]} for d in dados}
        _lido_em = time.time()
        return _instalados


def _abrir_store(busca: str) -> None:
    os.startfile(f"ms-windows-store://search/?query={quote(busca)}")


class AppTweak(Tweak):
    """'Aplicado' = app REMOVIDO."""

    def __init__(self, pacote: str, amigavel: str, busca: str, obs: str):
        if _protegido(pacote):
            raise ValueError(f"App protegido não pode ser removido: {pacote}")
        efeito = f"O app {amigavel} some do seu usuário (atalhos, dados e configurações dele)."
        if obs:
            efeito += " " + obs
        super().__init__(
            id=f"app::{pacote}", nome=f"Remover: {amigavel}", aba=ABA_AGRESSIVA,
            risco=RISCO_MEDIO if obs else RISCO_BAIXO, requer_reinicio=False,
            descricao=f"Pacote {pacote} — removido só para o seu usuário (Remove-AppxPackage).",
            ganho="Um app a menos ocupando espaço, aparecendo no Iniciar e se atualizando sozinho "
                  "pela Store.",
            efeito_colateral=efeito,
            como_desfazer="NÃO É AUTOMÁTICO: desligar o interruptor abre a Microsoft Store na "
                          f"busca por \"{busca}\" — clique em Obter/Instalar para reinstalar.")
        self.pacote = pacote
        self.busca = busca

    def capturar(self):
        info = _ler_instalados().get(self.pacote)
        return {"instalado": info is not None, "versao": info["versao"] if info else None}

    def padrao_windows(self):
        return {"instalado": True, "versao": None}

    def esta_aplicado(self, snapshot) -> bool:
        return not snapshot["instalado"]

    def descrever(self, snapshot) -> str:
        if snapshot["instalado"]:
            return f"Instalado (versão {snapshot['versao']})" if snapshot.get("versao") else "Instalado"
        return "Removido"

    def passos_aplicar(self) -> list[str]:
        return [f"PowerShell: Remove-AppxPackage {self.pacote} (só o usuário atual)"]

    def passos_restaurar(self, snapshot) -> list[str]:
        return [f"Abrir a Microsoft Store na busca \"{self.busca}\" (reinstalação manual)"]

    def _aplicar_real(self) -> None:
        info = _ler_instalados(forcar=True).get(self.pacote)
        if info is None:
            return
        if _protegido(info["full"].split("_")[0]):  # segunda checagem, com o nome real
            raise RuntimeError("Pacote protegido — remoção recusada.")
        s = powershell(f"Remove-AppxPackage -Package {aspas_ps(info['full'])}", timeout=180)
        _ler_instalados(forcar=True)
        if not s.ok:
            raise RuntimeError(f"Remove-AppxPackage falhou: {s.texto()[:200]}")

    def _restaurar_real(self, snapshot) -> None:
        # Usado só na reversão automática após erro: não há como reinstalar sozinho.
        pass

    def desfazer(self, forcar: bool = False) -> Resultado:
        # Reinstalar não sobrescreve nada do usuário: não há conflito possível (forcar é ignorado).
        from core.tweaks import _bloqueio_conflito
        bloqueio = _bloqueio_conflito(self.id)
        if bloqueio:
            historico.registrar_operacao(self.id, self.nome, "desfazer", False, mensagem=bloqueio)
            return Resultado(False, bloqueio, conflito=True)
        passos = self.passos_restaurar(None)
        op = lambda ok, msg: historico.registrar_operacao(self.id, self.nome, "desfazer", ok,  # noqa: E731
                                                          mensagem=msg)
        try:
            atual = self.capturar()
        except Exception as e:
            op(False, f"erro ao ler o estado: {e}")
            return Resultado(False, f"Não foi possível ler o estado atual: {e}")
        if atual["instalado"] and not (contexto.simular() and self._sim_aplicado):
            backup.remover(self.id, "o app já estava instalado")
            op(True, "o app já está instalado")
            return Resultado(True, "O app já está instalado.", [])
        if contexto.simular():
            logger.info(self.nome, f"[SIMULAÇÃO] faria (desfazer): {passos[0]}")
            logger.registrar(self.nome, "Removido", "Store aberta para reinstalar", True, "simulação")
            self._sim_aplicado = False
            backup.remover(self.id)
            op(True, "simulação: abriria a Microsoft Store")
            return Resultado(True, "Simulado: abriria a Microsoft Store para reinstalar.", passos)
        try:
            _abrir_store(self.busca)
        except OSError as e:
            logger.registrar(self.nome, "Removido", "abrir Store", False, str(e))
            op(False, f"não foi possível abrir a Store: {e}")
            return Resultado(False, f"Não foi possível abrir a Microsoft Store: {e}", passos)
        logger.registrar(self.nome, "Removido", "Store aberta para reinstalar", True,
                         "reinstalação manual pelo usuário")
        op(True, "Store aberta; aguardando o usuário reinstalar")
        historico.definir_estado(self.id, historico.APLICADA,
                                 "Store aberta para reinstalar; sai do histórico quando o app voltar.")
        return Resultado(True, "A Microsoft Store foi aberta: clique em Obter/Instalar para "
                               "reinstalar. O item sai do Histórico quando o app voltar.", passos)


_cache: dict[str, AppTweak] = {}


def tweaks_apps() -> list[AppTweak]:
    """Candidatos instalados + os removidos pelo app (que ainda têm backup)."""
    instalados = _ler_instalados(forcar=True)
    saida = []
    for pacote, amigavel, busca, obs in CANDIDATOS:
        id_ = f"app::{pacote}"
        tem_bkp = backup.tem(id_)
        if pacote in instalados and tem_bkp and not contexto.simular():
            backup.remover(id_, "app reinstalado pelo usuário")  # o desfazer está concluído
            tem_bkp = False
        if pacote not in instalados and not tem_bkp and id_ not in _cache:
            continue
        if id_ not in _cache:
            try:
                _cache[id_] = AppTweak(pacote, amigavel, busca, obs)
            except ValueError:
                continue
        saida.append(_cache[id_])
    return saida
