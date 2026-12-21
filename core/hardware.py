"""Inventário de hardware — reconhece a configuração automaticamente (SOMENTE LEITURA).

Coletado uma vez (em segundo plano) e guardado em cache; nada aqui roda em ciclo.
Cada parte é independente: se uma falhar (ex.: WMI indisponível), ela fica registrada em
`erros` e as outras continuam. Nunca inventamos valores: o que não foi lido fica None.

Fabricantes reconhecidos pelo código PCI (VEN_xxxx): NVIDIA 10DE · AMD 1002/1022 ·
Intel 8086 · Microsoft 1414 (adaptadores básicos/virtuais).
"""

import json
import re
import threading
import time
import winreg
from dataclasses import asdict, dataclass, field

import psutil

from core import registro
from core.sistema import powershell

VENDORS = {"10DE": "NVIDIA", "1002": "AMD", "1022": "AMD", "8086": "Intel", "1414": "Microsoft"}
_PALAVRAS_VIRTUAIS = ("parsec", "virtual", "basic display", "remote display", "hyper-v", "displaylink",
                      "indirect display", "spacedesk", "meta virtual", "vmware", "virtualbox", "citrix")


@dataclass
class CPU:
    nome: str | None = None
    fabricante: str | None = None          # "AMD", "Intel" ou outro texto lido
    nucleos: int | None = None
    threads: int | None = None
    mhz_nominal: int | None = None


@dataclass
class GPU:
    nome: str
    fabricante: str | None                 # NVIDIA / AMD / Intel / Microsoft / None
    virtual: bool                          # adaptador virtual/remoto (Parsec, Basic Display...)
    integrada: bool | None                 # None = não foi possível identificar
    pnp_id: str = ""
    driver_versao: str | None = None
    driver_data: str | None = None
    vram_bytes: int | None = None


@dataclass
class ModuloRAM:
    capacidade: int | None
    mhz_nominal: int | None
    mhz_configurado: int | None
    fabricante: str | None
    modelo: str | None
    slot: str | None


@dataclass
class Disco:
    numero: int | None
    nome: str | None
    tipo: str | None                       # SSD / HDD / None (não identificado)
    barramento: str | None                 # NVMe / SATA / USB / RAID / ...
    tamanho: int | None
    saude: str | None
    letras: list[str] = field(default_factory=list)


@dataclass
class AdaptadorRede:
    nome: str
    descricao: str | None
    velocidade_bps: int | None
    conectado: bool
    driver_versao: str | None = None


@dataclass
class Inventario:
    cpu: CPU
    gpus: list[GPU]
    ram_total: int | None
    ram_modulos: list[ModuloRAM]
    discos: list[Disco]
    rede: list[AdaptadorRede]
    coletado_em: float
    erros: dict[str, str] = field(default_factory=dict)

    @property
    def gpus_reais(self) -> list[GPU]:
        return [g for g in self.gpus if not g.virtual]

    def para_dict(self) -> dict:
        return asdict(self)


# =========================================================== classificação (pura)
def fabricante_por_pnp(pnp_id: str) -> str | None:
    m = re.search(r"VEN_([0-9A-F]{4})", pnp_id or "", re.I)
    return VENDORS.get(m.group(1).upper()) if m else None


def classificar_gpu(nome: str, pnp_id: str) -> tuple[str | None, bool, bool | None]:
    """(fabricante, virtual, integrada) a partir do nome e do PNPDeviceID.
    integrada=None quando não dá para afirmar com segurança."""
    n = (nome or "").lower()
    fab = fabricante_por_pnp(pnp_id)
    virtual = (fab is None and not pnp_id.upper().startswith("PCI\\")) or fab == "Microsoft" \
        or any(p in n for p in _PALAVRAS_VIRTUAIS)
    if virtual:
        return fab, True, None
    if fab == "NVIDIA":
        return fab, False, False
    if fab == "Intel":
        # Arc dedicadas têm número de modelo (A380, A770, B580...); "Arc Graphics" sozinho é integrada.
        return fab, False, not re.search(r"\barc\b.*\b[ab]\d{3}\b", n)
    if fab == "AMD":
        if re.search(r"\brx\b|radeon pro|radeon vii|\br9\b|\br7 \d{3}\b|firepro|instinct", n):
            return fab, False, False
        if re.search(r"radeon\(tm\) graphics|radeon graphics|vega \d+ graphics|radeon\(tm\) \d{3}m|\d{3}m graphics", n):
            return fab, False, True
        return fab, False, None
    return fab, False, None


