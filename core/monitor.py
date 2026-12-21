"""Monitor em tempo real — leve, adaptativo e extensível.

ARQUITETURA
    Fonte      produz métricas (CPU, RAM, GPU NVIDIA, GPU pelo Windows, disco, rede...).
               Declara o que oferece em `preparar()` → lista de DefMetrica (título, grupo,
               unidade, se tem gráfico...). O Dashboard desenha a partir dessas definições:
               um sensor novo = uma Fonte nova registrada; nada na tela precisa mudar.
    Monitor    uma única thread de fundo que chama cada fonte no seu intervalo.

ADAPTATIVO (por fonte, independente das outras)
    • Leitura cara: se o custo médio passar de 10% do intervalo (ou 150 ms), o intervalo
      daquela fonte DOBRA (até o máximo dela). Se voltar a ficar barata por um tempo, ele
      volta aos poucos para o intervalo base.
    • Erros: 3 erros seguidos → a fonte é SUSPENSA (30 s, 60 s, 120 s... até 10 min) e
      tentada de novo depois. As outras fontes seguem normalmente.
    • Indisponível: a fonte não existe neste PC (ex.: sem placa NVIDIA) → fica marcada como
      indisponível com o motivo e não é mais chamada.
    • Pausa: sem ninguém olhando (Dashboard fechado/janela minimizada) nada é lido.

NUNCA DADO FALSO
    Uma métrica sem leitura válida vira Valor(disponivel=False, motivo=...). O valor
    anterior não é repetido como se fosse atual.
"""

import threading
import time
from collections import deque
from dataclasses import dataclass

CUSTO_RELATIVO_MAX = 0.10     # leitura pode custar até 10% do intervalo da fonte
CUSTO_ABSOLUTO_MAX_MS = 150   # ... e nunca mais que isso por leitura
ERROS_PARA_SUSPENDER = 3
SUSPENSAO_INICIAL_S = 30
SUSPENSAO_MAX_S = 600
LEITURAS_BARATAS_PARA_ACELERAR = 20
TAMANHO_SERIE = 300           # pontos guardados por métrica com gráfico


@dataclass
class DefMetrica:
    id: str                      # "cpu.uso", "gpu.0.temp"...
    titulo: str
    grupo: str                   # "cpu", "gpu.0", "ram", "disco.2", "rede", "sistema", "app"
    unidade: str = ""
    principal: bool = False      # valor em destaque no cartão do grupo
    grafico: bool = False        # guarda série para minigráfico
    escala_max: float | None = None   # topo do gráfico (100 para %); None = automático
    casas: int = 0
    estatistica: bool = False    # acompanha média e pico (usado no consumo do próprio app)
    detalhe: str = ""            # explicação curta (tooltip/legenda)
    historico: bool = False      # grava no histórico por minuto mesmo sem gráfico (dados do diagnóstico)


# Situação de um valor/sensor — três casos de problema bem distintos:
OK = "ok"
INDISPONIVEL = "indisponivel"   # o recurso não existe/sem permissão: permanente, não é mais lido
SUSPENSO = "suspenso"           # falhou várias vezes seguidas: pausa temporária, volta sozinho
ERRO = "erro"                   # a última leitura (ou a preparação) falhou: tenta de novo no próximo ciclo
SEM_LEITURA = "sem_leitura"     # a fonte funciona, mas não trouxe esta métrica agora (ex.: placa sem o dado)


@dataclass
class Valor:
    valor: object = None
    disponivel: bool = False
    motivo: str = ""
    t: float = 0.0
    situacao: str = SEM_LEITURA


@dataclass
class EstadoFonte:
    id: str
    nome: str
    status: str = "aguardando"   # ativa | lenta | erro | suspensa | indisponivel | erro_preparo | aguardando
    intervalo_base: float = 1.0
    intervalo: float = 1.0
    intervalo_max: float = 30.0
    custo_medio_ms: float = 0.0
    custo_ultimo_ms: float = 0.0
    leituras: int = 0
    falhas: int = 0
    erros_seguidos: int = 0
    suspensoes: int = 0
    suspensa_ate: float = 0.0
    motivo: str = ""
    proxima: float = 0.0
    baratas_seguidas: int = 0


