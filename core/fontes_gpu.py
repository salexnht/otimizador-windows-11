"""Fontes de GPU: NVIDIA pela NVML (nvml.dll do driver) e qualquer fabricante pelos
contadores do Windows (PDH), com o nome de cada placa obtido por LUID (D3DKMT)."""

import ctypes
import os
import re
from ctypes import wintypes

from core import hardware
from core.monitor import DefMetrica, Fonte, FonteIndisponivel

# ===================================================================== GPU NVIDIA (NVML)
class _NvUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("mem", ctypes.c_uint)]


class _NvMem(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class FonteGPUNvidia(Fonte):
    """NVIDIA pela NVML (nvml.dll, instalada com o driver). Leitura direta, sem programas externos."""
    id, nome = "gpu_nvidia", "GPU NVIDIA (NVML)"
    intervalo_base, intervalo_max = 1.0, 10.0

    def preparar(self):
        caminhos = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"),
                    r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"]
        self._nv = None
        for c in caminhos:
            if os.path.exists(c):
                try:
                    self._nv = ctypes.WinDLL(c)
                    break
                except OSError:
                    pass
        if self._nv is None:
            raise FonteIndisponivel("nenhuma placa NVIDIA com driver (nvml.dll não encontrada)")
        if self._nv.nvmlInit_v2() != 0:
            raise FonteIndisponivel("NVML não iniciou (driver NVIDIA com problema?)")
        n = ctypes.c_uint()
        self._nv.nvmlDeviceGetCount_v2(ctypes.byref(n))
        if n.value == 0:
            raise FonteIndisponivel("NVML não encontrou placas")
        self._h, self.titulos_grupo, defs = [], {}, []
        for i in range(n.value):
            h = ctypes.c_void_p()
            if self._nv.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) != 0:
                continue
            nome = ctypes.create_string_buffer(96)
            self._nv.nvmlDeviceGetName(h, nome, 96)
            g = f"gpu.nv{i}"
            self._h.append((g, h))
            self.titulos_grupo[g] = nome.value.decode(errors="replace") or f"NVIDIA {i}"
            defs += [DefMetrica(f"{g}.uso", "Uso", g, "%", principal=True, grafico=True, escala_max=100),
                     DefMetrica(f"{g}.temp", "Temperatura", g, "°C", grafico=True),
                     DefMetrica(f"{g}.vram", "VRAM em uso", g, "GB", casas=1),
                     DefMetrica(f"{g}.vram_total", "VRAM total", g, "GB", casas=1),
                     DefMetrica(f"{g}.clock", "Clock", g, "MHz"),
                     DefMetrica(f"{g}.energia", "Consumo", g, "W", casas=0)]
        if not self._h:
            raise FonteIndisponivel("NVML não devolveu nenhuma placa utilizável")
        return defs

    def ler(self):
        nv, saida = self._nv, {}
        for g, h in self._h:
            u, m, t, clk, pw = _NvUtil(), _NvMem(), ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint()
            saida[f"{g}.uso"] = u.gpu if nv.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)) == 0 else None
            if nv.nvmlDeviceGetMemoryInfo(h, ctypes.byref(m)) == 0:
                saida[f"{g}.vram"], saida[f"{g}.vram_total"] = m.used / 2**30, m.total / 2**30
            saida[f"{g}.temp"] = t.value if nv.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t)) == 0 else None
            saida[f"{g}.clock"] = clk.value if nv.nvmlDeviceGetClockInfo(h, 0, ctypes.byref(clk)) == 0 else None
            saida[f"{g}.energia"] = (pw.value / 1000 if nv.nvmlDeviceGetPowerUsage(h, ctypes.byref(pw)) == 0
                                     else (None, "esta placa não informa consumo"))
        return saida

    def fechar(self):
        try:
            self._nv.nvmlShutdown()
        except Exception:
            pass


# ============================================== GPU de qualquer fabricante (contadores do Windows)
PDH_FMT_DOUBLE = 0x00000200
PDH_MORE_DATA = 0x800007D2


class _PdhValor(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]


class _PdhItem(ctypes.Structure):
    _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", _PdhValor)]


