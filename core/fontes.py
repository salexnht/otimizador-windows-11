"""Fontes de métricas do monitor (somente leitura). Uma classe por origem de dados.

Custos medidos neste projeto (por leitura): psutil < 0,1 ms · NVML (ctypes) ~0 ms ·
LHM CPU ~1 ms · contadores do Windows (PDH, em processo) poucos ms · rede (psutil) ~2,5 ms.
Nada aqui chama programas externos em ciclo.
"""

import ctypes
import re
import time
from ctypes import wintypes

import psutil

from core import hardware
from core.nativo import estado_memoria, segundos_sem_uso
from core.monitor import DefMetrica, Fonte, FonteIndisponivel

MB = 1024 * 1024


def _eh_admin() -> bool:
    from core.admin import eh_admin
    return eh_admin()


# ===================================================================== CPU
class FonteCPU(Fonte):
    id, nome = "cpu", "Processador (uso)"
    intervalo_base, intervalo_max = 1.0, 10.0

    def preparar(self):
        inv = hardware.inventario_ou_vazio()
        self.titulos_grupo = {"cpu": inv.cpu.nome or "Processador"}
        psutil.cpu_percent(None, percpu=True)   # 1ª leitura do psutil é sempre 0: descarta
        self._n = psutil.cpu_count() or 1
        return [DefMetrica("cpu.uso", "Uso", "cpu", "%", principal=True, grafico=True, escala_max=100),
                DefMetrica("cpu.nucleo_max", "Núcleo mais ocupado", "cpu", "%", grafico=True, escala_max=100,
                           detalhe="Um núcleo a 100% com o total baixo indica programa que usa só 1 núcleo"),
                DefMetrica("cpu.nucleos", "Uso por núcleo", "cpu", "%")]

    def ler(self):
        por = psutil.cpu_percent(None, percpu=True)
        return {"cpu.uso": sum(por) / len(por), "cpu.nucleo_max": max(por), "cpu.nucleos": por}


class FonteSensoresCPU(Fonte):
    id, nome = "cpu_sensores", "Processador (temperatura e clock)"
    intervalo_base, intervalo_max = 2.0, 30.0

    def preparar(self):
        # Sem administrador o driver de sensores não abre: confere ANTES de carregar o .NET
        # (o runtime custava ~33 MB e ~0,4 s só para descobrir isso — e não pode ser descarregado depois).
        if not _eh_admin():
            raise FonteIndisponivel("requer o app aberto como administrador (driver de sensores)")
        from core import temperatura
        self._temp = temperatura
        l = temperatura.ler()
        if l.cpu is None:
            motivo = l.erro or "sem leitura"
            if not _eh_admin():
                motivo = "requer o app aberto como administrador (driver de sensores)"
            raise FonteIndisponivel(motivo)
        self._tjmax, self._fonte = l.tjmax, l.fonte_tjmax
        return [DefMetrica("cpu.temp", "Temperatura", "cpu", "°C", grafico=True,
                           detalhe=(f"Limite {l.tjmax:.0f} °C ({l.fonte_tjmax})" if l.tjmax
                                    else "Limite térmico deste modelo não identificado")),
                DefMetrica("cpu.tjmax", "Limite térmico", "cpu", "°C"),
                DefMetrica("cpu.temp_situacao", "Situação térmica", "cpu", ""),
                DefMetrica("cpu.clock", "Clock real (média dos núcleos)", "cpu", "MHz"),
                DefMetrica("cpu.clock_max", "Clock real (núcleo mais rápido)", "cpu", "MHz")]

    def ler(self):
        l = self._temp.ler()
        if l.cpu is None:
            raise RuntimeError(l.erro or "sem leitura")
        _nivel, situacao = self._temp.classificar(l.cpu, l.tjmax)
        return {"cpu.temp": l.cpu, "cpu.temp_situacao": situacao,
                "cpu.tjmax": l.tjmax if l.tjmax else (None, "não identificado para este modelo"),
                "cpu.clock": l.clock_medio_mhz if l.clock_medio_mhz else (None, "sensor de clock indisponível"),
                "cpu.clock_max": l.clock_max_mhz if l.clock_max_mhz else (None, "sensor de clock indisponível")}

    def fechar(self):
        try:
            self._temp.fechar()
        except Exception:
            pass


