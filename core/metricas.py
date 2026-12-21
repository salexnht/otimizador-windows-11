"""Histórico de métricas — média/mínimo/máximo POR MINUTO, guardado por 7 dias.

• Banco SEPARADO (data/metricas.db): um problema aqui nunca afeta o histórico de
  alterações (historico.db).
• Grava como uma Fonte do monitor (intervalo 60 s): herda o intervalo adaptativo, a
  suspensão em caso de erro e aparece no painel "Sensores" do Dashboard.
• Só grava enquanto o monitor está ativo (alguém olhando o Dashboard/abas).
• Só métricas com gráfico (as mais úteis): ~15 linhas por minuto. Pior caso (monitor aberto
  24 h por 7 dias, 15 métricas): ~6,7 MB. Mínimo, média e MÁXIMO de cada minuto são guardados:
  um pico de 2 s continua visível como máximo do minuto mesmo no gráfico de 7 dias.
• Representatividade: CPU, disco e rede vêm de contadores acumulados (diferença entre leituras),
  então nenhum instante fica de fora — um pico mais curto que o intervalo aparece suavizado
  na média do intervalo (1–2 s), nunca some. Temperatura e uso de GPU são amostras pontuais.
• Modo simulação: tudo em memória, nada é gravado em disco.
"""

import os
import sqlite3
import threading
import time

from core import contexto
from core.monitor import Fonte

RETENCAO_DIAS = 7
VERSAO_ESQUEMA = 1
_COLUNAS = """(
    t INTEGER NOT NULL,          -- início do minuto (epoch, segundos)
    id TEXT NOT NULL,            -- id da métrica (ex.: cpu.uso)
    media REAL, minimo REAL, maximo REAL,
    n INTEGER,                   -- quantas leituras entraram no minuto (cobertura)
    PRIMARY KEY (t, id)
) WITHOUT ROWID"""              # sem rowid: ~35% menor, mesma informação

_lock = threading.Lock()
_mem: sqlite3.Connection | None = None
_preparados: set[str] = set()


def _preparar_esquema(c: sqlite3.Connection) -> None:
    """Cria a tabela ou migra a da versão anterior (com rowid) copiando os dados."""
    if c.execute("PRAGMA user_version").fetchone()[0] >= VERSAO_ESQUEMA:
        return
    with c:
        existe = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='minuto'").fetchone()
        if existe:
            c.execute(f"CREATE TABLE minuto_v1 {_COLUNAS}")
            c.execute("INSERT OR IGNORE INTO minuto_v1 SELECT t, id, media, minimo, maximo, n FROM minuto")
            c.execute("DROP TABLE minuto")
            c.execute("ALTER TABLE minuto_v1 RENAME TO minuto")
        else:
            c.execute(f"CREATE TABLE minuto {_COLUNAS}")
        c.execute(f"PRAGMA user_version = {VERSAO_ESQUEMA}")


def caminho() -> str:
    return os.path.join(contexto.pasta_dados(), "metricas.db")


def _conectar() -> sqlite3.Connection:
    global _mem
    if contexto.simular():
        if _mem is None:
            _mem = sqlite3.connect(":memory:", check_same_thread=False)
            _preparar_esquema(_mem)
        return _mem
    p = caminho()
    if not os.path.exists(p):
        _preparados.discard(p)            # apagado com o app aberto: recria a tabela
    c = sqlite3.connect(p, timeout=10)
    if p not in _preparados:
        try:
            _preparar_esquema(c)
        except sqlite3.DatabaseError:
            # Banco danificado: são só estatísticas, mas mesmo assim NÃO apaga — guarda ao lado e recomeça.
            c.close()
            os.replace(p, p.replace(".db", f"_danificado_{time.strftime('%Y%m%d-%H%M%S')}.db"))
            c = sqlite3.connect(p, timeout=10)
            _preparar_esquema(c)
        _preparados.add(p)
    return c


def _fechar(c):
    if c is not _mem:
        c.close()


