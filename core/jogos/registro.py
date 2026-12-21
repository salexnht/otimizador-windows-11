"""jogos.db — uma linha por captura de FPS (SEPARADO dos outros bancos) + retenção dos CSVs brutos.

Mesma proteção do diagnostico.db (core/banco_seguro.py): migrações com cópia, verificação ao abrir,
recuperação conservadora. Se o banco falhar, a captura continua aparecendo na tela; só não é guardada.

Situação de uma captura: completa · parcial (jogo fechou / dados incompletos) · falhou · inconclusiva
(nenhum quadro). Só completa/parcial têm números ("resultado").

Arquivos brutos (data/jogos/brutos/*.csv): ficam os MAX_BRUTOS mais recentes NÃO preservados, desde que
somem até o limite de espaço (configurável, padrão 500 MB); o mais recente sempre fica. Capturas PRESERVADAS nunca são apagadas pela
limpeza automática, mas entram no total de espaço usado mostrado.
"""

import os
import time

from core import banco_seguro, contexto
from core.banco_seguro import BancoSeguro, dj, j

ARQ = "jogos.db"
PASTA_BRUTOS = os.path.join("jogos", "brutos")
MAX_BRUTOS = 20
LIMITE_PADRAO_MB = 500
AJUSTE_LIMITE_MB = "limite_brutos_mb"

SITUACOES = ("completa", "parcial", "falhou", "inconclusiva")
_COLS = ("t", "jogo", "executavel", "pid", "duracao_pedida", "duracao_real", "situacao", "motivo",
         "pm_versao", "pm_sha256", "pm_validado", "driver_gpu", "resultado", "custo", "monitor", "avisos",
         "arquivo_bruto", "bruto_bytes", "preservada", "simulacao")
_JSON = ("resultado", "custo", "monitor", "avisos")

_FALHA_TESTE: str | None = None


class JogosDB(BancoSeguro):
    ARQ = ARQ
    PASTA_COPIAS = "backups_jogos"
    ARQ_RELATORIO = "relatorio_recuperacao_jogos.json"
    DESCRICAO = "capturas de jogos"
    VERSAO_ESQUEMA = 1
    MIGRACOES = {1: """
CREATE TABLE capturas (id INTEGER PRIMARY KEY, t REAL NOT NULL UNIQUE, jogo TEXT, executavel TEXT, pid INTEGER,
    duracao_pedida REAL, duracao_real REAL, situacao TEXT NOT NULL, motivo TEXT,
    pm_versao TEXT, pm_sha256 TEXT, pm_validado INTEGER, driver_gpu TEXT,
    resultado TEXT, custo TEXT, monitor TEXT, avisos TEXT,
    arquivo_bruto TEXT, bruto_bytes INTEGER, preservada INTEGER NOT NULL DEFAULT 0,
    simulacao INTEGER NOT NULL DEFAULT 0);
CREATE TABLE ajustes (chave TEXT PRIMARY KEY, valor TEXT);
CREATE INDEX ix_capturas_exe ON capturas (executavel, t);
"""}
    TABELAS_POR_VERSAO = {1: ("capturas", "ajustes")}
    UNICAS = {"capturas": ("t",), "ajustes": ("chave",)}

    def _falha_teste(self):
        return _FALHA_TESTE

    def _somar_linha(self, c, tab, r):
        if tab == "capturas":
            existe = c.execute("SELECT id, preservada FROM capturas WHERE t IS ?", (r.get("t"),)).fetchone()
            if existe:
                # conservador: uma marca de "preservada" nunca se perde na recuperação
                if r.get("preservada") and not existe[1]:
                    c.execute("UPDATE capturas SET preservada = 1 WHERE id = ?", (existe[0],))
                return False
            return True
        return super()._somar_linha(c, tab, r)

    # ============================================================ API
    def salvar_captura(self, dados: dict) -> int:
        with self._lock:
            c = self._con()
            d = {k: dados.get(k) for k in _COLS}
            d["t"] = d["t"] or time.time()
            d["preservada"] = int(bool(d["preservada"]))
            d["simulacao"] = int(bool(d["simulacao"] if d["simulacao"] is not None else self.simular))
            if d["situacao"] not in SITUACOES:
                raise ValueError(f"situação desconhecida: {d['situacao']}")
            for k in _JSON:
                d[k] = j(d[k])
            if d["pm_validado"] is not None:
                d["pm_validado"] = int(bool(d["pm_validado"]))
            try:
                cur = c.execute(f"INSERT INTO capturas ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})",
                                tuple(d.values()))
                self._falhar_se("salvar")
                c.commit()
            except Exception:
                c.rollback()
                raise
            return cur.lastrowid

    def _linha(self, cols, r) -> dict:
        d = dict(zip(cols, r))
        for k in _JSON:
            d[k] = dj(d[k])
        d["preservada"] = bool(d["preservada"])
        return d

    def capturas(self, executavel: str | None = None) -> list[dict]:
        with self._lock:
            c = self._con()
            sql, args = "SELECT * FROM capturas", ()
            if executavel:
                sql, args = sql + " WHERE lower(executavel) = lower(?)", (executavel,)
            cur = c.execute(sql + " ORDER BY t, id", args)
            cols = [x[0] for x in cur.description]
            return [self._linha(cols, r) for r in cur.fetchall()]

    def captura(self, id_: int) -> dict | None:
        with self._lock:
            cur = self._con().execute("SELECT * FROM capturas WHERE id = ?", (id_,))
            cols = [x[0] for x in cur.description]
            r = cur.fetchone()
            return self._linha(cols, r) if r else None

    def marcar_preservada(self, id_: int, preservada: bool = True) -> bool:
        with self._lock:
            c = self._con()
            n = c.execute("UPDATE capturas SET preservada = ? WHERE id = ?", (int(preservada), id_)).rowcount
            c.commit()
            return n > 0

    def bruto_apagado(self, caminho: str):
        """A limpeza apagou o CSV: a linha fica (com os números), só sem o arquivo."""
        with self._lock:
            c = self._con()
            c.execute("UPDATE capturas SET arquivo_bruto = NULL, bruto_bytes = NULL WHERE arquivo_bruto = ?",
                      (caminho,))
            c.commit()

    def ajuste(self, chave: str, padrao=None):
        with self._lock:
            r = self._con().execute("SELECT valor FROM ajustes WHERE chave = ?", (chave,)).fetchone()
            return dj(r[0]) if r else padrao

    def definir_ajuste(self, chave: str, valor):
        with self._lock:
            c = self._con()
            c.execute("INSERT INTO ajustes (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET "
                      "valor = excluded.valor", (chave, j(valor)))
            c.commit()


