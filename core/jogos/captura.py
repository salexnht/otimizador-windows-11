"""UMA captura de FPS com o PresentMon, sob demanda (nunca automática).

    capturar(pid, duracao=60, monitor=monitor_padrao()) -> dict com situação, números e avisos

Garantias (docs/etapa5a_plano.md, seções 2 e 3):
• uma captura por vez; exige administrador (sem ele: indisponível, com o motivo; nada é alterado);
• SHA-256 do PresentMon conferido de novo imediatamente antes (presentmon.preparar_para_captura);
• sessão ETW com nome próprio (SESSAO); "--stop_existing_session" encerra só uma sessão COM ESSE NOME
  que tenha sobrado de uma queda — nunca as de outras ferramentas (CapFrameX, FrameView...);
• o PresentMon roda sem janela, dentro de um Job Object do Windows com "matar ao fechar": se o otimizador
  fechar ou travar, o PresentMon morre junto;
• vigia: passou de duração + TOLERANCIA_VIGIA_S → encerra o processo; resultado parcial ou falha, nada inventado;
• durante a captura o monitor do app fica assinado (lê CPU, GPU, disco, memória mesmo com a janela
  minimizada); só durante a captura;
• custo de recursos do PresentMon e do próprio app medido em toda captura (seção 4A do plano);
• resultado guardado no jogos.db; se o banco falhar, o resultado volta assim mesmo, com aviso.

Diferença registrada em relação ao plano: sem "--v2_metrics". O README da 2.6.0 documenta os nomes de
coluna do formato PADRÃO (MsBetweenPresents, MsCPUBusy, MsGPUBusy, DisplayedTime...); o formato de
"--v2_metrics" (o da 2.3.0) usa outros nomes e não tem cabeçalho exato publicado. O leitor aceita os dois.

Alinhamento de tempo: o tempo do CSV conta desde o início da gravação do PresentMon, e o do monitor
desde o início do processo. A diferença (o tempo de partida da sessão ETW) é pequena mas não medida:
a correlação travada × monitor usa uma janela de ±JANELA_CORRELACAO_S e é só OBSERVAÇÃO.
"""

import ctypes
import os
import re
import statistics
import subprocess
import threading
import time
from ctypes import wintypes
from datetime import datetime

import psutil

from core import contexto, logger
from core.jogos import csv_pm, estatisticas, presentmon
from core.jogos import registro as reg_jogos

SESSAO = "OtimizadorW11"
DURACOES = (30, 60, 120)
DURACAO_PADRAO = 60
TOLERANCIA_VIGIA_S = 15
ESPERA_ENCERRAR_S = 5
INTERVALO_CUSTO_S = 1.0
JANELA_CORRELACAO_S = 1.5
MAX_TRAVADAS_CORRELACIONADAS = 50
FRACAO_COMPLETA = 0.9            # duração real ≥ 90% da pedida → completa
PASTA_EXECUCAO = os.path.join("jogos", "execucao")
CHAVE_MONITOR = "captura_jogos"
CREATE_NO_WINDOW = 0x08000000
# Não documentado no README: o PresentMon avisa no console quando perde eventos. Procuramos as palavras
# (heurística). Se aparecer, o resultado fica marcado "dados incompletos".
_RE_PERDIDOS = re.compile(r"\b(lost|missed|dropped)\b[^\n]*\bevents?\b|\bevents?\b[^\n]*\b(lost|missed)\b", re.I)

_lock_captura = threading.Lock()


class CapturaEmAndamento(Exception):
    pass


# ===================================================================== Job Object
class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                                                   "OtherOperationCount", "ReadTransferCount",
                                                   "WriteTransferCount", "OtherTransferCount")]