def fabricante_cpu(vendor_id: str | None, nome: str | None) -> str | None:
    v = (vendor_id or "").lower()
    if "amd" in v or "authenticamd" in v:
        return "AMD"
    if "intel" in v or "genuineintel" in v:
        return "Intel"
    n = (nome or "").lower()
    if "amd" in n or "ryzen" in n:
        return "AMD"
    if "intel" in n:
        return "Intel"
    return vendor_id or None


# ================================================================== coleta
_SCRIPT = r"""
$r = [ordered]@{}
try { $r.gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object { [pscustomobject]@{
    nome = $_.Name; pnp = $_.PNPDeviceID; driver = $_.DriverVersion;
    data = if ($_.DriverDate) { $_.DriverDate.ToString('yyyy-MM-dd') } else { $null } } }) } catch { $r.erro_gpus = "$_" }
try { $r.ram = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { [pscustomobject]@{
    cap = [int64]$_.Capacity; nominal = $_.Speed; conf = $_.ConfiguredClockSpeed;
    fab = $_.Manufacturer; modelo = ("$($_.PartNumber)").Trim(); slot = $_.DeviceLocator } }) } catch { $r.erro_ram = "$_" }
try {
  $letras = @{}
  Get-Partition -ErrorAction Stop | Where-Object DriveLetter | ForEach-Object {
    $k = [string]$_.DiskNumber; if (-not $letras[$k]) { $letras[$k] = @() }; $letras[$k] += [string]$_.DriveLetter }
  $r.discos = @(Get-PhysicalDisk -ErrorAction Stop | ForEach-Object { [pscustomobject]@{
    numero = [int]$_.DeviceId; nome = $_.FriendlyName; tipo = [string]$_.MediaType; bus = [string]$_.BusType;
    tam = [int64]$_.Size; saude = [string]$_.HealthStatus; letras = @($letras[[string]$_.DeviceId]) } }) } catch { $r.erro_discos = "$_" }
try { $r.rede = @(Get-NetAdapter -Physical -ErrorAction Stop | ForEach-Object { [pscustomobject]@{
    nome = $_.Name; desc = $_.InterfaceDescription; bps = [int64]$_.Speed; status = [string]$_.Status;
    driver = $_.DriverVersionString } }) } catch { $r.erro_rede = "$_" }
$r | ConvertTo-Json -Depth 4 -Compress
"""


def _vram_por_registro() -> dict[str, int]:
    """{DriverDesc: bytes} da classe de vídeo (qwMemorySize é confiável acima de 4 GB)."""
    saida = {}
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                if not sub.isdigit():
                    continue
                desc = registro.ler("HKLM", f"{base}\\{sub}", "DriverDesc")
                for nome_valor in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                    v = registro.ler("HKLM", f"{base}\\{sub}", nome_valor)
                    if desc["existe"] and v["existe"]:
                        val = v["valor"]
                        if isinstance(val, str):           # REG_BINARY em hex
                            val = int.from_bytes(bytes.fromhex(val)[:8], "little")
                        if isinstance(val, int) and val > 0:
                            saida[desc["valor"]] = val
                            break
    except OSError:
        pass
    return saida


def _ler_cpu() -> CPU:
    cam = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    nome = registro.ler("HKLM", cam, "ProcessorNameString")["valor"]
    vendor = registro.ler("HKLM", cam, "VendorIdentifier")["valor"]
    mhz = registro.ler("HKLM", cam, "~MHz")["valor"]
    return CPU(nome=(nome or "").strip() or None, fabricante=fabricante_cpu(vendor, nome),
               nucleos=psutil.cpu_count(logical=False), threads=psutil.cpu_count(logical=True),
               mhz_nominal=mhz if isinstance(mhz, int) else None)


