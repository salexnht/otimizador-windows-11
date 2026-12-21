"""Banco SQLite "seguro" — a parte genérica que o diagnostico.db usava sozinho e agora é comum
(diagnostico.db e jogos.db).

Integridade:
• migrações por PRAGMA user_version, cada uma numa transação; banco existente ganha cópia antes;
• verificação de integridade ao abrir (quick_check + tabelas esperadas);
• recuperação CONSERVADORA: o arquivo danificado é preservado (cópia conferida por SHA-256) antes
  de tudo; a base é a cópia de rotina íntegra mais recente; o que der para ler do arquivo
  danificado é SOMADO (nunca substitui o que a cópia tem); um relatório diz o que foi recuperado e
  o que pode ter sido perdido;
• se nada disso der certo, o banco fica "indisponível" e quem usa segue sem ele.
Modo simulação: tudo em memória.

Uma subclasse define: ARQ, PASTA_COPIAS, ARQ_RELATORIO, DESCRICAO, VERSAO_ESQUEMA, MIGRACOES,
TABELAS_POR_VERSAO, UNICAS (chave natural das tabelas "só acrescenta") e, se precisar, o gancho
_somar_linha (regras próprias para somar uma linha recuperada).
"""

import glob
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import weakref
from datetime import datetime

from core import contexto

_ABERTOS: "weakref.WeakSet[BancoSeguro]" = weakref.WeakSet()


def fechar_todos():
    """Fecha todos os bancos abertos (fim do app e limpeza entre testes)."""
    for b in list(_ABERTOS):
        b.fechar()
    import gc
    gc.collect()        # conexões de bancos já descartados só fecham na coleta (o Windows trava o arquivo)


class BancoIndisponivel(Exception):
    pass


def sha256_arquivo(caminho: str) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def j(v) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False, sort_keys=True)


def dj(t):
    try:
        return None if t is None else json.loads(t)
    except ValueError:
        return None


def integro_com(caminho: str, versao_atual: int, tabelas_por_versao: dict) -> bool:
    """Arquivo abre, passa no quick_check e (se já tem esquema) tem todas as tabelas."""
    try:
        c = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True, timeout=5)
        try:
            if c.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                return False
            v = c.execute("PRAGMA user_version").fetchone()[0]
            if 1 <= v <= versao_atual:            # versão mais nova: quem decide é a migração (não mexe)
                existentes = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                esperadas = tabelas_por_versao.get(v) or tabelas_por_versao[max(tabelas_por_versao)]
                return set(esperadas) <= existentes
            return True
        finally:
            c.close()
    except sqlite3.Error:
        return False