def categoria(status: str) -> str:
    """Agrupa o status de uma fonte nas categorias mostradas ao usuário."""
    return {"indisponivel": INDISPONIVEL, "suspensa": SUSPENSO, "erro": ERRO, "erro_preparo": ERRO}.get(status, OK)


class FonteIndisponivel(Exception):
    """A fonte não existe/não funciona neste PC (não adianta tentar de novo)."""


class Fonte:
    id = "fonte"
    nome = "Fonte"
    intervalo_base = 1.0
    intervalo_max = 30.0
    titulos_grupo: dict[str, str] = {}

    def preparar(self) -> list[DefMetrica]:
        """Chamado uma vez na thread do monitor. Lança FonteIndisponivel se não houver suporte."""
        raise NotImplementedError

    def ler(self) -> dict[str, object]:
        """{id da métrica: valor}. Valor None = indisponível nesta leitura.
        Também pode devolver {id: (None, "motivo")} para explicar a ausência."""
        raise NotImplementedError

    def fechar(self):
        pass


@dataclass
class _Estat:
    soma: float = 0.0
    n: int = 0
    pico: float | None = None
    pico_t: float = 0.0

    def add(self, v: float, t: float):
        self.soma += v
        self.n += 1
        if self.pico is None or v > self.pico:
            self.pico, self.pico_t = v, t

    @property
    def media(self) -> float | None:
        return self.soma / self.n if self.n else None