class _BASIC_LIMIT(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class _EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BASIC_LIMIT), ("IoInfo", _IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JobObjectExtendedLimitInformation = 9


class Job:
    """Job Object com 'matar ao fechar'. Fechar o handle (ou o otimizador morrer) mata o processo."""

    def __init__(self):
        k = ctypes.windll.kernel32
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k = k
        self.h = k.CreateJobObjectW(None, None)
        if not self.h:
            raise ctypes.WinError()
        info = _EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(self.h, _JobObjectExtendedLimitInformation, ctypes.byref(info),
                                         ctypes.sizeof(info)):
            err = ctypes.WinError()
            self.fechar()
            raise err

    def incluir(self, proc: subprocess.Popen):
        if not self._k.AssignProcessToJobObject(self.h, wintypes.HANDLE(int(proc._handle))):
            raise ctypes.WinError()

    def fechar(self):
        if self.h:
            self._k.CloseHandle(self.h)
            self.h = None


# ===================================================================== escolha do jogo
def uso_gpu_por_processo(amostra_s: float = 1.0) -> dict[int, float]:
    """{pid: % de GPU} pelos contadores do Windows (os do Gerenciador de Tarefas): por processo, o motor
    mais ocupado (soma das instâncias do mesmo tipo de motor). Só leitura."""
    from core.fontes_gpu import _pdh_array
    pdh = ctypes.windll.pdh
    q, cont = ctypes.c_void_p(), ctypes.c_void_p()
    if pdh.PdhOpenQueryW(None, 0, ctypes.byref(q)) != 0:
        raise OSError("contadores de desempenho do Windows indisponíveis")
    try:
        if pdh.PdhAddEnglishCounterW(q, r"\GPU Engine(*)\Utilization Percentage", 0, ctypes.byref(cont)) != 0:
            raise OSError("contador de uso de GPU indisponível neste Windows")
        pdh.PdhCollectQueryData(q)
        time.sleep(amostra_s)
        if pdh.PdhCollectQueryData(q) != 0:
            raise OSError("falha ao coletar contadores de GPU")
        por_pid: dict[int, dict[str, float]] = {}
        for inst, v in _pdh_array(pdh, cont).items():
            m = re.search(r"pid_(\d+)_.*engtype_(.+)$", inst, re.I)
            if m:
                tipos = por_pid.setdefault(int(m.group(1)), {})
                tipos[m.group(2)] = tipos.get(m.group(2), 0.0) + v
        return {pid: min(100.0, max(t.values())) for pid, t in por_pid.items() if t}
    finally:
        pdh.PdhCloseQuery(q)


def listar_processos(mostrar_todos: bool = False, amostra_s: float = 1.0) -> dict:
    """Processos que estão usando a GPU (candidatos a jogo); com mostrar_todos, os demais também."""
    aviso = ""
    try:
        gpu = uso_gpu_por_processo(amostra_s)
    except OSError as e:
        gpu, aviso = {}, f"uso de GPU por processo indisponível: {e}"
    proprio = os.getpid()
    lista = []
    for p in psutil.process_iter(["pid", "name", "exe"]):
        pid = p.info["pid"]
        if pid in (0, 4, proprio):
            continue
        uso = gpu.get(pid)
        if not mostrar_todos and not uso:
            continue
        lista.append({"pid": pid, "nome": p.info["name"] or f"pid {pid}", "exe": p.info.get("exe"),
                      "gpu_pct": round(uso, 1) if uso is not None else None})
    lista.sort(key=lambda x: (-(x["gpu_pct"] or 0), (x["nome"] or "").lower()))
    return {"processos": lista, "aviso": aviso}


# ===================================================================== custo de recursos
class _Custo:
    """Amostras de CPU/RAM/escrita do PresentMon e do próprio app durante a captura."""

    def __init__(self, pid_pm: int):
        self._n = psutil.cpu_count() or 1
        self.proc = {}
        for nome, pid in (("presentmon", pid_pm), ("otimizador", os.getpid())):
            try:
                p = psutil.Process(pid)
                p.cpu_percent(None)
                self.proc[nome] = {"p": p, "cpu": [], "ram": [], "io0": self._io(p), "io1": None}
            except (psutil.Error, OSError):
                pass

    @staticmethod
    def _io(p):
        try:
            return p.io_counters().write_bytes
        except (psutil.Error, OSError, AttributeError):
            return None

    def amostrar(self):
        for d in self.proc.values():
            try:
                d["cpu"].append(d["p"].cpu_percent(None) / self._n)
                d["ram"].append(d["p"].memory_info().rss / 2**20)
                d["io1"] = self._io(d["p"]) or d["io1"]
            except (psutil.Error, OSError):
                pass

    def resumo(self) -> dict:
        saida = {}
        for nome, d in self.proc.items():
            cpu = sorted(d["cpu"])
            escrita = (d["io1"] - d["io0"]) / 2**20 if d["io1"] is not None and d["io0"] is not None else None
            saida[nome] = {
                "amostras": len(cpu),
                "cpu_media_pct": round(statistics.fmean(cpu), 2) if cpu else None,
                "cpu_p95_pct": round(estatisticas.percentil(cpu, 0.95), 2) if cpu else None,
                "cpu_pico_pct": round(cpu[-1], 2) if cpu else None,
                "ram_pico_mb": round(max(d["ram"]), 1) if d["ram"] else None,
                "escrita_mb": round(escrita, 2) if escrita is not None else None,
            }
        saida["definicao"] = "CPU em % do total do PC (todos os núcleos), amostrada a cada segundo"
        return saida


# ===================================================================== monitor
def _metricas_monitor(monitor) -> list[str]:
    ids = []
    for d in monitor.definicoes():
        i = d.id
        if i in ("cpu.uso", "ram.uso") or (i.startswith("gpu.") and i.endswith(".uso")) or \
                (i.startswith("disco.") and i.endswith(".ativo")):
            ids.append(i)
    return ids


def _series_monitor(monitor, t0: float, t1: float) -> dict:
    """{id: [(segundos desde o início, valor)]} do intervalo da captura."""
    saida = {}
    for i in _metricas_monitor(monitor):
        pts = [(round(t - t0, 2), v) for t, v in monitor.serie(i) if t0 <= t <= t1 + 0.5]
        if pts:
            saida[i] = pts
    return saida


def correlacionar(travadas: list[dict], series: dict, janela_s: float = JANELA_CORRELACAO_S) -> list[dict]:
    """Em cada travada, o que o monitor registrava mais perto daquele instante. OBSERVAÇÃO, nunca causa."""
    obs = []
    for tr in travadas[:MAX_TRAVADAS_CORRELACIONADAS]:
        vals = {}
        for i, pts in series.items():
            perto = [(abs(t - tr["t_s"]), v) for t, v in pts if abs(t - tr["t_s"]) <= janela_s]
            if perto:
                vals[i] = round(min(perto)[1], 1)
        obs.append({"t_s": tr["t_s"], "ms": tr["ms"], "monitor": vals, "nivel": "observação"})
    return obs


# ===================================================================== a captura
def _driver_gpu() -> str | None:
    try:
        from core import hardware
        g = next(iter(hardware.inventario_ou_vazio().gpus_reais), None)
        return getattr(g, "driver_versao", None) if g else None
    except Exception:
        return None


def _nome_arquivo(nome: str, pid: int) -> str:
    seguro = re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.splitext(nome or "jogo")[0])[:40] or "jogo"
    return f"{datetime.now():%Y%m%d-%H%M%S}_{seguro}_{pid}.csv"