# ============================================== contadores simples do Windows (PDH, em processo)
class _PdhSimples(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]


class ConsultaPDH:
    """Lê contadores de instância única (ex.: \\Memory\\Cache Bytes) sem abrir processos."""

    def __init__(self, caminhos: list[str]):
        self._pdh = ctypes.windll.pdh
        self._q = ctypes.c_void_p()
        if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._q)) != 0:
            raise OSError("PdhOpenQuery falhou")
        self._c = {}
        for c in caminhos:
            h = ctypes.c_void_p()
            if self._pdh.PdhAddEnglishCounterW(self._q, c, 0, ctypes.byref(h)) == 0:
                self._c[c] = h
        self._pdh.PdhCollectQueryData(self._q)

    def ler(self) -> dict[str, float | None]:
        self._pdh.PdhCollectQueryData(self._q)
        saida = {}
        for c, h in self._c.items():
            v = _PdhSimples()
            ok = self._pdh.PdhGetFormattedCounterValue(h, 0x00000200, None, ctypes.byref(v)) == 0
            saida[c] = v.doubleValue if ok and v.CStatus in (0, 1) else None
        return saida

    def fechar(self):
        self._pdh.PdhCloseQuery(self._q)




# Cache de arquivos = lista standby (3 prioridades) + páginas modificadas — o "Em cache"
# do Gerenciador de Tarefas.
_C_CACHE = [r"\Memory\Standby Cache Reserve Bytes", r"\Memory\Standby Cache Normal Priority Bytes",
            r"\Memory\Standby Cache Core Bytes", r"\Memory\Modified Page List Bytes"]
# Leituras de páginas do disco (falta de RAM física faz isto subir — mas não só isso)
_C_PAGINAS = r"\Memory\Pages Input/sec"


# ===================================================================== RAM
class FonteRAM(Fonte):
    id, nome = "ram", "Memória"
    intervalo_base, intervalo_max = 2.0, 20.0
    titulos_grupo = {"ram": "Memória RAM"}

    def preparar(self):
        estado_memoria()
        try:
            self._pdh = ConsultaPDH(_C_CACHE)
        except OSError:
            self._pdh = None
        try:   # consulta separada: não se mistura com a soma do cache
            self._pdh_pag = ConsultaPDH([_C_PAGINAS])
            if not self._pdh_pag._c:
                self._pdh_pag.fechar()
                self._pdh_pag = None
        except OSError:
            self._pdh_pag = None
        return [DefMetrica("ram.uso", "Em uso", "ram", "%", principal=True, grafico=True, escala_max=100),
                DefMetrica("ram.usada", "Usada", "ram", "GB", casas=1),
                DefMetrica("ram.disponivel", "Disponível (inclui cache reaproveitável)", "ram", "GB", casas=1),
                DefMetrica("ram.cache", "Cache do sistema", "ram", "GB", casas=1,
                           detalhe="Cache é RAM bem usada: é liberada na hora se algum programa precisar"),
                DefMetrica("ram.total", "Total", "ram", "GB", casas=1),
                DefMetrica("ram.commit", "Memória comprometida", "ram", "%", grafico=True, escala_max=100,
                           detalhe="Quanto do limite (RAM + arquivo de paginação) já foi reservado"),
                DefMetrica("ram.paginacao", "Uso do arquivo de paginação", "ram", "%"),
                DefMetrica("ram.paginas_entrada", "Leitura de páginas do disco", "ram", "/s", historico=True,
                           detalhe="Quantas páginas de memória o Windows precisou buscar no disco por segundo. "
                                   "Sozinho não indica falta de RAM (antivírus e programas abrindo também leem).")]

    def ler(self):
        st = estado_memoria()
        sw = psutil.swap_memory()
        cache = None
        if self._pdh:
            vals = self._pdh.ler()
            if all(v is not None for v in vals.values()) and vals:
                cache = sum(vals.values()) / 2**30
        usada = st.ullTotalPhys - st.ullAvailPhys
        limite = st.ullTotalPageFile
        return {"ram.uso": usada / st.ullTotalPhys * 100, "ram.usada": usada / 2**30,
                "ram.disponivel": st.ullAvailPhys / 2**30,
                "ram.cache": cache if cache is not None else (None, "contadores de cache indisponíveis"),
                "ram.total": st.ullTotalPhys / 2**30,
                "ram.commit": (limite - st.ullAvailPageFile) / limite * 100 if limite else None,
                "ram.paginacao": sw.percent if sw.total else (None, "sem arquivo de paginação"),
                "ram.paginas_entrada": self._paginas()}

    def _paginas(self):
        if not self._pdh_pag:
            return (None, "contador de paginação indisponível")
        v = self._pdh_pag.ler().get(_C_PAGINAS)
        return v if v is not None else (None, "contador de paginação sem leitura")

    def fechar(self):
        if self._pdh:
            self._pdh.fechar()
        if getattr(self, "_pdh_pag", None):
            self._pdh_pag.fechar()


