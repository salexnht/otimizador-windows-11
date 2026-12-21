"""Coletas SOB DEMANDA das abas detalhadas (CPU, GPU, RAM, Armazenamento, Rede).

Nada aqui roda em ciclo: cada função é chamada numa thread quando a aba precisa,
algumas com custo conhecido (ex.: lista de processos ~0,5 s). Somente leitura.
Quando algo não pode ser lido, o resultado diz isso — nunca inventa um valor.
"""

import json
import re
import threading
import time
from dataclasses import dataclass, field

import psutil

from core.sistema import executar, powershell

# ---------------------------------------------------------------- cache
# Consultas caras ao Windows (PowerShell ~1–1,5 s) são compartilhadas entre o motor de diagnóstico e
# as abas: quem pedir dentro do prazo recebe a mesma leitura, sem consultar de novo.
_cache: dict = {}
_cache_lock = threading.Lock()
TTL_DISCOS_S = 600          # saúde/contadores mudam devagar
TTL_EVENTOS_S = 3600        # o otimizador de unidades roda no máximo 1x por dia


def _em_cache(chave: str, ttl: float, fn, forcar: bool = False):
    agora = time.monotonic()
    with _cache_lock:
        item = _cache.get(chave)
        if item and not forcar and agora - item[0] < ttl:
            return item[1]
    valor = fn()
    with _cache_lock:
        _cache[chave] = (time.monotonic(), valor)
    return valor


def _descartar(chave: str):
    with _cache_lock:
        _cache.pop(chave, None)


def limpar_cache():
    """Botão 'Verificar agora': a próxima leitura consulta o Windows de novo."""
    with _cache_lock:
        _cache.clear()

# ============================================================== processos
# Processos do próprio Windows que costumam ter picos legítimos (citados com contexto).
CONHECIDOS = {
    "msmpeng.exe": "antivírus do Windows (Defender) verificando arquivos",
    "searchindexer.exe": "indexação da busca do Windows",
    "tiworker.exe": "Windows Update instalando componentes",
    "trustedinstaller.exe": "Windows Update/instalação de componentes",
    "mousocoreworker.exe": "Windows Update verificando atualizações",
    "compattelrunner.exe": "telemetria de compatibilidade do Windows",
    "memcompression": "compressão de memória do Windows",
    "system": "núcleo do Windows (drivers e E/S)",
    "dwm.exe": "gerenciador de janelas do Windows",
}


@dataclass
class Processo:
    pid: int
    nome: str
    cpu_pct_total: float = 0.0       # % da CPU inteira
    ram_mb: float = 0.0
    caminho: str | None = None
    contexto: str | None = None


def processos(n: int = 8, por: str = "cpu", amostra_s: float = 0.5) -> list[Processo]:
    """Maiores consumidores (por 'cpu' ou 'memoria'). Custa ~amostra_s + ~0,2 s."""
    procs = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            if por == "cpu":
                p.cpu_percent(None)
            procs.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if por == "cpu":
        time.sleep(amostra_s)
    ncpu = psutil.cpu_count() or 1
    saida = []
    for p in procs:
        try:
            nome = p.info["name"] or "?"
            if nome == "System Idle Process":
                continue
            mi = p.info["memory_info"]
            cpu = p.cpu_percent(None) / ncpu if por == "cpu" else 0.0
            saida.append(Processo(p.pid, nome, cpu, (mi.rss / 2**20) if mi else 0.0,
                                  contexto=CONHECIDOS.get(nome.lower())))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    chave = (lambda x: -x.cpu_pct_total) if por == "cpu" else (lambda x: -x.ram_mb)
    top = sorted(saida, key=chave)[:n]
    for x in top:                            # caminho só para os poucos que serão mostrados
        try:
            x.caminho = psutil.Process(x.pid).exe()
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            x.caminho = None
    return top


# ==================================================================== RAM
@dataclass
class AnaliseModulo:
    slot: str | None
    capacidade_gb: float | None
    mhz_configurado: int | None
    mhz_nominal: int | None
    mhz_do_modelo: int | None          # extraído do código do modelo, quando possível
    observacao: str | None