def _ler_texto(caminho: str) -> str:
    try:
        with open(caminho, "rb") as f:
            return f.read(256 * 1024).decode("utf-8", errors="replace")
    except OSError:
        return ""


def _apagar(caminho: str):
    try:
        if caminho and os.path.exists(caminho):
            os.remove(caminho)
    except OSError:
        pass


def capturar(pid: int, duracao: float = DURACAO_PADRAO, monitor=None, pronto: presentmon.Pronto | None = None,
             admin=None, db: reg_jogos.JogosDB | None = None, cancelar: threading.Event | None = None,
             progresso=None, tolerancia_vigia: float = TOLERANCIA_VIGIA_S,
             intervalo_custo: float = INTERVALO_CUSTO_S, comparavel: bool = False) -> dict:
    """Mede o processo `pid` por `duracao` segundos. Nunca lança por falha de captura: devolve
    {"situacao": "falhou", "motivo": ...}. Lança CapturaEmAndamento se já houver outra."""
    if not _lock_captura.acquire(blocking=False):
        raise CapturaEmAndamento("já há uma captura em andamento")
    try:
        return _capturar(pid, duracao, monitor, pronto, admin, db, cancelar, progresso, tolerancia_vigia,
                         intervalo_custo, comparavel)
    finally:
        _lock_captura.release()


