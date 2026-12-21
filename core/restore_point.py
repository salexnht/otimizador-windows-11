"""Ponto de restauração do sistema (Checkpoint-Computer).

Observações do Windows:
- Exige administrador e a Proteção do Sistema ativada no C:.
- Por padrão o Windows só cria UM ponto a cada 24 h; dentro desse intervalo o
  Checkpoint-Computer só emite um aviso e não cria nada. Para cada lote ter o SEU
  ponto, o limite é liberado SÓ durante a criação (SystemRestorePointCreationFrequency
  = 0) e o valor original volta logo depois (inclusive se a criação falhar).
  Se mesmo assim não der, informamos o ponto mais recente (ele continua servindo:
  restaurá-lo desfaz tudo o que o app fizer depois dele).
- Um ponto do próprio app criado há menos de 1 h é reaproveitado (sem isso, vários
  cliques seguidos em "Aplicar" criariam vários pontos e apagariam os mais antigos).
"""

import json
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta

import winreg

from core import contexto, logger, registro
from core.sistema import aspas_ps, powershell

CRIADO = "criado"
RECENTE = "recente"     # já havia um ponto nas últimas 24 h
SIMULADO = "simulado"
FALHOU = "falhou"

REAPROVEITAR = timedelta(hours=1)  # reusa ponto do próprio app criado há menos disso

_CHAVE_SR = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore"
_VALOR_FREQ = "SystemRestorePointCreationFrequency"


class _LimiteLiberado:
    """Zera o intervalo mínimo entre pontos SÓ dentro do bloco e devolve o valor original
    (ou apaga o valor, se ele não existia). Falha ao liberar = segue com o limite normal."""

    def __enter__(self):
        self.original = None
        self.liberado = False
        from core.admin import eh_admin
        if not eh_admin():                      # sem administrador a escrita falharia: nem tenta
            return self
        try:
            self.original = registro.ler("HKLM", _CHAVE_SR, _VALOR_FREQ)
            if self.original["existe"] and self.original["valor"] == 0:
                return self                     # já está liberado neste PC: não mexe
            registro.escrever("HKLM", _CHAVE_SR, _VALOR_FREQ, winreg.REG_DWORD, 0)
            self.liberado = True
        except Exception as e:
            logger.info("Ponto de restauração", f"não foi possível liberar o limite de 24 h ({e})")
        return self

    def __exit__(self, *exc):
        if not self.liberado:
            return False
        try:
            if self.original and self.original["existe"]:
                registro.escrever("HKLM", _CHAVE_SR, _VALOR_FREQ, self.original["tipo"] or winreg.REG_DWORD,
                                  self.original["valor"])
            else:
                registro.apagar_valor("HKLM", _CHAVE_SR, _VALOR_FREQ)
        except Exception as e:
            logger.info("Ponto de restauração", f"ATENÇÃO: não foi possível voltar {_VALOR_FREQ} ao valor "
                                               f"original ({e})")
        return False


@dataclass
class ResultadoPonto:
    status: str
    mensagem: str

    @property
    def protegido(self) -> bool:
        """True se existe um ponto de restauração que cobre as alterações."""
        return self.status in (CRIADO, RECENTE, SIMULADO)


@dataclass
class Ponto:
    seq: int
    data: datetime
    descricao: str


def ultimo_ponto() -> Ponto | None:
    script = (
        "$p = Get-ComputerRestorePoint | Sort-Object SequenceNumber | Select-Object -Last 1; "
        "if ($p) { [pscustomobject]@{ seq = [int]$p.SequenceNumber; "
        "data = $p.ConvertToDateTime($p.CreationTime).ToString('s'); "
        "desc = [string]$p.Description } | ConvertTo-Json -Compress }"
    )
    s = powershell(script, timeout=60)
    if not s.ok or not s.out.strip():
        return None
    try:
        d = json.loads(s.out.strip())
        return Ponto(int(d["seq"]), datetime.fromisoformat(d["data"]), d.get("desc", ""))
    except (ValueError, KeyError):
        return None


def criar_ponto(descricao: str = "Otimizador Windows 11") -> ResultadoPonto:
    if contexto.simular():
        msg = f"[SIMULAÇÃO] faria: criar ponto de restauração \"{descricao}\""
        logger.info("Ponto de restauração", msg)
        return ResultadoPonto(SIMULADO, msg)

    antes = ultimo_ponto()

    # Neste PC o limite de 24 h do Windows pode estar desligado: sem isto, cada
    # clique em "Aplicar" criaria um ponto novo e apagaria os mais antigos.
    if (antes and antes.descricao.startswith("Otimizador")
            and timedelta(0) <= datetime.now() - antes.data < REAPROVEITAR):
        msg = (f"Reaproveitando o ponto de restauração do Otimizador criado às "
               f"{antes.data:%H:%M} (menos de 1 h atrás). Restaurá-lo desfaz também "
               f"o que for alterado agora.")
        logger.info("Ponto de restauração", msg)
        return ResultadoPonto(RECENTE, msg)

    with _LimiteLiberado():
        s = powershell(
            f"Checkpoint-Computer -Description {aspas_ps(descricao)} "
            f"-RestorePointType MODIFY_SETTINGS -WarningAction Continue 3>&1 | Out-String",
            timeout=300,
        )
    depois = ultimo_ponto()

    if depois and (antes is None or depois.seq != antes.seq):
        msg = f"Ponto de restauração criado: \"{depois.descricao}\" ({depois.data:%d/%m/%Y %H:%M})."
        logger.info("Ponto de restauração", msg)
        return ResultadoPonto(CRIADO, msg)

    if depois and datetime.now() - depois.data < timedelta(hours=24):
        msg = (f"O Windows só permite um ponto de restauração a cada 24 h. "
               f"Será usado o mais recente: \"{depois.descricao}\" de {depois.data:%d/%m/%Y %H:%M}. "
               f"Restaurá-lo desfaz também tudo o que for alterado agora.")
        logger.info("Ponto de restauração", msg)
        return ResultadoPonto(RECENTE, msg)

    # Primeira linha da saída do PowerShell (o resto é a "seta" apontando o comando)
    detalhe = next((l.strip() for l in s.texto().splitlines() if l.strip()), "sem detalhes")
    if "acesso negado" in detalhe.lower() or "access is denied" in detalhe.lower() \
            or "administrador" in detalhe.lower() or "administrator" in detalhe.lower():
        causa = "o aplicativo não está rodando como administrador"
    elif "desativad" in detalhe.lower() or "disabled" in detalhe.lower() \
            or "turned off" in detalhe.lower():
        causa = "a Proteção do Sistema está desativada no disco C:"
    else:
        causa = "o Windows recusou a criação"
    msg = f"Não foi possível criar o ponto de restauração: {causa}.\nDetalhe: {detalhe}"
    logger.info("Ponto de restauração", "FALHOU — " + msg)
    return ResultadoPonto(FALHOU, msg)


def abrir_restauracao_sistema() -> None:
    """Abre o assistente de Restauração do Sistema do Windows."""
    subprocess.Popen(["rstrui.exe"])
