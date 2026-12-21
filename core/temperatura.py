"""Sensores da CPU via LibreHardwareMonitor (somente leitura): temperatura e clock real.

- Biblioteca: lib/LibreHardwareMonitor/LibreHardwareMonitorLib.dll (v0.9.6, .NET Framework),
  carregada com pythonnet. Acesso ao sensor: driver PawnIO. Sem administrador o driver
  não responde (leitura 0) → "Indisponível" com o motivo; nunca um valor inventado.
- Funciona com AMD e Intel (o LHM sabe ler os dois).

LIMITE TÉRMICO (TjMax) — só de fontes confiáveis, nunca um número genérico:
  1. Intel: o próprio processador informa a distância até o limite (sensores
     "Distance to TjMax"); limite = temperatura + distância.
  2. AMD: tabela abaixo, com a "Max. Operating Temperature (Tjmax)" da especificação
     oficial de cada modelo. Modelos fora da tabela → limite "não identificado".
  Sem limite identificado a temperatura é mostrada normalmente, SEM classificação
  (nada de "seguro"/"perigoso" baseado em chute).
"""

import os
import re
import threading
from dataclasses import dataclass, field

from core import contexto

PASTA_LHM = os.path.join(contexto.PASTA_RECURSOS, "lib", "LibreHardwareMonitor")

# (padrão do nome, TjMax °C) — especificação oficial AMD ("Max. Operating Temperature (Tjmax)").
# Só modelos em que o sensor Tctl/Tdie não tem deslocamento (Ryzen 5000 em diante).
TJMAX_AMD = [
    (r"Ryzen 7 5800X3D", 90),
    (r"Ryzen 5 5600X\b", 95),
    (r"Ryzen 7 5800X\b", 90),
    (r"Ryzen 9 5900X\b", 90),
    (r"Ryzen 9 5950X\b", 90),
    (r"Ryzen 7 7800X3D", 89),
    (r"Ryzen [579] 7[69]\d0X\b", 95),       # 7600X, 7700X, 7900X, 7950X
    (r"Ryzen [79] 9[89]\d0X3D", 95),         # 9800X3D, 9900X3D, 9950X3D
]
FONTE_TABELA = "especificação oficial da AMD para este modelo"
FONTE_INTEL = "informado pelo próprio processador (Distance to TjMax)"


@dataclass
class Leitura:
    cpu: float | None = None                 # temperatura principal
    nome_cpu: str = ""
    extras: list[tuple[str, float]] = field(default_factory=list)
    tjmax: float | None = None               # limite térmico, se identificado com confiança
    fonte_tjmax: str | None = None
    clock_medio_mhz: float | None = None     # clock REAL dos núcleos (não o nominal)
    clock_max_mhz: float | None = None
    erro: str = ""


def tjmax_por_modelo(nome_cpu: str) -> int | None:
    for padrao, valor in TJMAX_AMD:
        if re.search(padrao, nome_cpu or "", re.I):
            return valor
    return None


def classificar(temp: float, tjmax: float | None) -> tuple[str, str]:
    """(nível, texto). Sem TjMax confiável → nível 'neutro' e nenhuma classificação."""
    if tjmax is None:
        return "neutro", "Limite térmico deste modelo não identificado: temperatura apenas informativa."
    margem = tjmax - temp
    if margem >= 25:
        return "ok", f"Tranquilo ({margem:.0f} °C abaixo do limite de {tjmax:.0f} °C)."
    if margem >= 10:
        return "info", f"Normal sob carga ({margem:.0f} °C abaixo do limite de {tjmax:.0f} °C)."
    if margem >= 3:
        return "aviso", f"Perto do limite de {tjmax:.0f} °C (faltam {margem:.0f} °C)."
    return "risco", f"No limite de {tjmax:.0f} °C: o processador reduz o clock para se proteger."


class _Leitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._computer = None
        self._tipos = None
        self._erro_fixo = ""

    def _iniciar(self):
        if self._computer is not None or self._erro_fixo:
            return
        dll = os.path.join(PASTA_LHM, "LibreHardwareMonitorLib.dll")
        if not os.path.exists(dll):
            self._erro_fixo = "Biblioteca LibreHardwareMonitor não encontrada (pasta lib)."
            return
        try:
            from clr_loader import get_netfx
            from pythonnet import set_runtime
            try:
                set_runtime(get_netfx())
            except RuntimeError:
                pass  # runtime já carregado
            import clr  # noqa: F401  (pythonnet)
            import sys
            if PASTA_LHM not in sys.path:
                sys.path.append(PASTA_LHM)
            clr.AddReference(dll)
            from LibreHardwareMonitor.Hardware import Computer, HardwareType, SensorType
            c = Computer()
            c.IsCpuEnabled = True
            c.Open()
            self._computer = c
            self._tipos = (SensorType.Temperature, SensorType.Clock, HardwareType.Cpu)
        except Exception as e:  # pythonnet ausente, .NET com problema etc.
            self._erro_fixo = f"Não foi possível carregar o leitor de sensores: {e}"

    def ler(self) -> Leitura:
        with self._lock:
            self._iniciar()
            if self._erro_fixo:
                return Leitura(erro=self._erro_fixo)
            t_temp, t_clock, t_cpu = self._tipos
            try:
                for hw in self._computer.Hardware:
                    if hw.HardwareType != t_cpu:
                        continue
                    hw.Update()
                    nome = str(hw.Name)
                    temps, distancias, clocks = [], [], []
                    for s in hw.Sensors:
                        if s.Value is None:
                            continue
                        n, v = str(s.Name), float(s.Value)
                        if s.SensorType == t_temp:
                            (distancias if "distance to tjmax" in n.lower() else temps).append((n, v))
                        elif s.SensorType == t_clock and n.lower().startswith("core"):
                            clocks.append(v)
                    validos = [(n, v) for n, v in temps if 1 < v < 125]
                    if not validos:
                        return Leitura(nome_cpu=nome,
                                       erro="O sensor não respondeu (sem administrador ou sem suporte).")
                    baixo = {n.lower(): v for n, v in validos}
                    principal = next((v for n, v in validos if "tctl" in n.lower() or "tdie" in n.lower()), None)
                    if principal is None:
                        principal = baixo.get("cpu package", baixo.get("core max", max(v for _n, v in validos)))
                    tjmax, fonte = None, None
                    if distancias:          # Intel: o processador informa o próprio limite
                        por_core = {n.lower().replace(" distance to tjmax", ""): d for n, d in distancias}
                        pares = [(baixo[k], d) for k, d in por_core.items() if k in baixo]
                        if pares:
                            tjmax, fonte = round(max(t + d for t, d in pares)), FONTE_INTEL
                    if tjmax is None:
                        tab = tjmax_por_modelo(nome)
                        if tab is not None:
                            tjmax, fonte = tab, FONTE_TABELA
                    clocks_ok = [c for c in clocks if c > 100]
                    extras = [(n, v) for n, v in validos if v != principal]
                    return Leitura(principal, nome, extras, tjmax, fonte,
                                   sum(clocks_ok) / len(clocks_ok) if clocks_ok else None,
                                   max(clocks_ok) if clocks_ok else None)
                return Leitura(erro="Nenhum sensor de CPU encontrado.")
            except Exception as e:
                return Leitura(erro=f"Erro ao ler o sensor: {e}")

    def fechar(self):
        with self._lock:
            if self._computer is not None:
                try:
                    self._computer.Close()
                except Exception:
                    pass
                self._computer = None


_leitor = _Leitor()


def ler() -> Leitura:
    return _leitor.ler()


def fechar() -> None:
    _leitor.fechar()