def _capturar(pid, duracao, monitor, pronto, admin, db, cancelar, progresso, tolerancia_vigia, intervalo_custo,
              comparavel=False):
    inicio_parede = time.time()
    r = {"t": inicio_parede, "pid": pid, "duracao_pedida": float(duracao), "duracao_real": None,
         "situacao": "falhou", "motivo": "", "avisos": [], "resultado": None, "custo": None, "monitor": None,
         "jogo": None, "executavel": None, "pm_versao": None, "pm_sha256": None, "pm_validado": None,
         "driver_gpu": None, "arquivo_bruto": None, "bruto_bytes": None, "preservada": False,
         "simulacao": contexto.simular(), "id": None, "guardada": False}

    def fim(situacao, motivo=""):
        r["situacao"], r["motivo"] = situacao, motivo
        return _concluir(r, db)

    # ---- pré-condições (nada roda se alguma falhar)
    if admin is None:
        from core.admin import eh_admin
        admin = eh_admin
    if not (admin() if callable(admin) else admin):
        return fim("falhou", "captura indisponível: o otimizador não está rodando como administrador "
                             "(o PresentMon precisa disso para ler os eventos do Windows). Nada foi alterado.")
    try:
        alvo = psutil.Process(pid)
        r["jogo"] = alvo.name()
        criado = alvo.create_time()
        try:
            r["executavel"] = alvo.exe()
        except (psutil.Error, OSError):
            r["executavel"] = r["jogo"]
    except (psutil.Error, OSError):
        return fim("falhou", f"o processo {pid} não está mais rodando")
    try:
        pronto = pronto or presentmon.preparar_para_captura()
    except presentmon.PresentMonIndisponivel as e:
        return fim("falhou", f"PresentMon indisponível: {e}")
    r["pm_versao"], r["pm_sha256"], r["pm_validado"] = pronto.versao, pronto.sha256, pronto.validado
    r["avisos"] += pronto.avisos
    r["driver_gpu"] = _driver_gpu()

    pasta_exec = os.path.join(contexto.pasta_dados(), PASTA_EXECUCAO)
    os.makedirs(pasta_exec, exist_ok=True)
    nome = _nome_arquivo(r["jogo"], pid)
    destino_csv = os.path.join(pasta_exec if contexto.simular() else reg_jogos.pasta_brutos(), nome)
    saida_out = os.path.join(pasta_exec, nome + ".stdout.txt")
    saida_err = os.path.join(pasta_exec, nome + ".stderr.txt")
    cmd = list(pronto.comando) + [
        "--process_id", str(pid), "--output_file", destino_csv, "--timed", str(int(round(duracao))),
        "--terminate_after_timed", "--terminate_on_proc_exit", "--session_name", SESSAO,
        "--stop_existing_session", "--no_console_stats"]

    # ---- execução
    if monitor is not None:
        monitor.assinar(CHAVE_MONITOR)
    t0_mono = time.monotonic()
    job, vigia, cancelada, rc = None, False, False, None
    custo = None
    try:
        try:
            job = Job()
        except OSError as e:
            r["avisos"].append(f"Job Object indisponível ({e}): se o otimizador fechar no meio, o PresentMon "
                               "pode continuar até o fim do tempo")
        with open(saida_out, "wb") as fo, open(saida_err, "wb") as fe:
            try:
                proc = subprocess.Popen(cmd, stdout=fo, stderr=fe, stdin=subprocess.DEVNULL,
                                        creationflags=CREATE_NO_WINDOW)
            except OSError as e:
                return fim("falhou", f"não foi possível iniciar o PresentMon: {e}")
            if job:
                try:
                    job.incluir(proc)
                except OSError as e:
                    r["avisos"].append(f"não foi possível prender o PresentMon ao Job Object: {e}")
            custo = _Custo(proc.pid)
            limite = duracao + tolerancia_vigia
            proxima_amostra = time.monotonic() + intervalo_custo
            while True:
                try:
                    rc = proc.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    pass
                agora = time.monotonic()
                if agora >= proxima_amostra:
                    custo.amostrar()
                    proxima_amostra = agora + intervalo_custo
                if progresso:
                    try:
                        progresso(agora - t0_mono, duracao)
                    except Exception:
                        pass
                if cancelar is not None and cancelar.is_set():
                    cancelada = True
                if agora - t0_mono > limite:
                    vigia = True
                if vigia or cancelada:
                    proc.terminate()                      # no Windows: TerminateProcess
                    try:
                        rc = proc.wait(timeout=ESPERA_ENCERRAR_S)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        rc = proc.wait(timeout=ESPERA_ENCERRAR_S)
                    break
    finally:
        t1_mono = time.monotonic()
        if job:
            job.fechar()
        if monitor is not None:
            monitor.cancelar(CHAVE_MONITOR)
    r["custo"] = custo.resumo() if custo else None
    out, err = _ler_texto(saida_out), _ler_texto(saida_err)
    _apagar(saida_out)
    _apagar(saida_err)
    console = (out + "\n" + err).strip()
    perdidos = [l.strip() for l in console.splitlines() if _RE_PERDIDOS.search(l)]
    try:
        jogo_vivo = psutil.Process(pid).create_time() == criado
    except (psutil.Error, OSError):
        jogo_vivo = False
    if monitor is not None:
        try:
            r["monitor"] = {"series": _series_monitor(monitor, t0_mono, t1_mono),
                            "nota": "alinhamento com o CSV aproximado (±1 s); observação, nunca causa"}
        except Exception as e:
            r["avisos"].append(f"leituras do monitor indisponíveis: {e}")

    # ---- resultado
    if os.path.isfile(destino_csv):
        r["arquivo_bruto"], r["bruto_bytes"] = destino_csv, os.path.getsize(destino_csv)
    ultimo = console.splitlines()[-1][:300] if console else ""
    if cancelada:
        prefixo = "captura cancelada por você"
    elif vigia:
        prefixo = (f"o PresentMon não terminou no tempo (duração + {tolerancia_vigia:.0f} s) e foi encerrado pelo "
                   "vigia")
    elif rc not in (0, None):
        prefixo = f"o PresentMon terminou com erro (código {rc})" + (f": {ultimo}" if ultimo else "")
    else:
        prefixo = ""
    if not r["arquivo_bruto"] or not r["bruto_bytes"]:
        motivo = prefixo or ("o PresentMon terminou sem gravar o CSV" + (f": {ultimo}" if ultimo else ""))
        if not prefixo and not jogo_vivo:
            motivo = "o jogo fechou antes de apresentar quadros; nada foi medido"
        return fim("falhou", motivo)
    try:
        leitura = csv_pm.ler(destino_csv)
    except csv_pm.FormatoIncompativel as e:
        return fim("falhou", f"{e}. O CSV foi guardado para conferência")
    except (OSError, ValueError) as e:
        return fim("falhou", (prefixo + "; " if prefixo else "") + f"CSV inutilizável: {e}")
    r["avisos"] += leitura.avisos
    for chave in [k for k, s in leitura.swapchains.items() if s.pid not in (pid, None)]:
        leitura.swapchains.pop(chave)              # só o processo escolhido
    sc = leitura.principal()
    if sc is None or not sc.quadros:
        return fim("inconclusiva", (prefixo + ". " if prefixo else "") +
                   "nenhum quadro capturado (jogo minimizado, launcher ou tela de carregamento?)")
    dados_incompletos = bool(perdidos)
    num = estatisticas.calcular(sc.quadros, dados_incompletos)
    num["swapchain"] = {"endereco": sc.endereco, "runtime": sc.runtime, "modos": sc.modos,
                        "quadros": len(sc.quadros)}
    num["outras_swapchains"] = [{"endereco": s.endereco, "app": s.app, "quadros": len(s.quadros)}
                                for s in leitura.outras()]
    if num["outras_swapchains"]:
        r["avisos"].append(f"o processo apresentou em {len(leitura.swapchains)} swapchains; os números são da que "
                           f"tem mais quadros ({len(sc.quadros)})")
    if perdidos:
        num["console_perdidos"] = perdidos[:5]
    r["duracao_real"] = num["duracao_quadros_s"]
    if r["monitor"]:
        num["travadas"]["observacoes"] = correlacionar(num["travadas"]["lista"], r["monitor"]["series"])
    num["comparavel"] = bool(comparavel)     # você marcou "mesma cena": entra nas comparações
    r["resultado"] = num
    motivos_parcial = []
    if prefixo:
        motivos_parcial.append(prefixo)
    if not jogo_vivo:
        motivos_parcial.append("o jogo fechou durante a captura")
    if leitura.truncado:
        motivos_parcial.append("CSV truncado")
    if dados_incompletos:
        motivos_parcial.append("dados incompletos (eventos perdidos)")
    if r["duracao_real"] < duracao * FRACAO_COMPLETA:
        motivos_parcial.append(f"durou {r['duracao_real']:.0f} s de {duracao:.0f} s")
    if motivos_parcial:
        return fim("parcial", "; ".join(motivos_parcial))
    return fim("completa", "")