class Monitor:
    def __init__(self, relogio=time.monotonic):
        self._relogio = relogio
        self._lock = threading.RLock()
        self._fontes: list[Fonte] = []
        self._estados: dict[str, EstadoFonte] = {}
        self._defs: dict[str, DefMetrica] = {}
        self._donos: dict[str, str] = {}      # métrica -> fonte que a produz
        self._ordem: list[str] = []
        self._titulos: dict[str, str] = {}
        self._valores: dict[str, Valor] = {}
        self._series: dict[str, deque] = {}
        self._estat: dict[str, _Estat] = {}
        self._preparadas: set[str] = set()
        self._thread: threading.Thread | None = None
        self._parar = threading.Event()
        self._acordar = threading.Event()
        self._assinantes: set[str] = set()
        self.versao_defs = 0          # muda quando surgem métricas novas (a tela se reorganiza)

    # ------------------------------------------------------------ registro
    def registrar(self, fonte: Fonte):
        with self._lock:
            self._fontes.append(fonte)
            self._estados[fonte.id] = EstadoFonte(fonte.id, fonte.nome, intervalo_base=fonte.intervalo_base,
                                                  intervalo=fonte.intervalo_base, intervalo_max=fonte.intervalo_max)
        self._acordar.set()

    # ------------------------------------------------------- consulta (UI)
    def definicoes(self) -> list[DefMetrica]:
        with self._lock:
            return [self._defs[i] for i in self._ordem]

    def titulo_grupo(self, grupo: str) -> str:
        return self._titulos.get(grupo, grupo)

    def valores(self) -> dict[str, Valor]:
        with self._lock:
            return dict(self._valores)

    def serie(self, id_metrica: str) -> list[tuple[float, float]]:
        with self._lock:
            return list(self._series.get(id_metrica, ()))

    def estatistica(self, id_metrica: str) -> dict:
        with self._lock:
            e = self._estat.get(id_metrica)
            return {"media": e.media, "pico": e.pico, "n": e.n} if e else {"media": None, "pico": None, "n": 0}

    def estados(self) -> list[EstadoFonte]:
        with self._lock:
            return [EstadoFonte(**vars(self._estados[f.id])) for f in self._fontes]

    def media_recente(self, id_metrica: str, segundos: float) -> float | None:
        """Média dos pontos da série nos últimos N segundos (None se não houver dados)."""
        agora = self._relogio()
        pts = [v for t, v in self.serie(id_metrica) if agora - t <= segundos]
        return sum(pts) / len(pts) if pts else None

    def cobertura_recente(self, id_metrica: str, segundos: float) -> float:
        """Há quantos segundos a série cobre (para não concluir nada com poucos dados)."""
        s = self.serie(id_metrica)
        if not s:
            return 0.0
        agora = self._relogio()
        dentro = [t for t, _v in s if agora - t <= segundos]
        return (agora - min(dentro)) if dentro else 0.0

    # --------------------------------------------------------- ciclo de vida
    def assinar(self, quem: str):
        """Alguém está olhando (ex.: Dashboard visível): o monitor lê."""
        with self._lock:
            self._assinantes.add(quem)
        self._iniciar_thread()
        self._acordar.set()

    def cancelar(self, quem: str):
        with self._lock:
            self._assinantes.discard(quem)

    @property
    def ativo(self) -> bool:
        return bool(self._assinantes)

    def _iniciar_thread(self):
        if self._thread is None or not self._thread.is_alive():
            self._parar.clear()
            self._thread = threading.Thread(target=self._laco, name="monitor", daemon=True)
            self._thread.start()

    def encerrar(self):
        with self._lock:
            self._assinantes.clear()
        self._parar.set()
        self._acordar.set()
        if self._thread:
            self._thread.join(timeout=3)
        for f in self._fontes:
            try:
                f.fechar()
            except Exception:
                pass

    # ------------------------------------------------------------- laço
    def _laco(self):
        while not self._parar.is_set():
            if not self._assinantes:
                self._acordar.wait(1.0)
                self._acordar.clear()
                continue
            espera = self.passo()
            self._acordar.wait(max(0.05, min(espera, 1.0)))
            self._acordar.clear()

    def passo(self) -> float:
        """Executa as fontes vencidas. Retorna quantos segundos até a próxima. (Público para testes.)"""
        agora = self._relogio()
        proxima = float("inf")
        for f in list(self._fontes):
            st = self._estados[f.id]
            if st.status in ("indisponivel", "erro_preparo"):
                continue
            if st.status == "suspensa":
                if agora < st.suspensa_ate:
                    proxima = min(proxima, st.suspensa_ate - agora)
                    continue
                st.status, st.motivo = "ativa", f"retomada após suspensão ({st.motivo})"
            if agora >= st.proxima:
                self._executar(f, st)
                agora = self._relogio()
            if st.status not in ("indisponivel", "erro_preparo"):
                alvo = st.suspensa_ate if st.status == "suspensa" else st.proxima
                proxima = min(proxima, alvo - agora)
        return proxima if proxima != float("inf") else 1.0

    def _preparar(self, f: Fonte, st: EstadoFonte) -> bool:
        try:
            defs = f.preparar()
        except FonteIndisponivel as e:
            st.status, st.motivo = "indisponivel", str(e)
            return False
        except Exception as e:
            st.status, st.motivo = "erro_preparo", f"erro ao iniciar: {e}"
            return False
        with self._lock:
            for d in defs:
                if d.id not in self._defs:
                    self._ordem.append(d.id)
                self._defs[d.id] = d
                self._donos[d.id] = f.id
                self._valores.setdefault(d.id, Valor(motivo="aguardando a primeira leitura"))
                if d.grafico:
                    self._series.setdefault(d.id, deque(maxlen=TAMANHO_SERIE))
                if d.estatistica:
                    self._estat.setdefault(d.id, _Estat())
            self._titulos.update(getattr(f, "titulos_grupo", {}) or {})
            self.versao_defs += 1
        self._preparadas.add(f.id)
        st.status = "ativa"
        return True

    def _executar(self, f: Fonte, st: EstadoFonte):
        if f.id not in self._preparadas and not self._preparar(f, st):
            return
        t0 = self._relogio()
        try:
            dados = f.ler()
            ok, erro = True, None
        except FonteIndisponivel as e:
            st.status, st.motivo = "indisponivel", str(e)
            self._marcar_indisponiveis(f, str(e), INDISPONIVEL)
            return
        except Exception as e:
            ok, erro, dados = False, e, {}
        fim = self._relogio()
        custo = (fim - t0) * 1000
        st.custo_ultimo_ms = custo
        st.custo_medio_ms = custo if st.leituras == 0 else st.custo_medio_ms * 0.8 + custo * 0.2
        st.leituras += 1

        if not ok:
            st.falhas += 1
            st.erros_seguidos += 1
            st.motivo = f"erro: {erro}"
            if st.erros_seguidos >= ERROS_PARA_SUSPENDER:
                dur = min(SUSPENSAO_INICIAL_S * (2 ** st.suspensoes), SUSPENSAO_MAX_S)
                st.suspensoes += 1
                st.status, st.suspensa_ate = "suspensa", fim + dur
                st.motivo = f"suspensa por {dur:.0f} s após {st.erros_seguidos} erros seguidos (último: {erro})"
                st.erros_seguidos = 0
                self._marcar_indisponiveis(f, f"sensor suspenso por {dur:.0f} s após erros seguidos", SUSPENSO)
            else:
                st.status = "erro"
                self._marcar_indisponiveis(f, f"erro na última leitura: {erro}", ERRO)
            st.proxima = fim + st.intervalo
            return

        st.erros_seguidos = 0
        if st.status in ("suspensa", "erro"):
            st.status = "lenta" if st.intervalo > st.intervalo_base else "ativa"
            st.motivo = ""
        with self._lock:
            for id_, v in (dados or {}).items():
                if id_ not in self._defs:
                    continue
                motivo = ""
                if isinstance(v, tuple):
                    v, motivo = v
                if v is None:
                    self._valores[id_] = Valor(None, False, motivo or "sem leitura válida", fim, SEM_LEITURA)
                    continue
                self._valores[id_] = Valor(v, True, "", fim, OK)
                if id_ in self._series and isinstance(v, (int, float)):
                    self._series[id_].append((fim, float(v)))
                if id_ in self._estat and isinstance(v, (int, float)):
                    self._estat[id_].add(float(v), fim)

        # ---- adaptação do intervalo
        limite = min(st.intervalo * 1000 * CUSTO_RELATIVO_MAX, CUSTO_ABSOLUTO_MAX_MS)
        if st.custo_medio_ms > limite and st.intervalo < st.intervalo_max:
            novo = min(st.intervalo * 2, st.intervalo_max)
            st.motivo = (f"leitura custando {st.custo_medio_ms:.0f} ms: intervalo aumentado de "
                         f"{st.intervalo:g} s para {novo:g} s")
            st.intervalo, st.status, st.baratas_seguidas = novo, "lenta", 0
        elif st.custo_medio_ms < st.intervalo_base * 1000 * CUSTO_RELATIVO_MAX / 4:
            st.baratas_seguidas += 1
            if st.intervalo > st.intervalo_base and st.baratas_seguidas >= LEITURAS_BARATAS_PARA_ACELERAR:
                st.intervalo = max(st.intervalo_base, st.intervalo / 2)
                st.baratas_seguidas = 0
                st.motivo = f"leitura barata de novo: intervalo reduzido para {st.intervalo:g} s"
                if st.intervalo == st.intervalo_base:
                    st.status = "ativa"
        else:
            st.baratas_seguidas = 0
        if st.status == "ativa" and st.motivo.startswith("erro"):
            st.motivo = ""
        st.proxima = fim + st.intervalo

    def _marcar_indisponiveis(self, f: Fonte, motivo: str, situacao: str):
        agora = self._relogio()
        with self._lock:
            for id_, dono in self._donos.items():
                if dono == f.id:
                    self._valores[id_] = Valor(None, False, motivo, agora, situacao)


# ------------------------------------------------------------ instância do app
_MONITOR: Monitor | None = None


def monitor_padrao() -> Monitor:
    """Monitor do app com as fontes padrão registradas (criado na primeira chamada)."""
    global _MONITOR
    if _MONITOR is None:
        from core import fontes, metricas
        _MONITOR = Monitor()
        for f in fontes.fontes_padrao():
            _MONITOR.registrar(f)
        _MONITOR.registrar(metricas.FonteHistoricoMetricas(_MONITOR))
    return _MONITOR