def _mhz_do_modelo(modelo: str | None) -> int | None:
    """Velocidade anunciada no código do módulo, quando o fabricante a inclui (ex.: KF3200C16 → 3200)."""
    m = re.search(r"(?<!\d)(2133|2400|2666|2933|3000|3200|3466|3600|3733|3800|4000|4266|4400|4800|5200|5600|"
                  r"6000|6200|6400|6800|7200|7600|8000)(?!\d)", modelo or "")
    return int(m.group(1)) if m else None


def analisar_modulos(modulos) -> list[AnaliseModulo]:
    """Compara a velocidade configurada com a nominal. Só aponta POSSIBILIDADES (o Windows
    nem sempre informa a velocidade de XMP/EXPO como 'nominal')."""
    saida = []
    for m in modulos:
        conf, nom, mod = m.mhz_configurado, m.mhz_nominal, _mhz_do_modelo(m.modelo)
        referencia = max([x for x in (nom, mod) if x] or [0]) or None
        obs = None
        if conf and referencia and conf < referencia * 0.97:
            obs = (f"Rodando a {conf} MT/s, abaixo dos {referencia} MT/s do módulo. Possível perfil "
                   "XMP/EXPO desligado na BIOS — confira antes de concluir (alguns sistemas limitam de propósito).")
        elif conf and referencia:
            obs = "Velocidade configurada compatível com a do módulo."
        saida.append(AnaliseModulo(m.slot, (m.capacidade or 0) / 2**30 or None, conf, nom, mod, obs))
    return saida


# =========================================================== armazenamento
@dataclass
class SaudeDisco:
    numero: int | None
    temperatura_c: float | None = None
    desgaste_pct: float | None = None          # % de vida útil já usada (SSD)
    horas_ligado: int | None = None
    erros_leitura: int | None = None           # NÃO corrigidos (os corrigidos são normais)
    erros_escrita: int | None = None
    motivo: str | None = None                  # por que algo não pôde ser lido


@dataclass
class EstadoDisco:
    """Tudo o que o Windows informa de um disco físico (somente leitura)."""
    numero: int | None
    nome: str | None = None
    id_unico: str | None = None                # UniqueId (identifica o disco mesmo se a letra mudar)
    serial: str | None = None
    midia: str | None = None                   # SSD / HDD / Unspecified / SCM
    barramento: str | None = None              # NVMe / SATA / USB / RAID...
    saude: str | None = None                   # Healthy / Warning / Unhealthy / Unknown (informado pelo Windows)
    status_operacional: list[str] = field(default_factory=list)   # ex.: ["OK"], ["Predictive Failure"]
    temperatura_c: float | None = None
    desgaste_pct: float | None = None          # contador: 100 = limite estimado de desgaste (documentado)
    horas_ligado: int | None = None
    erros_nc_leitura: int | None = None        # erros NÃO corrigidos
    erros_nc_escrita: int | None = None
    contadores_disponiveis: bool = False
    motivo_contadores: str | None = None


_SAUDE_NUM = {0: "Healthy", 1: "Warning", 2: "Unhealthy", 5: "Unknown"}


def _texto_saude(v) -> str | None:
    if isinstance(v, int):
        return _SAUDE_NUM.get(v, "Unknown")
    return str(v) if v not in (None, "") else None


def estado_discos(forcar: bool = False) -> tuple[list[EstadoDisco], str | None]:
    """Saúde e contadores de todos os discos numa só chamada (em cache por TTL_DISCOS_S). A saúde
    funciona sem administrador; os contadores (desgaste, erros, temperatura) exigem administrador."""
    discos, erro = _em_cache("discos", TTL_DISCOS_S, _ler_discos, forcar)
    if erro:                                  # erro não fica em cache: a próxima chamada tenta de novo
        _descartar("discos")
    return list(discos), erro