def _pdh_array(pdh, contador) -> dict[str, float]:
    tam, n = wintypes.DWORD(0), wintypes.DWORD(0)
    r = pdh.PdhGetFormattedCounterArrayW(contador, PDH_FMT_DOUBLE, ctypes.byref(tam), ctypes.byref(n), None)
    if r & 0xFFFFFFFF != PDH_MORE_DATA:
        return {}
    buf = (ctypes.c_byte * tam.value)()
    r = pdh.PdhGetFormattedCounterArrayW(contador, PDH_FMT_DOUBLE, ctypes.byref(tam), ctypes.byref(n), buf)
    if r != 0:
        return {}
    itens = ctypes.cast(buf, ctypes.POINTER(_PdhItem))
    return {itens[i].szName: itens[i].FmtValue.doubleValue for i in range(n.value) if itens[i].FmtValue.CStatus == 0}


def _luid(nome_instancia: str) -> str | None:
    m = re.search(r"luid_(0x[0-9a-f]+_0x[0-9a-f]+)", nome_instancia, re.I)
    return m.group(1).lower() if m else None


# ---- nomes dos adaptadores por LUID (D3DKMT, gdi32) — evita confundir uma placa com outra
class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _AdapterInfo(ctypes.Structure):
    _fields_ = [("hAdapter", ctypes.c_uint), ("AdapterLuid", _LUID), ("NumOfSources", wintypes.ULONG),
                ("bPrecisePresentRegionsPreferred", wintypes.BOOL)]


class _EnumAdapters2(ctypes.Structure):
    _fields_ = [("NumAdapters", wintypes.ULONG), ("pAdapters", ctypes.POINTER(_AdapterInfo))]


class _QueryAdapterInfo(ctypes.Structure):
    _fields_ = [("hAdapter", ctypes.c_uint), ("Type", ctypes.c_int), ("pPrivateDriverData", ctypes.c_void_p),
                ("PrivateDriverDataSize", ctypes.c_uint)]


class _AdapterRegistryInfo(ctypes.Structure):
    _fields_ = [("AdapterString", ctypes.c_wchar * 260), ("BiosString", ctypes.c_wchar * 260),
                ("DacType", ctypes.c_wchar * 260), ("ChipType", ctypes.c_wchar * 260)]


class _CloseAdapter(ctypes.Structure):
    _fields_ = [("hAdapter", ctypes.c_uint)]


def nomes_por_luid() -> dict[str, str]:
    gdi = ctypes.windll.gdi32
    e = _EnumAdapters2()
    if gdi.D3DKMTEnumAdapters2(ctypes.byref(e)) != 0 or e.NumAdapters == 0:
        return {}
    arr = (_AdapterInfo * e.NumAdapters)()
    e.pAdapters = arr
    if gdi.D3DKMTEnumAdapters2(ctypes.byref(e)) != 0:
        return {}
    saida = {}
    for i in range(e.NumAdapters):
        a = arr[i]
        info = _AdapterRegistryInfo()
        q = _QueryAdapterInfo(a.hAdapter, 8, ctypes.cast(ctypes.byref(info), ctypes.c_void_p), ctypes.sizeof(info))
        nome = info.AdapterString if gdi.D3DKMTQueryAdapterInfo(ctypes.byref(q)) == 0 else ""
        luid = f"0x{a.AdapterLuid.HighPart & 0xFFFFFFFF:08x}_0x{a.AdapterLuid.LowPart:08x}"
        saida[luid] = nome
        gdi.D3DKMTCloseAdapter(ctypes.byref(_CloseAdapter(a.hAdapter)))
    return saida


def gpus_para_monitorar(nomes_luid: dict, gpus_inventario: list, ignorar_nvidia: bool) -> dict:
    """Quais adaptadores do driver (LUID → nome) monitorar, para qualquer fabricante:

    • o inventário (WMI + código PCI) diz quem é VIRTUAL (Parsec, Basic Display...): fica de fora;
    • adaptador que o inventário não conhece (nome escrito diferente, inventário falhou):
      entra se o NOME não parecer virtual — melhor monitorar do que deixar uma GPU sem leitura;
    • a comparação de nomes ignora (TM), (R), maiúsculas e pontuação ('Radeon(TM)' == 'Radeon');
    • NVIDIA fica de fora quando a NVML já cobre (ignorar_nvidia)."""
    virtual = {hardware.nome_normalizado(g.nome): g.virtual for g in gpus_inventario}
    alvo = {}
    for luid, nome in nomes_luid.items():
        if ignorar_nvidia and "nvidia" in nome.lower():
            continue
        v = virtual.get(hardware.nome_normalizado(nome))
        if v is False or (v is None and not hardware.nome_parece_virtual(nome)):
            alvo[luid] = nome
    return alvo