class BancoSeguro:
    ARQ = "banco.db"
    PASTA_COPIAS = "backups_banco"
    ARQ_RELATORIO = "relatorio_recuperacao_banco.json"
    DESCRICAO = "banco"                 # usado nas mensagens ("o arquivo de <DESCRICAO> estava danificado")
    MAX_COPIAS_ROTINA = 5
    VERSAO_ESQUEMA = 1
    MIGRACOES: dict[int, str] = {}
    TABELAS_POR_VERSAO: dict[int, tuple] = {}
    UNICAS: dict[str, tuple] = {}

    def __init__(self, pasta: str | None = None, simular: bool | None = None):
        self.simular = contexto.simular() if simular is None else simular
        self.pasta = pasta or contexto.pasta_dados()
        self.caminho = os.path.join(self.pasta, self.ARQ)
        self._lock = threading.RLock()
        self._c: sqlite3.Connection | None = None
        self.status = {"modo": "nao_iniciado", "avisos": []}
        self.recuperacao: dict | None = None

    # ===================================================== pontos de extensão
    def tabelas(self) -> tuple:
        """Tabelas da versão atual do esquema (a mais nova conhecida, se a atual não tiver lista)."""
        tpv = self.TABELAS_POR_VERSAO
        return tpv.get(self.VERSAO_ESQUEMA) or tpv[max(tpv)]

    def _falha_teste(self) -> str | None:
        """Ponto de falha provocada pelos testes (a subclasse lê a variável do seu módulo)."""
        return None

    def _somar_linha(self, c: sqlite3.Connection, tab: str, r: dict) -> bool:
        """Decide se uma linha lida do arquivo danificado entra no banco recuperado.
        Padrão: tabelas com chave natural só recebem linhas que ainda não existem."""
        if tab in self.UNICAS:
            cond = " AND ".join(f"{k} IS ?" for k in self.UNICAS[tab])
            if c.execute(f"SELECT 1 FROM {tab} WHERE {cond}", tuple(r.get(k) for k in self.UNICAS[tab])).fetchone():
                return False
        return True

    def _falhar_se(self, ponto: str):
        if self._falha_teste() == ponto:
            raise BancoIndisponivel(f"falha provocada pelo teste em '{ponto}'")

    # ================================================================ integridade
    def integro(self, caminho: str) -> bool:
        return integro_com(caminho, self.VERSAO_ESQUEMA, self.TABELAS_POR_VERSAO)

    # ================================================================ abrir
    @property
    def disponivel(self) -> bool:
        return self._c is not None

    def abrir(self) -> dict:
        with self._lock:
            if self._c is not None:
                return self.status
            avisos = []
            try:
                if self.simular:
                    c = sqlite3.connect(":memory:", check_same_thread=False)
                    self._migrar(c, existente=False)
                    self._c, self.status = c, {"modo": "memoria", "avisos": []}
                    _ABERTOS.add(self)
                    return self.status
                existia = os.path.exists(self.caminho)
                if existia and not self.integro(self.caminho):
                    self._recuperar()
                    avisos.append(f"o arquivo de {self.DESCRICAO} estava danificado e foi recuperado "
                                  f"(relatório em {self.ARQ_RELATORIO})")
                c = self._conectar(self.caminho)
                try:
                    self._migrar(c, existente=existia)
                except Exception:
                    c.close()
                    raise
                self._c = c
                _ABERTOS.add(self)
                self.status = {"modo": "ok", "avisos": avisos}
                try:
                    if existia:                   # banco recém-criado e vazio não precisa de cópia
                        self._copia_de_rotina()
                except Exception as e:           # sem cópia hoje não impede o uso
                    self.status["avisos"].append(f"cópia de rotina falhou: {e}")
            except Exception as e:
                self._c = None
                self.status = {"modo": "indisponivel", "avisos": avisos + [f"{type(e).__name__}: {e}"]}
            return self.status

    def fechar(self):
        with self._lock:
            if self._c is not None:
                try:
                    self._c.close()
                finally:
                    self._c = None

    @staticmethod
    def _conectar(caminho: str) -> sqlite3.Connection:
        c = sqlite3.connect(caminho, timeout=10, check_same_thread=False)
        c.execute("PRAGMA synchronous = FULL")
        return c

    def _migrar(self, c: sqlite3.Connection, existente: bool):
        v = c.execute("PRAGMA user_version").fetchone()[0]
        if v > self.VERSAO_ESQUEMA:
            raise BancoIndisponivel(f"{self.ARQ} é da versão {v}, mais nova que este app ({self.VERSAO_ESQUEMA}); "
                                    "não foi alterado")
        if v == self.VERSAO_ESQUEMA:
            return
        if existente and v > 0:
            self._copiar(f"antes_v{self.VERSAO_ESQUEMA}")
        for alvo in range(v + 1, self.VERSAO_ESQUEMA + 1):
            try:
                c.executescript("BEGIN;" + self.MIGRACOES[alvo])
                self._falhar_se(f"migracao_{alvo}")
                c.execute(f"PRAGMA user_version = {alvo}")
                c.commit()
            except Exception:
                c.rollback()                        # banco fica exatamente como estava
                raise

    # ============================================================ cópias
    def _copiar(self, motivo: str, origem: str | None = None) -> str:
        origem = origem or self.caminho
        destino = os.path.join(self.pasta, self.PASTA_COPIAS, f"{datetime.now():%Y%m%d-%H%M%S}_{motivo}")
        n = 1
        base = destino
        while os.path.exists(destino):
            n += 1
            destino = f"{base}-{n}"
        os.makedirs(destino)
        alvo = os.path.join(destino, self.ARQ)
        src, dst = sqlite3.connect(origem), sqlite3.connect(alvo)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        if not self.integro(alvo):
            raise OSError(f"cópia não passou na verificação: {alvo}")
        return destino

    def _copias(self, tipo: str = "rotina") -> list[str]:
        pastas = glob.glob(os.path.join(self.pasta, self.PASTA_COPIAS, f"*_{tipo}*"))
        return sorted(pastas, key=lambda p: (os.path.getmtime(p), p), reverse=True)

    def _copia_de_rotina(self):
        hoje = datetime.now().strftime("%Y%m%d")
        if any(os.path.basename(p).startswith(hoje) for p in self._copias()):
            return
        self._copiar("rotina")
        for velha in self._copias()[self.MAX_COPIAS_ROTINA:]:
            shutil.rmtree(velha, ignore_errors=True)

    # ======================================================= recuperação
    def _ler_o_possivel(self, caminho: str) -> dict:
        """Lê linha a linha cada tabela do arquivo danificado; para no primeiro erro da tabela."""
        saida = {}
        try:
            c = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True, timeout=5)
        except sqlite3.Error:
            return saida
        try:
            try:       # um arquivo de versão antiga não tem as tabelas novas: não conta como "parte ilegível"
                existentes = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            except sqlite3.Error:
                existentes = set()
            for tab in [x for x in self.tabelas() if x in existentes] or self.tabelas():
                linhas, completa = [], True
                try:
                    cur = c.execute(f"SELECT * FROM {tab}")
                    nomes = [d[0] for d in cur.description]
                    while True:
                        try:
                            r = cur.fetchone()
                        except sqlite3.Error:
                            completa = False
                            break
                        if r is None:
                            break
                        linhas.append(dict(zip(nomes, r)))
                except sqlite3.Error:
                    completa = False
                saida[tab] = (linhas, completa)
        finally:
            c.close()
        return saida

    def _recuperar(self):
        self._falhar_se("recuperar")
        agora = datetime.now()
        rel = {"quando": agora.isoformat(timespec="seconds"), "arquivo_preservado": None, "copia_usada": None,
               "copia_de": None, "linhas_da_copia": {}, "linhas_recuperadas_do_danificado": {},
               "tabelas_lidas_por_completo": {}, "possiveis_perdas": []}
        # 1) preservar o danificado (e o diário dele) ANTES de qualquer coisa
        pasta_dan = os.path.join(self.pasta, self.PASTA_COPIAS, f"{agora:%Y%m%d-%H%M%S}_danificado")
        os.makedirs(pasta_dan, exist_ok=True)
        preservado = os.path.join(pasta_dan, self.ARQ)
        shutil.copy2(self.caminho, preservado)
        if sha256_arquivo(self.caminho) != sha256_arquivo(preservado):
            raise OSError("não foi possível preservar o arquivo danificado com segurança; nada foi alterado")
        for extra in ("-journal", "-wal", "-shm"):
            if os.path.exists(self.caminho + extra):
                shutil.move(self.caminho + extra, os.path.join(pasta_dan, self.ARQ + extra))
        rel["arquivo_preservado"] = preservado
        # 2) ler o que der do danificado
        salvo = self._ler_o_possivel(self.caminho)
        # 3) base: cópia de rotina íntegra mais recente (ou banco novo)
        copia = next((os.path.join(p, self.ARQ) for p in self._copias() if self.integro(os.path.join(p, self.ARQ))),
                     None)
        novo = self.caminho + ".recuperando"
        if os.path.exists(novo):
            os.remove(novo)
        if copia:
            shutil.copy2(copia, novo)
            rel["copia_usada"] = copia
            rel["copia_de"] = datetime.fromtimestamp(os.path.getmtime(copia)).isoformat(timespec="seconds")
        c = self._conectar(novo)
        try:
            self._migrar(c, existente=False)
            if copia:
                rel["linhas_da_copia"] = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                                          for t in self.tabelas()}
            # 4) SOMAR o que veio do danificado (nunca apagar o que a cópia tem)
            for tab, (linhas, completa) in salvo.items():
                rel["tabelas_lidas_por_completo"][tab] = completa
                rel["linhas_recuperadas_do_danificado"][tab] = self._somar(c, tab, linhas)
            c.commit()
        finally:
            c.close()
        if not self.integro(novo):
            raise OSError("o banco recuperado não passou na verificação; o danificado foi preservado")
        os.replace(novo, self.caminho)
        incompletas = [t for t, ok in rel["tabelas_lidas_por_completo"].items() if not ok]
        if not salvo:
            rel["possiveis_perdas"].append("o arquivo danificado não pôde ser lido")
        if incompletas:
            rel["possiveis_perdas"].append(f"partes ilegíveis do arquivo danificado nas tabelas: {', '.join(incompletas)}")
        if (incompletas or not salvo) and copia:
            rel["possiveis_perdas"].append(f"o que foi registrado depois de {rel['copia_de']} nessas partes")
        if (incompletas or not salvo) and not copia:
            rel["possiveis_perdas"].append("não havia cópia de rotina para completar")
        self.recuperacao = rel
        with open(os.path.join(self.pasta, self.ARQ_RELATORIO), "w", encoding="utf-8") as f:
            json.dump(rel, f, ensure_ascii=False, indent=2)

    def _somar(self, c: sqlite3.Connection, tab: str, linhas: list[dict]) -> int:
        n = 0
        cols_validas = {r[1] for r in c.execute(f"PRAGMA table_info({tab})")}
        for r in linhas:
            r = {k: v for k, v in r.items() if k in cols_validas and k != "id"}
            try:
                if not self._somar_linha(c, tab, r):
                    continue
                c.execute(f"INSERT INTO {tab} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
                n += 1
            except sqlite3.Error:
                pass                             # linha incoerente: fica só no arquivo preservado
        return n

    # ============================================================ uso
    def _con(self) -> sqlite3.Connection:
        if self._c is None:
            raise BancoIndisponivel("; ".join(self.status.get("avisos", [])) or "banco não aberto")
        return self._c