def _ler_discos() -> tuple[list[EstadoDisco], str | None]:
    s = powershell(
        "Get-PhysicalDisk | ForEach-Object { $d = $_; $r = $null; $e = $null; "
        "try { $r = $d | Get-StorageReliabilityCounter -ErrorAction Stop } catch { $e = $_.Exception.Message }; "
        "[pscustomobject]@{ numero = [int]$d.DeviceId; nome = $d.FriendlyName; uid = $d.UniqueId; "
        "serial = $d.SerialNumber; midia = [string]$d.MediaType; bus = [string]$d.BusType; "
        "saude = [string]$d.HealthStatus; op = @($d.OperationalStatus | ForEach-Object { [string]$_ }); "
        "temp = $r.Temperature; desgaste = $r.Wear; horas = $r.PowerOnHours; "
        "elnc = $r.ReadErrorsUncorrected; eenc = $r.WriteErrorsUncorrected; erro = $e } } "
        "| ConvertTo-Json -Compress -Depth 3", timeout=60)
    if not s.ok or not s.out.strip():
        return [], (s.texto() or "sem resposta")[:200]
    try:
        dados = json.loads(s.out)
    except ValueError as e:
        return [], f"resposta inválida: {e}"
    saida = []
    for d in (dados if isinstance(dados, list) else [dados]):
        cont = [d.get(k) for k in ("temp", "desgaste", "horas", "elnc", "eenc")]
        tem = any(v is not None for v in cont)
        op = d.get("op") or []
        saida.append(EstadoDisco(
            d.get("numero"), d.get("nome"), (d.get("uid") or "").strip() or None,
            (d.get("serial") or "").strip(" .") or None, d.get("midia") or None, d.get("bus") or None,
            _texto_saude(d.get("saude")), [str(x) for x in (op if isinstance(op, list) else [op])],
            d.get("temp") or None, d.get("desgaste"), d.get("horas"), d.get("elnc"), d.get("eenc"), tem,
            None if tem else ("o Windows não informou os contadores (requer administrador ou o disco não suporta)"
                              + (f": {d['erro']}" if d.get("erro") else ""))))
    return saida, None


def saude_discos() -> tuple[list[SaudeDisco], str | None]:
    """Contadores para a aba Armazenamento (mesma coleta de estado_discos)."""
    discos, erro = estado_discos()
    return [SaudeDisco(d.numero, d.temperatura_c, d.desgaste_pct, d.horas_ligado, d.erros_nc_leitura,
                       d.erros_nc_escrita, d.motivo_contadores) for d in discos], erro


def trim_por_sistema() -> tuple[dict, str]:
    """{"NTFS": True/False/None, "ReFS": ...} — True = TRIM habilitado no Windows.
    Valor não definido = padrão do Windows (habilitado). None = não foi possível ler."""
    s = executar(["fsutil", "behavior", "query", "DisableDeleteNotify"])
    saida = {}
    for fs in ("NTFS", "ReFS"):
        m = re.search(rf"{fs}\s+DisableDeleteNotify\s*=\s*(\d)", s.out)
        if m:
            saida[fs] = m.group(1) == "0"
        elif re.search(rf"{fs}\s+DisableDeleteNotify", s.out):
            saida[fs] = True                       # não definido = padrão (habilitado)
        else:
            saida[fs] = None
    return saida, "" if any(v is not None for v in saida.values()) else (s.texto() or "não foi possível consultar")[:160]


def trim_ativo() -> tuple[bool | None, str]:
    por_fs, msg = trim_por_sistema()
    return por_fs.get("NTFS"), msg


def eventos_otimizacao(dias: int = 35, forcar: bool = False) -> dict:
    """Registros do 'Otimizador de unidades' do Windows (retrim/desfragmentação), só leitura, em cache.
    {"eventos": [{t, id, op, vol, cod, bin}], "tarefa": "Ready"/"Disabled"/None, "erro": str|None}.
    O nome da operação vem TRADUZIDO; a classificação fica em core.inteligencia.fatos."""
    d = _em_cache(f"otimizacao{dias}", TTL_EVENTOS_S, lambda: _ler_eventos_otimizacao(dias), forcar)
    if d.get("erro"):
        _descartar(f"otimizacao{dias}")
    return d