# =============================================================== arquivos brutos
def pasta_brutos() -> str:
    p = os.path.join(contexto.pasta_dados(), PASTA_BRUTOS)
    os.makedirs(p, exist_ok=True)
    return p


def limite_brutos_mb(db: JogosDB | None) -> float:
    try:
        v = db.ajuste(AJUSTE_LIMITE_MB) if db is not None and db.disponivel else None
        return float(v) if v is not None and float(v) > 0 else float(LIMITE_PADRAO_MB)
    except (ValueError, TypeError, banco_seguro.BancoIndisponivel):
        return float(LIMITE_PADRAO_MB)


def espaco_brutos(pasta: str | None = None, db: JogosDB | None = None) -> dict:
    """Total usado pelos CSVs (preservados incluídos)."""
    pasta = pasta or pasta_brutos()
    preservados = _preservados(db)
    total = pres = n = 0
    for nome in os.listdir(pasta) if os.path.isdir(pasta) else []:
        p = os.path.join(pasta, nome)
        if nome.lower().endswith(".csv") and os.path.isfile(p):
            tam = os.path.getsize(p)
            total += tam
            n += 1
            if preservados is None or os.path.normcase(p) in preservados:
                pres += tam
    return {"arquivos": n, "bytes": total, "bytes_preservados": pres}


def _preservados(db: JogosDB | None) -> set | None:
    """Caminhos dos CSVs de capturas preservadas. None = não dá para saber (banco indisponível)."""
    if db is None or not db.disponivel:
        return None
    try:
        return {os.path.normcase(c["arquivo_bruto"]) for c in db.capturas()
                if c["preservada"] and c["arquivo_bruto"]}
    except banco_seguro.BancoIndisponivel:
        return None


def aplicar_retencao(db: JogosDB | None, pasta: str | None = None, max_arquivos: int = MAX_BRUTOS,
                     limite_mb: float | None = None) -> dict:
    """Apaga os CSVs NÃO preservados mais antigos além de max_arquivos ou do limite de espaço.
    Banco indisponível → não apaga nada (não há como saber o que está preservado)."""
    pasta = pasta or pasta_brutos()
    limite = (limite_mb if limite_mb is not None else limite_brutos_mb(db)) * 1024 * 1024
    preservados = _preservados(db)
    rel = {"apagados": [], "mantidos": 0, "limite_bytes": int(limite), "motivo": ""}
    if preservados is None:
        rel["motivo"] = "banco de capturas indisponível: nenhum arquivo bruto foi apagado"
        return rel
    candidatos = []
    for nome in os.listdir(pasta) if os.path.isdir(pasta) else []:
        p = os.path.join(pasta, nome)
        if nome.lower().endswith(".csv") and os.path.isfile(p) and os.path.normcase(p) not in preservados:
            candidatos.append((os.path.getmtime(p), nome, p, os.path.getsize(p)))
    candidatos.sort(reverse=True)                     # mais novo primeiro
    usado = 0
    for i, (_t, _n, p, tam) in enumerate(candidatos):
        # o mais recente sempre fica (é a captura que acabou de ser feita), mesmo sozinho acima do limite
        if i == 0 or (i < max_arquivos and usado + tam <= limite):
            usado += tam
            rel["mantidos"] += 1
            continue
        try:
            os.remove(p)
        except OSError:
            continue
        rel["apagados"].append(p)
        try:
            db.bruto_apagado(p)
        except banco_seguro.BancoIndisponivel:
            pass
    rel.update(espaco_brutos(pasta, db))
    return rel
