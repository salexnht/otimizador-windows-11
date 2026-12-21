"""diagnostico.db — memória do motor de diagnóstico (SEPARADO do historico.db).

Guarda: achados (estado atual de cada conclusão), eventos (mudanças, só acrescenta), suas
decisões (ignorar/adiar/silenciar/reativar, só acrescenta), leituras com data (para comparar
"ontem x hoje") e o aprendizado ("não recomendar de novo nestas condições").

Integridade (pedido do usuário):
• migrações por PRAGMA user_version, cada uma numa transação; banco existente ganha cópia antes;
• verificação de integridade ao abrir;
• recuperação CONSERVADORA: o arquivo danificado é preservado (cópia conferida por SHA-256) antes
  de tudo; a base é a cópia de rotina íntegra mais recente; o que der para ler do arquivo
  danificado é SOMADO (nunca substitui decisões); um relatório diz o que foi recuperado e o que
  pode ter sido perdido;
• se nada disso der certo, o registro fica "indisponível" e o motor continua sem memória —
  o resto do app nunca depende deste arquivo.
Modo simulação: tudo em memória.
"""

import os
import time
from dataclasses import dataclass, field

from core import banco_seguro
from core.banco_seguro import BancoSeguro, dj as _dj, j as _j, sha256_arquivo as _sha256  # noqa: F401

ARQ = "diagnostico.db"
PASTA_COPIAS = "backups_diagnostico"
ARQ_RELATORIO = "relatorio_recuperacao_diagnostico.json"
MAX_COPIAS_ROTINA = 5
RETENCAO_LEITURAS_DIAS = 60

VERSAO_ESQUEMA = 2
MIGRACOES = {
    1: """
CREATE TABLE execucoes (id INTEGER PRIMARY KEY, t REAL NOT NULL UNIQUE, simulacao INTEGER NOT NULL);
CREATE TABLE achados (
    chave TEXT PRIMARY KEY, regra TEXT NOT NULL, objeto TEXT NOT NULL,
    situacao TEXT, nivel TEXT, tipo TEXT, titulo TEXT, gravidade INTEGER,
    primeira REAL, ultima REAL, aberturas INTEGER NOT NULL DEFAULT 0, ultima_execucao INTEGER,
    ativo INTEGER NOT NULL DEFAULT 1, retrato TEXT, evidencias TEXT);
CREATE TABLE eventos (id INTEGER PRIMARY KEY, t REAL NOT NULL, chave TEXT NOT NULL, tipo TEXT NOT NULL,
    detalhe TEXT, UNIQUE (t, chave, tipo));
CREATE TABLE decisoes (id INTEGER PRIMARY KEY, t REAL NOT NULL, chave TEXT NOT NULL, decisao TEXT NOT NULL,
    motivo TEXT, retrato TEXT, ate REAL, UNIQUE (t, chave, decisao));
CREATE TABLE leituras (chave TEXT NOT NULL, t REAL NOT NULL, valor REAL, PRIMARY KEY (chave, t)) WITHOUT ROWID;
CREATE TABLE aprendizado (id INTEGER PRIMARY KEY, t REAL NOT NULL, regra TEXT NOT NULL, condicoes TEXT NOT NULL,
    veredito TEXT NOT NULL, ativo INTEGER NOT NULL DEFAULT 1, UNIQUE (t, regra, condicoes));
CREATE INDEX ix_eventos_chave ON eventos (chave, t);
CREATE INDEX ix_decisoes_chave ON decisoes (chave, t);
""",
    # v2 (Etapa 4b): ações aplicadas a partir de recomendações e seus resultados (só acrescenta)
    2: """
CREATE TABLE acoes (id INTEGER PRIMARY KEY, t REAL NOT NULL, chave TEXT NOT NULL, regra TEXT NOT NULL,
    sessao INTEGER, ajuste TEXT, motivo_original TEXT, metricas TEXT, condicoes TEXT, UNIQUE (t, chave));
CREATE TABLE resultados (id INTEGER PRIMARY KEY, t REAL NOT NULL, acao_id INTEGER NOT NULL, tipo TEXT NOT NULL,
    veredito TEXT NOT NULL, detalhe TEXT, UNIQUE (acao_id, tipo, t));
CREATE INDEX ix_resultados_acao ON resultados (acao_id, t);
""",
}
TABELAS_POR_VERSAO = {1: ("execucoes", "achados", "eventos", "decisoes", "leituras", "aprendizado"),
                      2: ("execucoes", "achados", "eventos", "decisoes", "leituras", "aprendizado", "acoes",
                          "resultados")}
