"""O retrato do PC que as regras recebem (Fatos) e a coleta real — SOMENTE LEITURA.

Cada parte é coletada de forma independente: se uma falhar, fica None com o motivo em
`indisponivel[parte]` e as outras seguem. Os testes montam Fatos falsos (PCs de todo tipo).
"""

import ctypes
import re
import time
import winreg
from dataclasses import dataclass, field

# Operação "retrim" no registro do Otimizador de unidades. O nome vem TRADUZIDO:
#   "retrim" (inglês, citado na Microsoft Q&A) · "otimizar novamente" (pt-BR, verificado neste PC).
# Reforço: código interno observado no evento (não documentado). Sem nenhum dos dois → desconhecido.
NOMES_RETRIM = {"retrim", "otimizar novamente"}
NOMES_NAO_RETRIM = {"defragmentation", "desfragmentação", "analysis", "análise", "boot optimization",
                    "otimização de inicialização", "slab consolidation"}
_BIN_RETRIM, _BIN_DESFRAG = "BC020000", "ED010000"
COD_NAO_SUPORTADO = "0x8900002a"       # "não suportado" (comunidade) — o código não muda com o idioma
COD_CANCELADO = "0x89000006"           # manutenção interrompida porque o PC voltou a ser usado: NORMAL

# Plano/modo de energia (📘 GUIDs da Microsoft)
PLANO_ECONOMIA = "a1841308-3541-4fab-bc81-f71556f20b4a"
MODO_MELHOR_EFICIENCIA = "961cc777-2547-4f9d-8174-7d86181b8a7a"    # GUID_POWER_MODE_BEST_EFFICIENCY

METRICAS_USADAS = ("ram.uso", "ram.commit", "ram.paginas_entrada")


@dataclass
class VolumeInfo:
    letra: str                 # "C:"
    guid: str | None           # \\?\Volume{...}\ — identifica a unidade mesmo se a letra mudar
    total: int
    livre: int
    sistema_arquivos: str | None = None


@dataclass
class Fatos:
    agora: float
    inventario: object | None = None             # core.hardware.Inventario
    tem_bateria: bool | None = None              # None = não deu para saber
    ram_total: int | None = None                 # bytes
    metricas: dict = field(default_factory=dict) # id -> [(t, media, minimo, maximo)] por minuto, 7 dias
    discos: list | None = None                   # [core.detalhes.EstadoDisco]
    volumes: list | None = None                  # [VolumeInfo]
    disco_sistema: str = "C:"
    trim: dict | None = None                     # {"NTFS": bool|None, "ReFS": ...}
    otimizacao: dict | None = None               # {"eventos": [classificados], "tarefa": str|None}
    pendentes_app: list | None = None            # nomes de ajustes do app aguardando reinício
    reinicio_windows: dict | None = None         # {"wu": bool, "cbs": bool, "desde": t|None}
    segundos_ligado: int | None = None
    energia: dict | None = None                  # {"plano": guid, "plano_nome": str, "modo_ac": guid|None}
    indisponivel: dict = field(default_factory=dict)   # parte -> motivo
    custo_ms: dict = field(default_factory=dict)       # parte -> ms gastos na coleta


# ============================================================ classificação (pura)
def classificar_otimizacao(ev: dict) -> dict:
    """Evento 258/264 do Otimizador de unidades → {t, letra, ok, retrim (True/False/None), nao_suportado, cancelado}."""
    op = (ev.get("op") or "").strip().lower()
    binario = (ev.get("bin") or "").upper()
    codigo = (ev.get("cod") or "").lower()
    if op in NOMES_RETRIM or binario[8:16] == _BIN_RETRIM:
        retrim = True
    elif op in NOMES_NAO_RETRIM or binario[8:16] == _BIN_DESFRAG:
        retrim = False
    else:
        retrim = None                              # idioma/versão não reconhecidos: não supõe
    m = re.search(r"\(([A-Za-z]):\)", ev.get("vol") or "")
    falhou = ev.get("id") == 264
    return {"t": float(ev.get("t") or 0), "letra": (m.group(1).upper() + ":") if m else None,
            "ok": ev.get("id") == 258, "retrim": retrim,
            "nao_suportado": falhou and COD_NAO_SUPORTADO in codigo,
            "cancelado": falhou and COD_CANCELADO in codigo}


# ===================================================================== coleta
def _parte(f: Fatos, nome: str, fn):
    t = time.perf_counter()
    try:
        fn()
    except Exception as e:
        f.indisponivel[nome] = f"{type(e).__name__}: {e}"
    f.custo_ms[nome] = round((time.perf_counter() - t) * 1000, 1)


def _guid_volume(letra: str) -> str | None:
    buf = ctypes.create_unicode_buffer(64)
    if ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(f"{letra}\\", buf, 64):
        return buf.value
    return None