def _concluir(r: dict, db: reg_jogos.JogosDB | None) -> dict:
    """Guarda no jogos.db (se der), aplica a retenção dos brutos e registra no log."""
    proprio = db is None
    if r["jogo"] is not None:                 # só há o que guardar se o alvo existia
        try:
            db = db or reg_jogos.JogosDB()
            st = db.abrir()
            if not db.disponivel:
                raise reg_jogos.banco_seguro.BancoIndisponivel("; ".join(st.get("avisos", [])))
            r["id"] = db.salvar_captura(r)
            r["guardada"] = True
        except Exception as e:
            r["avisos"].append(f"o resultado aparece aqui, mas não foi guardado ({e})")
    if contexto.simular():
        _apagar(r["arquivo_bruto"])           # simulação: nada fica no disco
        r["arquivo_bruto"] = None
    elif r["arquivo_bruto"]:
        try:
            ret = reg_jogos.aplicar_retencao(db if r["guardada"] else None)
            if ret.get("apagados"):
                r["retencao"] = {"apagados": len(ret["apagados"])}
        except OSError as e:
            r["avisos"].append(f"limpeza dos arquivos antigos falhou: {e}")
    if proprio and db is not None:
        db.fechar()
    num = r["resultado"] or {}
    logger.registrar("Captura de FPS", r["jogo"], r["situacao"], r["situacao"] in ("completa", "parcial"),
                     f"{r['motivo'] or 'ok'}; FPS médio {num.get('fps_medio')}; PresentMon {r['pm_versao']}")
    return r