# ===================================================================== disco
class FonteDisco(Fonte):
    id, nome = "disco", "Discos (atividade)"
    intervalo_base, intervalo_max = 2.0, 20.0

    def preparar(self):
        cont = psutil.disk_io_counters(perdisk=True)
        if not cont:
            raise FonteIndisponivel("o Windows não informou contadores de disco")
        inv = hardware.inventario_ou_vazio()
        por_num = {d.numero: d for d in inv.discos}
        self.titulos_grupo, defs, self._map = {}, [], {}
        for chave in sorted(cont):
            m = re.search(r"(\d+)$", chave)
            num = int(m.group(1)) if m else None
            d = por_num.get(num)
            grupo = f"disco.{num if num is not None else chave}"
            letras = f" ({', '.join(x + ':' for x in d.letras)})" if d and d.letras else ""
            tipo = f" · {d.barramento or ''} {d.tipo or ''}".rstrip() if d else ""
            self.titulos_grupo[grupo] = f"{d.nome if d else chave}{letras}{tipo}"
            self._map[chave] = grupo
            defs += [DefMetrica(f"{grupo}.ativo", "Atividade (aprox.)", grupo, "%", principal=True, grafico=True,
                                escala_max=100, detalhe="Tempo ocupado com leitura/escrita (aproximado)"),
                     DefMetrica(f"{grupo}.leitura", "Leitura", grupo, "MB/s", casas=1),
                     DefMetrica(f"{grupo}.escrita", "Escrita", grupo, "MB/s", casas=1)]
        self._ant, self._t = cont, time.monotonic()
        return defs

    def ler(self):
        cont, t = psutil.disk_io_counters(perdisk=True), time.monotonic()
        dt = max(t - self._t, 1e-3)
        saida = {}
        for chave, grupo in self._map.items():
            a, b = self._ant.get(chave), cont.get(chave)
            if a is None or b is None:
                saida[f"{grupo}.ativo"] = (None, "disco não encontrado nesta leitura")
                continue
            ocupado = ((b.read_time - a.read_time) + (b.write_time - a.write_time)) / (dt * 1000) * 100
            saida[f"{grupo}.ativo"] = max(0.0, min(100.0, ocupado))
            saida[f"{grupo}.leitura"] = (b.read_bytes - a.read_bytes) / dt / MB
            saida[f"{grupo}.escrita"] = (b.write_bytes - a.write_bytes) / dt / MB
        self._ant, self._t = cont, t
        return saida