class FonteGPUWindows(Fonte):
    """Uso e VRAM de QUALQUER GPU (AMD, Intel, NVIDIA) pelos contadores do Windows — os mesmos
    do Gerenciador de Tarefas. Por padrão cobre só as GPUs que a NVML não cobre."""
    id, nome = "gpu_windows", "GPU (contadores do Windows)"
    intervalo_base, intervalo_max = 2.0, 30.0

    def __init__(self, incluir_nvidia: bool = False):
        self.incluir_nvidia = incluir_nvidia

    def preparar(self):
        inv = hardware.inventario_ou_vazio()
        nomes = nomes_por_luid()
        ignorar_nv = not self.incluir_nvidia and os.path.exists(
            os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"))
        alvo = gpus_para_monitorar(nomes, inv.gpus, ignorar_nv)
        reais = inv.gpus_reais or [n for n in nomes.values() if not hardware.nome_parece_virtual(n)]
        if not alvo:
            motivo = ("todas as GPUs já são lidas pela fonte NVIDIA" if reais and ignorar_nv
                      else "nenhuma GPU física encontrada pelos contadores do Windows")
            raise FonteIndisponivel(motivo)
        self._pdh = ctypes.windll.pdh
        self._q = ctypes.c_void_p()
        if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._q)) != 0:
            raise FonteIndisponivel("contadores de desempenho do Windows indisponíveis")
        self._c_uso, self._c_mem = ctypes.c_void_p(), ctypes.c_void_p()
        r1 = self._pdh.PdhAddEnglishCounterW(self._q, r"\GPU Engine(*)\Utilization Percentage", 0,
                                             ctypes.byref(self._c_uso))
        r2 = self._pdh.PdhAddEnglishCounterW(self._q, r"\GPU Adapter Memory(*)\Dedicated Usage", 0,
                                             ctypes.byref(self._c_mem))
        if r1 != 0:
            raise FonteIndisponivel("contador de uso de GPU indisponível neste Windows")
        self._tem_mem = r2 == 0
        self._pdh.PdhCollectQueryData(self._q)
        self._alvo, self.titulos_grupo, defs = {}, {}, []
        for i, (luid, nome) in enumerate(sorted(alvo.items(), key=lambda x: x[1])):
            g = f"gpu.w{i}"
            self._alvo[luid] = g
            self.titulos_grupo[g] = nome
            defs += [DefMetrica(f"{g}.uso", "Uso", g, "%", principal=True, grafico=True, escala_max=100,
                                detalhe="Mesmo cálculo do Gerenciador de Tarefas (motor mais ocupado)"),
                     DefMetrica(f"{g}.vram", "Memória dedicada em uso", g, "GB", casas=2)]
        return defs

    def ler(self):
        if self._pdh.PdhCollectQueryData(self._q) != 0:
            raise RuntimeError("falha ao coletar contadores")
        uso = _pdh_array(self._pdh, self._c_uso)
        por_luid: dict[str, dict[str, float]] = {}
        for inst, v in uso.items():
            l = _luid(inst)
            m = re.search(r"engtype_(.+)$", inst)
            if l in self._alvo and m:
                tipos = por_luid.setdefault(l, {})
                tipos[m.group(1)] = tipos.get(m.group(1), 0.0) + v
        mem = {}
        if self._tem_mem:
            for inst, v in _pdh_array(self._pdh, self._c_mem).items():
                l = _luid(inst)
                if l in self._alvo:
                    mem[l] = mem.get(l, 0.0) + v
        saida = {}
        for l, g in self._alvo.items():
            tipos = por_luid.get(l)
            saida[f"{g}.uso"] = min(100.0, max(tipos.values())) if tipos else 0.0
            saida[f"{g}.vram"] = mem[l] / 2**30 if l in mem else (None, "contador de memória indisponível")
        return saida

    def fechar(self):
        try:
            self._pdh.PdhCloseQuery(self._q)
        except Exception:
            pass