def _chave_desde(caminho: str) -> float | None:
    """Data de modificação de uma chave do registro (epoch), ou None se ela não existe."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, caminho, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return winreg.QueryInfoKey(k)[2] / 1e7 - 11644473600
    except FileNotFoundError:
        return None


# Partes da coleta (nome -> o que preenche). Separadas para que uma reavaliação recolete SÓ o que
# pode ter mudado (ex.: depois de aplicar um ajuste: energia e pendências), reaproveitando o resto.
PARTES = ("inventario", "bateria", "ram", "metricas", "discos", "volumes", "trim", "otimizacao",
          "pendentes_app", "reinicio", "energia")
_CAMPOS = {"inventario": ("inventario",), "bateria": ("tem_bateria",), "ram": ("ram_total",),
           "metricas": ("metricas",), "discos": ("discos",), "volumes": ("volumes",), "trim": ("trim",),
           "otimizacao": ("otimizacao",), "pendentes_app": ("pendentes_app",),
           "reinicio": ("reinicio_windows", "segundos_ligado"), "energia": ("energia",)}


def coletar(agora: float | None = None, partes=None, base: Fatos | None = None) -> Fatos:
    """Coleta real (só lê: inventário em cache, PowerShell de consulta, registro, contadores).
    partes=None coleta tudo; com `base`, as partes não pedidas são copiadas dela (sem consultar o Windows)."""
    import copy
    import os

    import psutil

    from core import detalhes, diagnostico, hardware, historico, metricas, registro
    from core.nativo import segundos_ligado

    f = Fatos(agora=agora or time.time())
    f.disco_sistema = os.environ.get("SystemDrive", "C:").upper()
    pedidas = set(PARTES if partes is None else partes)
    if base is not None:
        for p in PARTES:
            if p not in pedidas:
                for campo in _CAMPOS[p]:
                    setattr(f, campo, copy.copy(getattr(base, campo)))
                if p in base.indisponivel:
                    f.indisponivel[p] = base.indisponivel[p]
        f.indisponivel.update({k: v for k, v in base.indisponivel.items() if k == "inventario_parcial"})
    else:
        pedidas = set(PARTES)

    def inv():
        i = hardware.inventario()
        f.inventario = i
        if i.erros:
            f.indisponivel["inventario_parcial"] = "; ".join(f"{k}: {v}" for k, v in i.erros.items())

    def bateria():
        f.tem_bateria = psutil.sensors_battery() is not None

    def ram():
        f.ram_total = psutil.virtual_memory().total

    def mets():
        f.metricas = {i: metricas.consultar(i, 7 * 86400, f.agora, balde_s=60) for i in METRICAS_USADAS}

    def discos():
        d, erro = detalhes.estado_discos()
        if erro:
            raise OSError(erro)
        f.discos = d

    def volumes():
        f.volumes = [VolumeInfo(v.letra.upper(), _guid_volume(v.letra), v.total, v.livre, v.sistema_arquivos)
                     for v in detalhes.volumes()]

    def trim():
        por_fs, msg = detalhes.trim_por_sistema()
        if all(v is None for v in por_fs.values()):
            raise OSError(msg)
        f.trim = por_fs

    def otim():
        d = detalhes.eventos_otimizacao(35)
        if d.get("erro"):
            raise OSError(d["erro"])
        f.otimizacao = {"eventos": [classificar_otimizacao(e) for e in d["eventos"]], "tarefa": d.get("tarefa")}

    def pendentes():
        f.pendentes_app = [it.get("nome") or k for k, it in historico.itens_ativos().items()
                           if it.get("estado") == historico.PENDENTE_REINICIO]

    def reinicio():
        wu = _chave_desde(r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired")
        cbs = _chave_desde(r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending")
        datas = [x for x in (wu, cbs) if x]
        f.reinicio_windows = {"wu": wu is not None, "cbs": cbs is not None, "desde": min(datas) if datas else None}
        f.segundos_ligado = segundos_ligado()

    def energia():
        p = diagnostico.plano_ativo()
        if p is None:
            raise OSError("powercfg não informou o plano ativo")
        modo = registro.ler("HKLM", r"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes",
                            "ActiveOverlayAcPowerScheme")
        f.energia = {"plano": p[0], "plano_nome": p[1],
                     "modo_ac": (str(modo["valor"]).lower() or None) if modo["existe"] else None}

    funcoes = {"inventario": inv, "bateria": bateria, "ram": ram, "metricas": mets, "discos": discos,
               "volumes": volumes, "trim": trim, "otimizacao": otim, "pendentes_app": pendentes,
               "reinicio": reinicio, "energia": energia}
    for nome in PARTES:
        if nome in pedidas:
            f.indisponivel.pop(nome, None)
            _parte(f, nome, funcoes[nome])
    return f