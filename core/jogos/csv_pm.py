"""Leitura do CSV do PresentMon (só leitura, nada é alterado).

Formato esperado: o PADRÃO do PresentMon 2.6.0 (README-ConsoleApplication.md da v2.6.0), por exemplo
`Application, ProcessID, SwapChainAddress, ..., CPUStartTime, MsCPUBusy, ..., MsGPUBusy, ...,
DisplayedTime, ..., MsBetweenPresents, ..., MsBetweenDisplayChange, ...`.
Também aceitamos os nomes das versões anteriores (2.3: `FrameTime`, `CPUBusy`, `GPUBusy`; 1.x:
`TimeInSeconds`, `msBetweenPresents`, `Dropped`), porque um executável escolhido manualmente pode
ser de outra versão. Colunas obrigatórias ausentes → FormatoIncompativel ("versão incompatível").

Robustez: "NA" vira None; linha final cortada (arquivo truncado) é descartada e marcada; linhas com
tempo de quadro inválido são contadas e ignoradas; várias swapchains ficam separadas.
"""

import csv
import io
import os
from dataclasses import dataclass, field

# nome lógico -> nomes aceitos no cabeçalho (o primeiro é o da 2.6.0)
ALIASES = {
    "app": ("Application",),
    "pid": ("ProcessID",),
    "swapchain": ("SwapChainAddress",),
    "tempo": ("CPUStartTime", "TimeInSeconds"),
    "quadro": ("MsBetweenPresents", "FrameTime", "msBetweenPresents"),
    "exibido_ms": ("DisplayedTime",),
    "entre_exibicoes": ("MsBetweenDisplayChange", "msBetweenDisplayChange"),
    "descartado": ("Dropped",),
    "cpu_ocupada": ("MsCPUBusy", "CPUBusy"),
    "gpu_ocupada": ("MsGPUBusy", "GPUBusy"),
    "modo": ("PresentMode",),
    "tearing": ("AllowsTearing",),
    "sync": ("SyncInterval",),
    "runtime": ("PresentRuntime",),
}
OBRIGATORIAS = ("app", "pid", "swapchain", "quadro")
# unidade de cada nome de tempo (o resto é ms)
_TEMPO_EM_SEGUNDOS = {"TimeInSeconds"}
LIMITE_BYTES = 512 * 1024 * 1024     # proteção: nunca ler um "CSV" gigante para a memória


class FormatoIncompativel(Exception):
    """O cabeçalho não tem as colunas de que precisamos (provável versão incompatível)."""


@dataclass
class Quadro:
    t_ms: float | None                 # início do quadro desde o começo da gravação (ms)
    ms: float                          # tempo de quadro (entre apresentações)
    exibido: bool | None               # None = o CSV não diz
    ms_exibicao: float | None = None   # entre mudanças de tela (None se não exibido/ausente)
    cpu_ms: float | None = None
    gpu_ms: float | None = None


@dataclass
class Swapchain:
    app: str
    pid: int | None
    endereco: str
    runtime: str = ""
    modos: dict = field(default_factory=dict)       # PresentMode -> quantos quadros
    quadros: list = field(default_factory=list)

    @property
    def chave(self) -> tuple:
        return (self.pid, self.endereco)


@dataclass
class LeituraCSV:
    caminho: str
    colunas: list[str]
    usadas: dict                                     # nome lógico -> nome encontrado no cabeçalho
    swapchains: dict = field(default_factory=dict)   # (pid, endereço) -> Swapchain
    linhas: int = 0
    linhas_invalidas: int = 0
    truncado: bool = False
    avisos: list = field(default_factory=list)

    @property
    def total_quadros(self) -> int:
        return sum(len(s.quadros) for s in self.swapchains.values())

    def principal(self) -> Swapchain | None:
        """A swapchain com mais quadros (as outras são informadas à parte)."""
        if not self.swapchains:
            return None
        return max(self.swapchains.values(), key=lambda s: (len(s.quadros), s.endereco))

    def outras(self) -> list[Swapchain]:
        p = self.principal()
        return sorted((s for s in self.swapchains.values() if s is not p), key=lambda s: -len(s.quadros))