def gravar(linhas: list[tuple[int, str, float, float, float, int]]) -> None:
    with _lock:
        c = _conectar()
        try:
            with c:
                # mesmo minuto gravado de novo (leituras que caem no mesmo minuto): MESCLA, nunca substitui
                c.executemany("INSERT INTO minuto (t, id, media, minimo, maximo, n) VALUES (?,?,?,?,?,?) "
                              "ON CONFLICT(t, id) DO UPDATE SET "
                              "media = (media * n + excluded.media * excluded.n) / (n + excluded.n), "
                              "minimo = min(minimo, excluded.minimo), maximo = max(maximo, excluded.maximo), "
                              "n = n + excluded.n", linhas)
        finally:
            _fechar(c)


def limpar_antigos(agora: float | None = None) -> int:
    limite = int((agora or time.time()) - RETENCAO_DIAS * 86400)
    with _lock:
        c = _conectar()
        try:
            with c:
                return c.execute("DELETE FROM minuto WHERE t < ?", (limite,)).rowcount
        finally:
            _fechar(c)


def consultar(id_metrica: str, desde_s: float, agora: float | None = None,
              balde_s: int = 60) -> list[tuple[int, float, float, float]]:
    """[(t, media, minimo, maximo)] dos últimos desde_s segundos, agrupados em baldes de balde_s.
    Ao agrupar: média ponderada pelas leituras, MENOR mínimo e MAIOR máximo — picos nunca somem."""
    inicio = int((agora or time.time()) - desde_s)
    balde_s = max(60, int(balde_s) // 60 * 60)
    with _lock:
        if not contexto.simular() and not os.path.exists(caminho()):
            return []
        c = _conectar()
        try:
            return c.execute("SELECT (t / ?) * ? AS tb, sum(media * n) / sum(n), min(minimo), max(maximo) "
                             "FROM minuto WHERE id = ? AND t >= ? GROUP BY tb ORDER BY tb",
                             (balde_s, balde_s, id_metrica, inicio)).fetchall()
        finally:
            _fechar(c)


def fechar_memoria():
    """Esquece o banco em memória da simulação (testes)."""
    global _mem
    with _lock:
        _preparados.clear()
        if _mem is not None:
            _mem.close()
        _mem = None


class FonteHistoricoMetricas(Fonte):
    """'Fonte' que, a cada minuto, resume as séries do monitor e grava no metricas.db."""
    id, nome = "historico_metricas", "Histórico de métricas (gravação por minuto)"
    intervalo_base, intervalo_max = 60.0, 600.0

    def __init__(self, monitor, relogio_parede=time.time):
        self._m = monitor
        self._parede = relogio_parede
        self._ultimo_mono = None
        self._ultima_limpeza = 0.0

    def preparar(self):
        c = _conectar()          # cria o banco/tabela já (erro aparece logo, como 'erro ao iniciar')
        _fechar(c)
        self._ultimo_mono = self._m._relogio()
        return []                # não gera cartão: o estado aparece no painel Sensores

    def ler(self):
        agora_mono = self._m._relogio()
        desvio = self._parede() - agora_mono          # converte o relógio do monitor em hora real
        linhas = []
        for d in self._m.definicoes():
            if not (d.grafico or d.historico):
                continue
            por_minuto: dict[int, list[float]] = {}
            for t, v in self._m.serie(d.id):
                if t > self._ultimo_mono:
                    por_minuto.setdefault(int((t + desvio) // 60 * 60), []).append(v)
            for t_min, pts in por_minuto.items():      # cada ponto vai para o SEU minuto
                linhas.append((t_min, d.id, sum(pts) / len(pts), min(pts), max(pts), len(pts)))
        self._ultimo_mono = agora_mono
        if linhas:
            gravar(linhas)
        if self._parede() - self._ultima_limpeza > 3600:
            limpar_antigos(self._parede())
            self._ultima_limpeza = self._parede()
        return {}
