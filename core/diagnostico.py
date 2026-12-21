"""Coleta de informações do sistema — SOMENTE LEITURA.

Cada coletor é independente: se um falhar, os outros continuam e o item
aparece como "indisponível" com o motivo.
"""

import ctypes
import json
import os
import re
import shutil
import string
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from core import inicializacao, registro
from core.nativo import segundos_ligado, estado_memoria
from core.formato import formatar_bytes as _bytes
from core.sistema import executar, powershell

# Níveis (definem a cor na interface)
OK = "ok"
INFO = "info"
AVISO = "aviso"
RISCO = "risco"
INDISPONIVEL = "indisponivel"


@dataclass
class Info:
    chave: str
    titulo: str
    valor: str
    detalhe: str = ""
    nivel: str = INFO
    progresso: float | None = None   # 0..1 para barra


@dataclass
class Diagnostico:
    sistema: list[Info]
    discos: list[Info]


# ---------------------------------------------------------------- utilitários


def formatar_tempo(seg: int) -> str:
    d, r = divmod(seg, 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    if d:
        return f"{d}d {h:02d}h {m:02d}min"
    return f"{h:02d}h {m:02d}min {s:02d}s"


# ------------------------------------------------------------------ coletores
def _tempo_ligado() -> Info:
    seg = segundos_ligado()
    nivel = AVISO if seg > 7 * 86400 else INFO
    det = "Desde o último desligamento completo ou reinício."
    if nivel == AVISO:
        det += " Mais de 7 dias: um reinício ajuda a aplicar atualizações e liberar recursos."
    return Info("uptime", "Tempo ligado", formatar_tempo(seg), det, nivel)


_PLANOS = {
    "381b4222-f694-41f0-9685-ff5bb260df2e": "Equilibrado",
    "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "Alto desempenho",
    "a1841308-3541-4fab-bc81-f71556f20b4a": "Economia de energia",
    "e9a42b02-d5df-448d-aa00-03f14749eb61": "Desempenho máximo",
}


def plano_ativo() -> tuple[str, str] | None:
    """(guid, nome) do plano de energia ativo, ou None se não deu para ler (só leitura)."""
    s = executar(["powercfg", "/getactivescheme"])
    m = re.search(r"([0-9a-fA-F-]{36})\s*\((.+)\)", s.out)
    return (m.group(1).lower(), m.group(2).strip()) if m else None


def _plano_energia() -> Info:
    p = plano_ativo()
    if not p:
        return Info("plano", "Plano de energia", "Indisponível", "powercfg não respondeu", INDISPONIVEL)
    guid, nome = p
    if guid == "381b4222-f694-41f0-9685-ff5bb260df2e":
        return Info("plano", "Plano de energia", nome,
                    "Plano recomendado pela Microsoft para a maioria dos PCs: o processador sobe o clock "
                    "sozinho quando precisa.", OK)
    return Info("plano", "Plano de energia", nome,
                f"{_PLANOS.get(guid, 'Plano personalizado')}. Nos processadores atuais o Equilibrado "
                "costuma bastar; outros planos aumentam consumo e calor em repouso.", INFO)


def _inicializacao_rapida() -> Info:
    v = registro.ler("HKLM", r"SYSTEM\CurrentControlSet\Control\Session Manager\Power",
                     "HiberbootEnabled")
    if v["existe"] and v["valor"] == 0:
        return Info("fast_startup", "Inicialização Rápida", "Desligada",
                    "Desligar faz um desligamento completo; o tempo ligado zera.", OK)
    return Info("fast_startup", "Inicialização Rápida", "Ligada",
                "Ao desligar, o Windows hiberna o núcleo: o tempo ligado não zera.", INFO)


def _hibernacao() -> Info:
    from core.catalogo import hibernacao_ligada
    arq = os.path.join(os.environ.get("SystemDrive", "C:") + "\\", "hiberfil.sys")
    tamanho = None
    try:
        if os.path.exists(arq):
            tamanho = os.stat(arq).st_size
    except OSError:
        pass
    if not hibernacao_ligada():
        det = "hiberfil.sys não existe." if tamanho is None else f"hiberfil.sys ainda ocupa {_bytes(tamanho)}."
        return Info("hibernacao", "Hibernação", "Desligada", det, OK)
    det = f"hiberfil.sys ocupa {_bytes(tamanho)} no C:." if tamanho else "Hibernação disponível."
    return Info("hibernacao", "Hibernação", "Ligada", det, INFO)


def _memoria() -> Info:
    st = estado_memoria()
    usado = st.ullTotalPhys - st.ullAvailPhys
    frac = usado / st.ullTotalPhys
    nivel = RISCO if frac > 0.9 else AVISO if frac > 0.75 else OK
    return Info("ram", "Memória RAM", f"{_bytes(usado)} de {_bytes(st.ullTotalPhys)}",
                f"{frac:.0%} em uso — {_bytes(st.ullAvailPhys)} livres.", nivel, frac)


def _programas_inicializacao() -> Info:
    itens = inicializacao.listar()
    ativos = sum(1 for i in itens if i.habilitado)
    nivel = AVISO if ativos > 12 else INFO
    return Info("startup", "Programas na inicialização", f"{ativos} ativo" + ("" if ativos == 1 else "s"),
                f"{len(itens)} no total ({len(itens) - ativos} desativados). "
                f"Não inclui apps da Microsoft Store.", nivel)



def info_insider() -> tuple[bool, str | None]:
    """(está no Programa Insider?, canal). O canal nem sempre fica gravado; a presença da
    chave WindowsSelfHost\\Applicability indica inscrição."""
    canal = (registro.ler("HKLM", r"SOFTWARE\Microsoft\WindowsSelfHost\UI\Selection", "UIBranch")["valor"]
             or registro.ler("HKLM", r"SOFTWARE\Microsoft\WindowsSelfHost\Applicability", "BranchName")["valor"])
    return bool(canal) or registro.chave_existe("HKLM", r"SOFTWARE\Microsoft\WindowsSelfHost\Applicability"), canal


def _versao_windows() -> Info:
    cv = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    ler = lambda n: registro.ler("HKLM", cv, n)["valor"]
    build = int(ler("CurrentBuildNumber") or 0)
    ubr = ler("UBR")
    edicao = (ler("EditionID") or "").replace("Professional", "Pro")
    nome = "Windows 11" if build >= 22000 else "Windows 10"
    versao = ler("DisplayVersion") or ""
    # O canal (Dev/Beta/Canary) nem sempre fica gravado; a presença da chave
    # WindowsSelfHost\Applicability indica inscrição no Programa Insider.
    insider, canal = info_insider()
    det = f"{nome} {edicao} {versao}".strip()
    nivel = INFO
    if insider:
        det += f" · Insider{f' ({canal})' if canal else ''} — mudanças agressivas exigem cuidado extra."
        nivel = AVISO
    return Info("windows", "Windows", f"Build {build}.{ubr}" if ubr is not None else f"Build {build}",
                det, nivel)


def _tipos_discos() -> dict[str, str]:
    """{'C': 'NVMe Samsung 980', ...} — vazio se não conseguir ler."""
    s = powershell(
        "Get-Partition | Where-Object DriveLetter | ForEach-Object { "
        "$d = Get-Disk -Number $_.DiskNumber; "
        "$p = Get-PhysicalDisk | Where-Object DeviceId -eq ([string]$_.DiskNumber); "
        "[pscustomobject]@{ l = [string]$_.DriveLetter; bus = [string]$d.BusType; "
        "media = [string]$p.MediaType; modelo = [string]$d.FriendlyName } } | ConvertTo-Json -Compress",
        timeout=60,
    )
    if not s.ok or not s.out.strip():
        return {}
    try:
        dados = json.loads(s.out)
    except ValueError:
        return {}
    dados = dados if isinstance(dados, list) else [dados]
    tipos = {}
    for d in dados:
        bus, media = d.get("bus", ""), d.get("media", "")
        if bus == "NVMe":
            tipo = "NVMe"
        elif media == "SSD":
            tipo = f"SSD {bus}" if bus else "SSD"
        elif media == "HDD":
            tipo = "HD"
        else:
            tipo = bus or "Disco"
        tipos[d["l"].upper()] = f"{tipo} · {d.get('modelo', '').strip()}".strip(" ·")
    return tipos


def _discos() -> list[Info]:
    k32 = ctypes.windll.kernel32
    mascara = k32.GetLogicalDrives()
    sistema = os.environ.get("SystemDrive", "C:")[0].upper()
    tipos = _tipos_discos()
    saida = []
    for i, letra in enumerate(string.ascii_uppercase):
        if not mascara & (1 << i):
            continue
        raiz = f"{letra}:\\"
        if k32.GetDriveTypeW(raiz) != 3:  # DRIVE_FIXED
            continue
        try:
            uso = shutil.disk_usage(raiz)
        except OSError:
            continue
        rotulo = ctypes.create_unicode_buffer(261)
        k32.GetVolumeInformationW(raiz, rotulo, 261, None, None, None, None, 0)
        livre_frac = uso.free / uso.total if uso.total else 0
        nivel = RISCO if livre_frac < 0.05 else AVISO if livre_frac < 0.15 else OK
        nome = f"{letra}:" + (f" {rotulo.value}" if rotulo.value else "")
        if letra == sistema:
            nome += " (Windows)"
        det = f"{_bytes(uso.free)} livres de {_bytes(uso.total)} ({livre_frac:.0%})"
        if letra in tipos:
            det += f"\n{tipos[letra]}"
        saida.append(Info(f"disco_{letra}", nome, f"{_bytes(uso.free)} livres", det, nivel,
                          1 - livre_frac))
    return saida


def _seguro(fn, chave: str, titulo: str):
    try:
        return fn()
    except Exception as e:
        return Info(chave, titulo, "Indisponível", f"Erro ao ler: {e}", INDISPONIVEL)


def coletar() -> Diagnostico:
    coletores = [
        (_versao_windows, "windows", "Windows"),
        (_tempo_ligado, "uptime", "Tempo ligado"),
        (_memoria, "ram", "Memória RAM"),
        (_plano_energia, "plano", "Plano de energia"),
        (_inicializacao_rapida, "fast_startup", "Inicialização Rápida"),
        (_hibernacao, "hibernacao", "Hibernação"),
        (_programas_inicializacao, "startup", "Programas na inicialização"),
    ]
    with ThreadPoolExecutor(max_workers=4) as ex:
        fut_discos = ex.submit(lambda: _seguro(_discos, "discos", "Discos"))
        futs = [ex.submit(_seguro, fn, ch, t) for fn, ch, t in coletores]
        sistema = [f.result() for f in futs]
        discos = fut_discos.result()
    if isinstance(discos, Info):  # falhou inteiro
        discos = [discos]
    return Diagnostico(sistema, discos)