TABELAS = TABELAS_POR_VERSAO[2]
# chave natural de cada tabela "só acrescenta" (para somar linhas recuperadas sem duplicar)
_UNICAS = {"execucoes": ("t",), "eventos": ("t", "chave", "tipo"), "decisoes": ("t", "chave", "decisao"),
           "leituras": ("chave", "t"), "aprendizado": ("t", "regra", "condicoes"), "acoes": ("t", "chave"),
           "resultados": ("acao_id", "tipo", "t")}

_FALHA_TESTE: str | None = None        # testes provocam falhas em pontos específicos

# A parte genérica (abrir, migrar, copiar, recuperar) está em core/banco_seguro.py, comum ao jogos.db.
fechar_todos = banco_seguro.fechar_todos
RegistroIndisponivel = banco_seguro.BancoIndisponivel


def integro(caminho: str) -> bool:
    """Arquivo abre, passa no quick_check e (se já tem esquema) tem todas as tabelas."""
    return banco_seguro.integro_com(caminho, VERSAO_ESQUEMA, TABELAS_POR_VERSAO)


@dataclass
class Memoria:
    """O que o motor sabe das avaliações anteriores (vazia se o registro estiver indisponível)."""
    achados: dict = field(default_factory=dict)          # chave -> dict
    decisoes: dict = field(default_factory=dict)         # chave -> última decisão (dict)
    leituras: dict = field(default_factory=dict)         # chave -> [(t, valor)] em ordem de tempo
    aprendizado: list = field(default_factory=list)      # [{regra, condicoes, veredito}]
    disponivel: bool = True

    def leituras_de(self, chave: str) -> list[tuple[float, float]]:
        return self.leituras.get(chave, [])