def montar(dados_ps: dict, cpu: CPU, vram: dict, ram_total: int | None, erros: dict) -> Inventario:
    """Monta o inventário a partir dos dados brutos (separado da coleta para ser testável
    com dados de qualquer fabricante)."""
    def lista(x):
        return x if isinstance(x, list) else ([x] if x else [])

    gpus = []
    for g in lista(dados_ps.get("gpus")):
        nome = g.get("nome") or "GPU sem nome"
        fab, virtual, integrada = classificar_gpu(nome, g.get("pnp") or "")
        gpus.append(GPU(nome, fab, virtual, integrada, g.get("pnp") or "", g.get("driver"), g.get("data"),
                        vram.get(nome)))
    modulos = [ModuloRAM(m.get("cap"), m.get("nominal"), m.get("conf"), (m.get("fab") or "").strip() or None,
                         m.get("modelo") or None, m.get("slot")) for m in lista(dados_ps.get("ram"))]
    tipos = {"SSD": "SSD", "HDD": "HDD"}
    discos = [Disco(d.get("numero"), d.get("nome"), tipos.get(d.get("tipo")), d.get("bus") or None,
                    d.get("tam"), d.get("saude") or None, [x for x in lista(d.get("letras")) if x])
              for d in lista(dados_ps.get("discos"))]
    rede = [AdaptadorRede(a.get("nome"), a.get("desc"), a.get("bps") or None,
                          (a.get("status") or "").lower() == "up", a.get("driver"))
            for a in lista(dados_ps.get("rede"))]
    for parte in ("gpus", "ram", "discos", "rede"):
        if dados_ps.get(f"erro_{parte}"):
            erros[parte] = str(dados_ps[f"erro_{parte}"])[:300]
    return Inventario(cpu, gpus, ram_total, modulos, discos, rede, time.time(), erros)


def coletar() -> Inventario:
    erros: dict[str, str] = {}
    try:
        cpu = _ler_cpu()
    except Exception as e:
        cpu, erros["cpu"] = CPU(), str(e)
    try:
        ram_total = psutil.virtual_memory().total
    except Exception as e:
        ram_total, erros["ram_total"] = None, str(e)
    dados = {}
    s = powershell(_SCRIPT, timeout=60)
    if s.ok and s.out.strip():
        try:
            dados = json.loads(s.out)
        except ValueError as e:
            erros["wmi"] = f"resposta inválida: {e}"
    else:
        erros["wmi"] = (s.texto() or "sem resposta")[:300]
    return montar(dados, cpu, _vram_por_registro(), ram_total, erros)


_lock = threading.Lock()
_cache: Inventario | None = None


def inventario(recarregar: bool = False) -> Inventario:
    """Inventário em cache (a primeira chamada coleta; ~1–2 s, faça em segundo plano)."""
    global _cache
    with _lock:
        if _cache is None or recarregar:
            _cache = coletar()
        return _cache


def inventario_ou_vazio() -> Inventario:
    """Para as fontes do monitor: o inventário só dá NOMES bonitos. Se ele falhar, as fontes
    seguem com os nomes do psutil/Windows em vez de ficarem sem leitura."""
    try:
        return inventario()
    except Exception as e:
        return Inventario(CPU(), [], None, [], [], [], time.time(), {"inventario": str(e)})


def nome_parece_virtual(nome: str | None) -> bool:
    """Adaptador de vídeo virtual/remoto só pelo nome (quando não há PNPDeviceID)."""
    n = (nome or "").lower()
    return any(p in n for p in _PALAVRAS_VIRTUAIS) or "microsoft" in n


def nome_normalizado(nome: str | None) -> str:
    """Compara nomes de hardware vindos de fontes diferentes (WMI x driver): ignora (TM), (R),
    maiúsculas, espaços e pontuação. Ex.: 'AMD Radeon(TM) Graphics' == 'AMD Radeon Graphics'."""
    return re.sub(r"\((tm|r)\)|™|®|[^a-z0-9]", "", (nome or "").lower())