# ===================================================================== rede
class FonteRede(Fonte):
    id, nome = "rede", "Rede (tráfego)"
    intervalo_base, intervalo_max = 2.0, 20.0

    def preparar(self):
        cont = psutil.net_io_counters(pernic=True)
        fisicos = {a.nome for a in hardware.inventario_ou_vazio().rede}
        nomes = [n for n in cont if n in fisicos] or \
                [n for n in cont if not re.search(r"loopback|vethernet|bluetooth|isatap|teredo", n, re.I)]
        if not nomes:
            raise FonteIndisponivel("nenhum adaptador de rede físico encontrado")
        self._nomes, self.titulos_grupo, defs = nomes, {"rede": "Rede"}, []
        for i, n in enumerate(nomes):
            defs += [DefMetrica(f"rede.{i}.down", f"{n}: recebendo", "rede", "Mbit/s", principal=(i == 0),
                                grafico=(i == 0), casas=1),
                     DefMetrica(f"rede.{i}.up", f"{n}: enviando", "rede", "Mbit/s",
                                grafico=(i == 0), casas=1)]
        self._ant, self._t = cont, time.monotonic()
        return defs

    def ler(self):
        cont, t = psutil.net_io_counters(pernic=True), time.monotonic()
        dt = max(t - self._t, 1e-3)
        saida = {}
        for i, n in enumerate(self._nomes):
            a, b = self._ant.get(n), cont.get(n)
            if a is None or b is None:
                saida[f"rede.{i}.down"] = (None, "adaptador desconectado")
                saida[f"rede.{i}.up"] = (None, "adaptador desconectado")
                continue
            saida[f"rede.{i}.down"] = (b.bytes_recv - a.bytes_recv) * 8 / dt / 1e6
            saida[f"rede.{i}.up"] = (b.bytes_sent - a.bytes_sent) * 8 / dt / 1e6
        self._ant, self._t = cont, t
        return saida


# ===================================================================== sistema


class FonteSistema(Fonte):
    id, nome = "sistema", "Sistema"
    intervalo_base, intervalo_max = 2.0, 20.0
    titulos_grupo = {"sistema": "Sistema"}

    def preparar(self):
        return [DefMetrica("sistema.processos", "Processos", "sistema", "", principal=True),
                DefMetrica("sistema.threads", "Threads", "sistema", ""),
                DefMetrica("sistema.ocioso", "Sem uso de teclado/mouse há", "sistema", "s",
                           detalhe="Usado para reconhecer o PC em repouso")]

    def ler(self):
        if not hasattr(self, "_pdh"):
            try:
                self._pdh = ConsultaPDH([r"\System\Processes", r"\System\Threads"])
            except OSError:
                self._pdh = None
        vals = self._pdh.ler() if self._pdh else {}
        proc = vals.get(r"\System\Processes")
        thr = vals.get(r"\System\Threads")
        return {"sistema.processos": int(proc) if proc is not None else len(psutil.pids()),
                "sistema.threads": int(thr) if thr is not None else (None, "contador indisponível"),
                "sistema.ocioso": segundos_sem_uso()}

    def fechar(self):
        if getattr(self, "_pdh", None):
            self._pdh.fechar()


# ===================================================================== o próprio app
class FonteApp(Fonte):
    id, nome = "app", "Otimizador (consumo próprio)"
    intervalo_base, intervalo_max = 2.0, 10.0
    titulos_grupo = {"app": "Este otimizador"}

    def preparar(self):
        self._p = psutil.Process()
        self._p.cpu_percent(None)
        self._io, self._t = self._p.io_counters(), time.monotonic()
        self._n = psutil.cpu_count() or 1
        return [DefMetrica("app.cpu", "CPU (do total)", "app", "%", principal=True, grafico=True, casas=2,
                           estatistica=True),
                DefMetrica("app.cpu_nucleo", "CPU (de 1 núcleo)", "app", "%", casas=1, estatistica=True),
                DefMetrica("app.ram", "RAM", "app", "MB", estatistica=True),
                DefMetrica("app.disco", "Disco (leitura + escrita)", "app", "KB/s", casas=1, estatistica=True),
                DefMetrica("app.threads", "Threads", "app", "")]

    def ler(self):
        cpu1 = self._p.cpu_percent(None)
        io, t = self._p.io_counters(), time.monotonic()
        dt = max(t - self._t, 1e-3)
        disco = ((io.read_bytes - self._io.read_bytes) + (io.write_bytes - self._io.write_bytes)) / dt / 1024
        self._io, self._t = io, t
        return {"app.cpu": cpu1 / self._n, "app.cpu_nucleo": cpu1, "app.ram": self._p.memory_info().rss / MB,
                "app.disco": disco, "app.threads": self._p.num_threads()}


def fontes_padrao() -> list[Fonte]:
    from core.fontes_gpu import FonteGPUNvidia, FonteGPUWindows
    return [FonteCPU(), FonteSensoresCPU(), FonteRAM(), FonteGPUNvidia(), FonteGPUWindows(),
            FonteDisco(), FonteRede(), FonteSistema(), FonteApp()]