def _num(v: str | None) -> float | None:
    if v is None:
        return None
    v = v.strip()
    if not v or v.upper() == "NA":
        return None
    try:
        x = float(v)
    except ValueError:
        return None
    return x if x == x and x not in (float("inf"), float("-inf")) else None


def mapear_colunas(cabecalho: list[str]) -> dict:
    """{nome lógico: nome no cabeçalho}. Lança FormatoIncompativel se faltar algo obrigatório."""
    limpo = [c.strip().lstrip("﻿") for c in cabecalho]
    usadas = {}
    for logico, nomes in ALIASES.items():
        for n in nomes:
            if n in limpo:
                usadas[logico] = n
                break
    faltando = [l for l in OBRIGATORIAS if l not in usadas]
    if faltando:
        esperado = ", ".join(ALIASES[l][0] for l in faltando)
        raise FormatoIncompativel(f"versão incompatível: colunas esperadas ausentes ({esperado})")
    return usadas


def ler(caminho: str) -> LeituraCSV:
    """Lê o CSV inteiro. Lança FileNotFoundError, FormatoIncompativel ou ValueError (vazio/grande demais)."""
    tam = os.path.getsize(caminho)
    if tam == 0:
        raise ValueError("o arquivo CSV está vazio")
    if tam > LIMITE_BYTES:
        raise ValueError(f"o arquivo CSV é grande demais ({tam / 2**20:.0f} MB); não foi lido")
    with open(caminho, "rb") as f:
        bruto = f.read()
    texto = bruto.decode("utf-8-sig", errors="replace")
    termina_em_linha = texto.endswith("\n")
    return ler_texto(texto, caminho, termina_em_linha)


def ler_texto(texto: str, caminho: str = "", termina_em_linha: bool = True) -> LeituraCSV:
    linhas = list(csv.reader(io.StringIO(texto)))
    while linhas and not any(c.strip() for c in linhas[-1]):
        linhas.pop()
    if not linhas:
        raise ValueError("o arquivo CSV está vazio")
    cab = [c.strip().lstrip("﻿") for c in linhas[0]]
    usadas = mapear_colunas(cab)
    idx = {l: cab.index(n) for l, n in usadas.items()}
    r = LeituraCSV(caminho, cab, usadas)
    corpo = linhas[1:]
    # última linha sem quebra de linha final e mais curta que o cabeçalho = gravação interrompida
    if corpo and not termina_em_linha and len(corpo[-1]) < len(cab):
        corpo.pop()
        r.truncado = True
    seg = usadas.get("tempo") in _TEMPO_EM_SEGUNDOS
    for campos in corpo:
        r.linhas += 1
        if len(campos) < len(cab):
            r.linhas_invalidas += 1         # linha cortada no meio do arquivo: não dá para confiar nela
            continue

        def campo(l):
            return campos[idx[l]] if l in idx else None

        ms = _num(campo("quadro"))
        if ms is None or ms <= 0:
            r.linhas_invalidas += 1
            continue
        t = _num(campo("tempo"))
        if t is not None and seg:
            t *= 1000.0
        exib_ms = _num(campo("exibido_ms")) if "exibido_ms" in idx else None
        if "exibido_ms" in idx:
            exibido = exib_ms is not None
        elif "descartado" in idx:
            d = _num(campo("descartado"))
            exibido = None if d is None else d == 0
        else:
            exibido = None
        pid_v = _num(campo("pid"))
        pid = int(pid_v) if pid_v is not None else None
        chave = (pid, (campo("swapchain") or "").strip())
        sc = r.swapchains.get(chave)
        if sc is None:
            sc = r.swapchains[chave] = Swapchain((campo("app") or "").strip(), pid, chave[1],
                                                 (campo("runtime") or "").strip())
        modo = (campo("modo") or "").strip()
        if modo:
            sc.modos[modo] = sc.modos.get(modo, 0) + 1
        entre = _num(campo("entre_exibicoes"))
        sc.quadros.append(Quadro(t, ms, exibido, entre if exibido else None,
                                 _num(campo("cpu_ocupada")), _num(campo("gpu_ocupada"))))
    if r.truncado:
        r.avisos.append("a última linha do CSV estava incompleta (gravação interrompida) e foi descartada")
    if r.linhas_invalidas:
        r.avisos.append(f"{r.linhas_invalidas} linha(s) sem tempo de quadro válido foram ignoradas")
    return r