def _ler_eventos_otimizacao(dias: int) -> dict:
    s = powershell(
        "$r = @{ eventos = @(); tarefa = $null; erro = $null }; "
        "try { $r.tarefa = [string](Get-ScheduledTask -TaskPath '\\Microsoft\\Windows\\Defrag\\' "
        "-TaskName ScheduledDefrag -ErrorAction Stop).State } catch { } "
        f"try {{ $r.eventos = @(Get-WinEvent -FilterHashtable @{{LogName='Application'; "
        f"ProviderName='Microsoft-Windows-Defrag'; Id=258,264; StartTime=(Get-Date).AddDays(-{int(dias)})}} "
        "-ErrorAction Stop | ForEach-Object { $x = [xml]$_.ToXml(); [pscustomobject]@{ "
        "t = ([DateTimeOffset]$_.TimeCreated).ToUnixTimeSeconds(); id = $_.Id; "
        "op = [string]$_.Properties[0].Value; vol = [string]$_.Properties[1].Value; "
        "cod = $(if ($_.Properties.Count -gt 2) { [string]$_.Properties[2].Value } else { '' }); "
        "bin = [string]$x.Event.EventData.Binary } }) } "
        "catch { if ($_.FullyQualifiedErrorId -notmatch 'NoMatchingEventsFound') { $r.erro = $_.Exception.Message } } "
        "$r | ConvertTo-Json -Compress -Depth 4", timeout=60)
    if not s.ok or not s.out.strip():
        return {"eventos": [], "tarefa": None, "erro": (s.texto() or "sem resposta")[:200]}
    try:
        d = json.loads(s.out)
    except ValueError as e:
        return {"eventos": [], "tarefa": None, "erro": f"resposta inválida: {e}"}
    ev = d.get("eventos") or []
    d["eventos"] = ev if isinstance(ev, list) else [ev]
    return d

@dataclass
class Volume:
    letra: str
    total: int
    livre: int
    sistema_arquivos: str | None


def volumes() -> list[Volume]:
    saida = []
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        saida.append(Volume(p.device.rstrip("\\"), u.total, u.free, p.fstype))
    return saida


# =================================================================== rede
@dataclass
class ConfigRede:
    gateways: list[str] = field(default_factory=list)
    dns: list[str] = field(default_factory=list)
    erro: str | None = None


def config_rede() -> ConfigRede:
    s = powershell(
        "$g = @(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric "
        "| Select-Object -ExpandProperty NextHop -Unique); "
        "$d = @(Get-DnsClientServerAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        "Where-Object { $_.ServerAddresses } | ForEach-Object { $_.ServerAddresses } | Select-Object -Unique); "
        "[pscustomobject]@{ gw = $g; dns = $d } | ConvertTo-Json -Compress", timeout=30)
    if not s.ok or not s.out.strip():
        return ConfigRede(erro=(s.texto() or "sem resposta")[:200])
    try:
        d = json.loads(s.out)
    except ValueError as e:
        return ConfigRede(erro=str(e))

    def lista(x):
        return [i for i in (x if isinstance(x, list) else [x]) if i and i != "0.0.0.0"]
    return ConfigRede(lista(d.get("gw")), lista(d.get("dns")))


@dataclass
class ResultadoPing:
    destino: str
    enviados: int
    recebidos: int
    tempos_ms: list[float]
    erro: str | None = None

    @property
    def perda_pct(self) -> float:
        return (1 - self.recebidos / self.enviados) * 100 if self.enviados else 100.0

    @property
    def media_ms(self) -> float | None:
        return sum(self.tempos_ms) / len(self.tempos_ms) if self.tempos_ms else None

    @property
    def jitter_ms(self) -> float | None:
        """Variação média entre respostas consecutivas (RFC 3550, simplificado)."""
        t = self.tempos_ms
        return sum(abs(a - b) for a, b in zip(t, t[1:])) / (len(t) - 1) if len(t) > 1 else None


def interpretar_ping(saida: str, enviados: int) -> tuple[int, list[float]]:
    """Extrai os tempos da saída do ping.exe (português ou inglês)."""
    tempos = [float(x.replace(",", ".")) for x in re.findall(r"(?:tempo|time)[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", saida, re.I)]
    return len(tempos), tempos


def testar_latencia(destino: str, n: int = 20, timeout_ms: int = 1000) -> ResultadoPing:
    """Teste de rede SOB DEMANDA (envia n pings ICMP ao destino). Não altera nada."""
    s = executar(["ping", "-n", str(n), "-w", str(timeout_ms), destino], timeout=n * (timeout_ms / 1000 + 1) + 10)
    if s.rc not in (0, 1) and not s.out:
        return ResultadoPing(destino, n, 0, [], (s.texto() or "falhou")[:160])
    recebidos, tempos = interpretar_ping(s.out, n)
    return ResultadoPing(destino, n, recebidos, tempos)


def site_driver(fabricante: str | None) -> str | None:
    return {"NVIDIA": "https://www.nvidia.com/pt-br/drivers/",
            "AMD": "https://www.amd.com/pt/support/download/drivers.html",
            "Intel": "https://www.intel.com.br/content/www/br/pt/download-center/home.html"}.get(fabricante or "")