class Registro(BancoSeguro):
    ARQ, PASTA_COPIAS, ARQ_RELATORIO = ARQ, PASTA_COPIAS, ARQ_RELATORIO
    DESCRICAO = "diagnósticos"
    MAX_COPIAS_ROTINA = MAX_COPIAS_ROTINA
    TABELAS_POR_VERSAO = TABELAS_POR_VERSAO
    UNICAS = _UNICAS

    # Lidos do módulo a cada uso: os testes trocam R.VERSAO_ESQUEMA, R.MIGRACOES e R.integro.
    @property
    def VERSAO_ESQUEMA(self):
        return VERSAO_ESQUEMA

    @property
    def MIGRACOES(self):
        return MIGRACOES

    def tabelas(self) -> tuple:
        return TABELAS

    def integro(self, caminho: str) -> bool:
        return integro(caminho)

    def _falha_teste(self) -> str | None:
        return _FALHA_TESTE

    def _somar_linha(self, c, tab: str, r: dict) -> bool:
        if tab == "achados":
            atual = c.execute("SELECT ultima FROM achados WHERE chave = ?", (r.get("chave"),)).fetchone()
            if atual is not None and (atual[0] or 0) >= (r.get("ultima") or 0):
                return False                     # a cópia já tem uma versão igual ou mais nova
            c.execute("DELETE FROM achados WHERE chave = ?", (r.get("chave"),))
            return True
        return super()._somar_linha(c, tab, r)

    # ============================================================ API
    def nova_execucao(self, t: float) -> int:
        with self._lock:
            c = self._con()
            cur = c.execute("INSERT OR IGNORE INTO execucoes (t, simulacao) VALUES (?, ?)", (t, int(self.simular)))
            c.commit()
            if cur.lastrowid and cur.rowcount:
                return cur.lastrowid
            return c.execute("SELECT id FROM execucoes WHERE t = ?", (t,)).fetchone()[0]

    def memoria(self, agora: float) -> Memoria:
        with self._lock:
            c = self._con()
            m = Memoria()
            cols = [d[1] for d in c.execute("PRAGMA table_info(achados)")]
            for r in c.execute("SELECT * FROM achados"):
                d = dict(zip(cols, r))
                d["retrato"], d["evidencias"] = _dj(d["retrato"]) or {}, _dj(d["evidencias"]) or []
                m.achados[d["chave"]] = d
            for t, chave, decisao, motivo, retrato, ate in c.execute(
                    "SELECT t, chave, decisao, motivo, retrato, ate FROM decisoes ORDER BY id"):
                m.decisoes[chave] = {"t": t, "decisao": decisao, "motivo": motivo, "retrato": _dj(retrato) or {},
                                     "ate": ate}
            limite = agora - RETENCAO_LEITURAS_DIAS * 86400
            for chave, t, v in c.execute("SELECT chave, t, valor FROM leituras WHERE t >= ? ORDER BY t", (limite,)):
                m.leituras.setdefault(chave, []).append((t, v))
            m.aprendizado = [{"regra": r, "condicoes": _dj(cd) or {}, "veredito": v} for r, cd, v in c.execute(
                "SELECT regra, condicoes, veredito FROM aprendizado WHERE ativo = 1")]
            return m

    def salvar(self, execucao: int, t: float, resultados: list, vistos: set[str], eventos: list[tuple]):
        """Uma transação por avaliação: achados, eventos e leituras juntos (ou nada)."""
        with self._lock:
            c = self._con()
            try:
                for r, aberturas in resultados:
                    for k, v in r.leituras.items():
                        c.execute("INSERT OR REPLACE INTO leituras (chave, t, valor) VALUES (?,?,?)", (k, t, v))
                    if r.situacao not in ("achado", "observando"):
                        continue
                    c.execute(
                        "INSERT INTO achados (chave, regra, objeto, situacao, nivel, tipo, titulo, gravidade, primeira,"
                        " ultima, aberturas, ultima_execucao, ativo, retrato, evidencias)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?,?) ON CONFLICT(chave) DO UPDATE SET"
                        " situacao=excluded.situacao, nivel=excluded.nivel, tipo=excluded.tipo,"
                        " titulo=excluded.titulo, gravidade=excluded.gravidade, ultima=excluded.ultima,"
                        " aberturas=excluded.aberturas, ultima_execucao=excluded.ultima_execucao, ativo=1,"
                        " retrato=excluded.retrato, evidencias=excluded.evidencias",
                        (r.chave, r.regra, r.objeto, r.situacao, r.nivel, r.tipo, r.titulo, r.gravidade, t, t,
                         aberturas, execucao, _j(r.retrato),
                         _j([{"texto": e.texto, "origem": e.origem} for e in r.evidencias])))
                for chave in [k for (k,) in c.execute("SELECT chave FROM achados WHERE ativo = 1")]:
                    if chave not in vistos:
                        c.execute("UPDATE achados SET ativo = 0 WHERE chave = ?", (chave,))
                for (tt, chave, tipo, detalhe) in eventos:
                    c.execute("INSERT OR IGNORE INTO eventos (t, chave, tipo, detalhe) VALUES (?,?,?,?)",
                              (tt, chave, tipo, _j(detalhe)))
                c.execute("DELETE FROM leituras WHERE t < ?", (t - RETENCAO_LEITURAS_DIAS * 86400,))
                self._falhar_se("salvar")
                c.commit()
            except Exception:
                c.rollback()
                raise

    def registrar_decisao(self, chave: str, decisao: str, motivo: str | None = None, retrato: dict | None = None,
                          ate: float | None = None, t: float | None = None):
        with self._lock:
            c = self._con()
            t = t or time.time()
            c.execute("INSERT INTO decisoes (t, chave, decisao, motivo, retrato, ate) VALUES (?,?,?,?,?,?)",
                      (t, chave, decisao, motivo, _j(retrato or {}), ate))
            c.execute("INSERT OR IGNORE INTO eventos (t, chave, tipo, detalhe) VALUES (?,?,?,?)",
                      (t, chave, f"decisao_{decisao}", _j({"motivo": motivo})))
            c.commit()

    def decisoes(self, chave: str | None = None) -> list[dict]:
        with self._lock:
            c = self._con()
            sql, args = "SELECT t, chave, decisao, motivo, ate FROM decisoes", ()
            if chave:
                sql, args = sql + " WHERE chave = ?", (chave,)
            return [dict(zip(("t", "chave", "decisao", "motivo", "ate"), r)) for r in c.execute(sql + " ORDER BY id", args)]

    def eventos(self, chave: str | None = None) -> list[dict]:
        with self._lock:
            c = self._con()
            sql, args = "SELECT t, chave, tipo, detalhe FROM eventos", ()
            if chave:
                sql, args = sql + " WHERE chave = ?", (chave,)
            return [{"t": t, "chave": k, "tipo": tp, "detalhe": _dj(d)} for t, k, tp, d in
                    c.execute(sql + " ORDER BY t, id", args)]

    def registrar_aprendizado(self, regra: str, condicoes: dict, veredito: str, t: float | None = None):
        with self._lock:
            c = self._con()
            c.execute("INSERT INTO aprendizado (t, regra, condicoes, veredito) VALUES (?,?,?,?)",
                      (t or time.time(), regra, _j(condicoes), veredito))
            c.commit()

    # ================================================== ações e resultados (v2)
    def registrar_acao(self, chave: str, regra: str, sessao: int | None, ajuste: str | None,
                       motivo_original: dict, metricas: list, condicoes: dict, t: float | None = None) -> int:
        with self._lock:
            c = self._con()
            t = t or time.time()
            cur = c.execute("INSERT INTO acoes (t, chave, regra, sessao, ajuste, motivo_original, metricas, condicoes)"
                            " VALUES (?,?,?,?,?,?,?,?)", (t, chave, regra, sessao, ajuste, _j(motivo_original),
                                                         _j(metricas), _j(condicoes)))
            c.execute("INSERT OR IGNORE INTO eventos (t, chave, tipo, detalhe) VALUES (?,?,?,?)",
                      (t, chave, "acao_aplicada", _j({"sessao": sessao, "ajuste": ajuste})))
            c.commit()
            return cur.lastrowid

    def acoes(self, chave: str | None = None) -> list[dict]:
        with self._lock:
            c = self._con()
            sql, args = "SELECT id, t, chave, regra, sessao, ajuste, motivo_original, metricas, condicoes FROM acoes", ()
            if chave:
                sql, args = sql + " WHERE chave = ?", (chave,)
            saida = []
            for r in c.execute(sql + " ORDER BY id", args):
                d = dict(zip(("id", "t", "chave", "regra", "sessao", "ajuste", "motivo_original", "metricas",
                              "condicoes"), r))
                for k in ("motivo_original", "metricas", "condicoes"):
                    d[k] = _dj(d[k])
                saida.append(d)
            return saida

    def registrar_resultado(self, acao_id: int, tipo: str, veredito: str, detalhe: dict | None = None,
                            t: float | None = None) -> bool:
        """Só grava se o veredito mudou desde o último do mesmo tipo (histórico sem repetição)."""
        with self._lock:
            c = self._con()
            ult = c.execute("SELECT veredito FROM resultados WHERE acao_id = ? AND tipo = ? ORDER BY id DESC LIMIT 1",
                            (acao_id, tipo)).fetchone()
            if ult and ult[0] == veredito:
                return False
            c.execute("INSERT INTO resultados (t, acao_id, tipo, veredito, detalhe) VALUES (?,?,?,?,?)",
                      (t or time.time(), acao_id, tipo, veredito, _j(detalhe)))
            c.commit()
            return True

    def resultados(self, acao_id: int | None = None) -> list[dict]:
        with self._lock:
            c = self._con()
            sql, args = "SELECT id, t, acao_id, tipo, veredito, detalhe FROM resultados", ()
            if acao_id is not None:
                sql, args = sql + " WHERE acao_id = ?", (acao_id,)
            return [{"id": i, "t": t, "acao_id": a, "tipo": tp, "veredito": v, "detalhe": _dj(d)}
                    for i, t, a, tp, v, d in c.execute(sql + " ORDER BY id", args)]
