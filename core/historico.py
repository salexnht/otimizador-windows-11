"""Histórico V2 — banco SQLite (data/historico.db) com controle de versão.

O QUE FICA GUARDADO
    itens       um registro por função: valor ORIGINAL (para desfazer), estado atual,
                estado esperado (o que o app aplicou), sessão, data, se exige reinício.
    sessoes     cada clique em "Aplicar"/"Desfazer" é uma sessão (origem, ponto de
                restauração, quantas deram certo/erraram).
    operacoes   cada aplicar/desfazer individual (antes → depois, resultado, mensagem).
    eventos     linhas do log.txt antigo importadas na migração (nada se perde).
    meta        informações da migração e do banco.

ESTADOS DE UM ITEM
    aplicada, pendente_reinicio, revertida, falhou, externo_modificado,
    externo_aceito (o usuário aceitou a mudança feita fora do app), desconhecido.

SEGURANÇA
    • backup.json continua existindo como ESPELHO legível (mesmo formato da V1),
      regravado a cada alteração. Uma versão antiga do app ainda consegue lê-lo.
    • Antes de migrar ou atualizar o esquema, os arquivos são copiados para
      data/backups_historico/<data>_<motivo>/ e a cópia é conferida (SHA-256).
    • A migração é feita num arquivo temporário, conferida item a item e só então
      vira historico.db. Se algo falhar, o temporário é apagado, backup.json fica
      intocado e o app continua no MODO LEGADO (o mesmo funcionamento da V1).
    • Ao abrir, o banco passa por integrity_check. Se estiver danificado, é movido
      para o lado e restaurado da cópia mais recente; itens que estejam no
      espelho backup.json e faltem na cópia são reincorporados.
    • Modo simulação: tudo acontece numa cópia do banco EM MEMÓRIA; nada é gravado.
"""

import copy
import glob
import hashlib
import json
import os
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta

from core import contexto

VERSAO_ESQUEMA = 2
ARQ_DB = "historico.db"
ARQ_ESPELHO = "backup.json"
PASTA_COPIAS = "backups_historico"
MAX_COPIAS_ROTINA = 5

# Estados
APLICADA = "aplicada"
PENDENTE_REINICIO = "pendente_reinicio"
REVERTIDA = "revertida"
FALHOU = "falhou"
EXTERNO = "externo_modificado"
ACEITO = "externo_aceito"
DESCONHECIDO = "desconhecido"
CONFLITO_RECUPERACAO = "conflito_recuperacao"

NOMES_ESTADO = {
    APLICADA: "Aplicada", PENDENTE_REINICIO: "Pendente de reinício", REVERTIDA: "Revertida",
    FALHOU: "Falhou", EXTERNO: "Alterada fora do app", ACEITO: "Mudança externa aceita",
    DESCONHECIDO: "Estado desconhecido", CONFLITO_RECUPERACAO: "Conflito de recuperação",
}

# --------------------------------------------------------------- esquema
MIGRACOES: dict[int, str] = {
    1: """
    CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT);
    CREATE TABLE sessoes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        inicio TEXT NOT NULL, fim TEXT,
        origem TEXT, descricao TEXT,
        simulacao INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'em_andamento',
        ponto_status TEXT, ponto_msg TEXT,
        total INTEGER NOT NULL DEFAULT 0, ok INTEGER NOT NULL DEFAULT 0, falhas INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE itens (
        tweak_id TEXT PRIMARY KEY,
        nome TEXT NOT NULL,
        original TEXT,                 -- JSON do estado antes do app (NULL se não houver)
        original_data TEXT,
        ativo INTEGER NOT NULL DEFAULT 1,   -- 1 = há algo do app para desfazer
        estado TEXT NOT NULL,
        esperado TEXT,                 -- JSON do estado que o app deixou (NULL = ainda não conferido)
        aplicado_em TEXT,
        requer_reinicio INTEGER,       -- NULL = desconhecido (itens migrados)
        sessao_id INTEGER REFERENCES sessoes(id),
        atualizado_em TEXT NOT NULL,
        observacao TEXT
    );
    CREATE TABLE operacoes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sessao_id INTEGER REFERENCES sessoes(id),
        data TEXT NOT NULL,
        tweak_id TEXT NOT NULL, nome TEXT,
        acao TEXT NOT NULL, ok INTEGER NOT NULL,
        antes TEXT, depois TEXT, mensagem TEXT,
        requer_reinicio INTEGER NOT NULL DEFAULT 0,
        simulacao INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE eventos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        data TEXT, modo TEXT, funcao TEXT, texto TEXT,
        legado INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX ix_operacoes_sessao ON operacoes(sessao_id);
    CREATE INDEX ix_operacoes_tweak ON operacoes(tweak_id);
    CREATE INDEX ix_itens_ativo ON itens(ativo);
    """,
    2: """
    -- Recuperação conservadora: versões divergentes aguardando a escolha do usuário
    CREATE TABLE conflitos_recuperacao (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        criado_em TEXT NOT NULL,
        tipo TEXT NOT NULL,            -- 'item'
        chave TEXT NOT NULL,           -- tweak_id
        versoes TEXT NOT NULL,         -- JSON: [{fonte, ativo, original, ...}]
        status TEXT NOT NULL DEFAULT 'pendente',
        resolvido_em TEXT, escolha TEXT
    );
    -- Relatório de cada recuperação feita
    CREATE TABLE recuperacoes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        data TEXT NOT NULL,
        relatorio TEXT NOT NULL
    );
    """,
}

_lock = threading.RLock()
_mem: sqlite3.Connection | None = None      # banco em memória do modo simulação
_iniciado_em: str | None = None             # pasta de dados já inicializada
_sessao_atual: int | None = None
_status = {"modo": "nao_iniciado", "avisos": [], "migracao": None, "recuperacao": None}

# Ganchos usados só pelos testes para provocar falhas em pontos específicos.
_FALHA_TESTE: str | None = None


class FalhaMigracao(Exception):
    pass


class ModoLegado(Exception):
    """O banco não pôde ser usado; quem chama deve usar o backup.json (V1)."""


# ================================================================== util
def _tolerante(fn):
    """Funções de registro chamadas pelos tweaks: no modo legado viram 'não faz nada'
    (o backup.json da V1 continua cuidando do desfazer)."""
    import functools

    @functools.wraps(fn)
    def envolta(*a, **k):
        try:
            return fn(*a, **k)
        except ModoLegado:
            return None
    return envolta

def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _j(v) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False, sort_keys=True)


def _dj(t):
    return None if t is None else json.loads(t)


def _sha256(caminho: str) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _caminhos():
    pasta = contexto.pasta_dados()
    return pasta, os.path.join(pasta, ARQ_DB), os.path.join(pasta, ARQ_ESPELHO)


def _log(msg: str):
    # Import local: logger não depende deste módulo (evita ciclo).
    from core import logger
    try:
        logger.info("Histórico", msg)
    except Exception:
        pass


def _falhar_se(ponto: str):
    if _FALHA_TESTE == ponto:
        raise FalhaMigracao(f"falha provocada pelo teste em '{ponto}'")


def _conectar(caminho: str) -> sqlite3.Connection:
    c = sqlite3.connect(caminho, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("PRAGMA synchronous = FULL")
    return c


def _integro(caminho: str) -> bool:
    try:
        c = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True, timeout=5)
        try:
            ok = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            c.execute("SELECT COUNT(*) FROM itens").fetchone()
            return ok
        finally:
            c.close()
    except sqlite3.Error:
        return False


# ======================================================= cópias de segurança
def copiar_seguranca(motivo: str, arquivos=(ARQ_DB, ARQ_ESPELHO, "log.txt")) -> str | None:
    """Copia os arquivos do histórico para data/backups_historico/<data>_<motivo>/ e
    confere cada cópia por SHA-256. Retorna a pasta (ou None se não havia nada)."""
    pasta, db, _esp = _caminhos()
    existentes = [a for a in arquivos if os.path.exists(os.path.join(pasta, a))]
    if not existentes:
        return None
    destino = os.path.join(pasta, PASTA_COPIAS, f"{datetime.now():%Y%m%d-%H%M%S}_{motivo}")
    n = 1
    while os.path.exists(destino):
        n += 1
        destino = destino.rstrip("0123456789").rstrip("-") + f"-{n}"
    os.makedirs(destino)
    for a in existentes:
        origem = os.path.join(pasta, a)
        alvo = os.path.join(destino, a)
        if a == ARQ_DB:
            # Cópia consistente mesmo com o banco aberto (API de backup do SQLite)
            src, dst = sqlite3.connect(origem), sqlite3.connect(alvo)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            if not _integro(alvo):
                raise OSError(f"cópia do banco não passou na verificação: {alvo}")
        else:
            shutil.copy2(origem, alvo)
            if _sha256(origem) != _sha256(alvo):
                raise OSError(f"cópia diferente do original: {alvo}")
    return destino


def _rotacionar_copias():
    """Mantém só as últimas N cópias de rotina (as de migração/recuperação ficam)."""
    pasta, _db, _e = _caminhos()
    rotina = _mais_recentes_primeiro(glob.glob(os.path.join(pasta, PASTA_COPIAS, "*_rotina*")))
    for velha in rotina[MAX_COPIAS_ROTINA:]:
        shutil.rmtree(velha, ignore_errors=True)


# ============================================================== esquema
def _aplicar_esquema(conn: sqlite3.Connection, caminho: str | None):
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    if v > VERSAO_ESQUEMA:
        raise FalhaMigracao(f"banco de versão {v} é mais novo que este app (suporta até {VERSAO_ESQUEMA})")
    if v == VERSAO_ESQUEMA:
        return
    if caminho and v > 0:   # atualização de um banco existente: cópia antes
        copiar_seguranca(f"esquema_v{v}_para_v{VERSAO_ESQUEMA}")
    for alvo in range(v + 1, VERSAO_ESQUEMA + 1):
        conn.executescript("BEGIN;" + MIGRACOES[alvo] + f"PRAGMA user_version = {alvo}; COMMIT;")


def _mais_recentes_primeiro(caminhos: list[str]) -> list[str]:
    """Ordena pela data de modificação (não pelo nome: duas cópias no mesmo segundo
    ficam '..._rotina' e '..._rotina-2', e a ordem alfabética erraria qual é a mais nova)."""
    def chave(c):
        try:
            return (os.path.getmtime(c), c)
        except OSError:
            return (0.0, c)
    return sorted(caminhos, key=chave, reverse=True)


# ============================================== migração / recuperação (outro módulo)
# Implementadas em historico_recuperacao.py. Conflitos: API pública usada pela tela.
def _rec():
    """Módulo de migração/recuperação (importado sob demanda: ele usa este módulo)."""
    from core import historico_recuperacao
    return historico_recuperacao

def conflitos_pendentes() -> list[dict]:
    from core import historico_recuperacao as r
    return r.conflitos_pendentes()


def resolver_conflito(conflito_id: int, indice_versao: int) -> dict:
    from core import historico_recuperacao as r
    return r.resolver_conflito(conflito_id, indice_versao)


# ============================================================ inicialização
def inicializar(forcar: bool = False) -> dict:
    """Prepara o banco para a pasta de dados atual (uma vez). Nunca lança exceção:
    em caso de problema o app segue no modo legado (backup.json direto)."""
    global _iniciado_em
    with _lock:
        pasta, db, espelho = _caminhos()
        chave = (pasta, contexto.simular())
        if _iniciado_em == chave and not forcar:
            return status()
        _status.update(modo="nao_iniciado", avisos=[], migracao=None, recuperacao=None)
        if contexto.simular():
            # Simulação: NADA é gravado em disco (nem migração). O banco é montado em
            # memória a partir do historico.db ou do backup.json existentes.
            _status["modo"] = "sqlite"
            _iniciado_em = chave
            return status()
        try:
            if os.path.exists(db) and not _integro(db):
                _status["recuperacao"] = _rec()._recuperar(db, espelho, pasta)
                _status["avisos"].append("O banco do histórico estava danificado e foi recuperado: "
                                         + _status["recuperacao"]["resumo"])
                _log(f"Banco danificado recuperado: {_status['recuperacao']}")
            elif not os.path.exists(db):
                if os.path.exists(espelho):
                    _status["migracao"] = _rec()._migrar_da_v1(db, espelho, pasta)
                    _log(f"Migração do backup.json para SQLite concluída: {_status['migracao']}")
                else:
                    conn = _conectar(db)
                    try:
                        _aplicar_esquema(conn, None)
                    finally:
                        conn.close()
            conn = _conectar(db)
            try:
                _aplicar_esquema(conn, db)
            finally:
                conn.close()
            copiar_seguranca("rotina", arquivos=(ARQ_DB,))
            _rotacionar_copias()
            _status["modo"] = "sqlite"
            _iniciado_em = chave
            if not _status["migracao"]:
                # Logo após a migração o backup.json fica IDÊNTICO ao original (conferível);
                # ele passa a ser regravado como espelho a partir da próxima alteração.
                _atualizar_espelho()
        except Exception as e:  # noqa: BLE001 — qualquer erro: modo legado
            _status["modo"] = "legado"
            _status["avisos"].append(
                f"Não foi possível usar o banco do histórico ({e}). O app continua funcionando no "
                f"modo da versão anterior (backup.json); nada foi perdido.")
            _iniciado_em = chave
            _log(f"FALHOU ao preparar o histórico SQLite; modo legado ativo. Detalhe: {e}")
        return status()


def status() -> dict:
    return copy.deepcopy(_status)


def usando_sqlite() -> bool:
    inicializar()
    return _status["modo"] == "sqlite"


def fechar():
    """Esquece o estado em memória (usado em testes e ao trocar a pasta de dados)."""
    global _mem, _iniciado_em, _sessao_atual
    with _lock:
        if _mem is not None:
            _mem.close()
        _mem, _iniciado_em, _sessao_atual = None, None, None


@contextmanager
def _db():
    """Conexão pronta: arquivo (modo real) ou cópia em memória (simulação)."""
    global _mem
    inicializar()
    if _status["modo"] != "sqlite":
        raise ModoLegado("histórico SQLite indisponível (modo legado)")
    with _lock:
        if contexto.simular():
            if _mem is None:
                _mem = sqlite3.connect(":memory:", check_same_thread=False)
                _mem.row_factory = sqlite3.Row
                _pasta, db, espelho = _caminhos()
                if os.path.exists(db) and _integro(db):
                    src = sqlite3.connect(db)
                    try:
                        src.backup(_mem)
                    finally:
                        src.close()
                    _aplicar_esquema(_mem, None)
                else:
                    _aplicar_esquema(_mem, None)
                    if os.path.exists(espelho):
                        try:
                            with _mem:
                                _rec()._inserir_itens_v1(_mem, _rec()._ler_v1(espelho), _agora(), "simulação (do backup.json)")
                        except (FalhaMigracao, ValueError, OSError):
                            pass
            with _mem:
                yield _mem
            return
        _pasta, db, _e = _caminhos()
        conn = _conectar(db)
        try:
            with conn:
                yield conn
        finally:
            conn.close()


# ====================================================== espelho / exportação
def _atualizar_espelho():
    """Regrava backup.json (formato V1) com os itens ativos — legível e compatível."""
    if contexto.simular() or _status["modo"] != "sqlite":
        return
    _pasta, db, espelho = _caminhos()
    conn = _conectar(db)
    try:
        itens = {r["tweak_id"]: {"nome": r["nome"], "data": r["original_data"], "original": _dj(r["original"])}
                 for r in conn.execute("SELECT * FROM itens WHERE ativo = 1 ORDER BY tweak_id")}
    finally:
        conn.close()
    dados = {"versao": 1, "gerado_por": "historico.db (espelho automático)", "itens": itens}
    tmp = espelho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, espelho)


def exportar_json(destino: str | None = None) -> str:
    """Exporta TUDO (itens, sessões, operações, eventos, meta) para um JSON legível."""
    with _db() as c:
        def tabela(sql):
            return [dict(r) for r in c.execute(sql)]
        dados = {
            "exportado_em": _agora(), "versao_esquema": VERSAO_ESQUEMA,
            "simulacao": contexto.simular(),
            "meta": {r["chave"]: r["valor"] for r in c.execute("SELECT * FROM meta")},
            "itens": tabela("SELECT * FROM itens ORDER BY tweak_id"),
            "sessoes": tabela("SELECT * FROM sessoes ORDER BY id"),
            "operacoes": tabela("SELECT * FROM operacoes ORDER BY id"),
            "eventos": tabela("SELECT * FROM eventos ORDER BY id"),
            "conflitos_recuperacao": tabela("SELECT * FROM conflitos_recuperacao ORDER BY id"),
            "recuperacoes": tabela("SELECT * FROM recuperacoes ORDER BY id"),
        }
    for grupo in ("itens", "operacoes"):
        for r in dados[grupo]:
            for campo in ("original", "esperado", "antes", "depois"):
                if campo in r and isinstance(r[campo], str):
                    try:
                        r[campo] = json.loads(r[campo])
                    except ValueError:
                        pass
    if destino is None:
        pasta = os.path.join(contexto.pasta_dados(), "exportacoes")
        os.makedirs(pasta, exist_ok=True)
        destino = os.path.join(pasta, f"historico_{datetime.now():%Y%m%d-%H%M%S}.json")
    with open(destino, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    return destino


# ================================================================ itens
def item(tweak_id: str) -> dict | None:
    with _db() as c:
        r = c.execute("SELECT * FROM itens WHERE tweak_id = ?", (tweak_id,)).fetchone()
    if r is None:
        return None
    d = dict(r)
    d["original"], d["esperado"] = _dj(d["original"]), _dj(d["esperado"])
    return d


def tem_original(tweak_id: str) -> bool:
    i = item(tweak_id)
    return bool(i and i["ativo"])


def obter_original(tweak_id: str):
    i = item(tweak_id)
    return copy.deepcopy(i["original"]) if i and i["ativo"] else None


def salvar_original(tweak_id: str, nome: str, original) -> bool:
    """Guarda o original se ainda não houver um ATIVO (nunca sobrescreve)."""
    with _db() as c:
        r = c.execute("SELECT ativo FROM itens WHERE tweak_id = ?", (tweak_id,)).fetchone()
        if r is not None and r["ativo"]:
            return False
        agora = _agora()
        c.execute(
            "INSERT INTO itens (tweak_id, nome, original, original_data, ativo, estado, atualizado_em) "
            "VALUES (?,?,?,?,1,?,?) ON CONFLICT(tweak_id) DO UPDATE SET nome=excluded.nome, "
            "original=excluded.original, original_data=excluded.original_data, ativo=1, "
            "estado=excluded.estado, esperado=NULL, aplicado_em=NULL, atualizado_em=excluded.atualizado_em, "
            "observacao=NULL",
            (tweak_id, nome, _j(original), agora, DESCONHECIDO, agora))
    _atualizar_espelho()
    return True


def _atualizar(tweak_id: str, **campos):
    if not campos:
        return
    campos["atualizado_em"] = _agora()
    sets = ", ".join(f"{k} = ?" for k in campos)
    with _db() as c:
        c.execute(f"UPDATE itens SET {sets} WHERE tweak_id = ?", (*campos.values(), tweak_id))


@_tolerante
def marcar_aplicado(tweak_id: str, nome: str, esperado, requer_reinicio: bool):
    with _db() as c:
        existe = c.execute("SELECT 1 FROM itens WHERE tweak_id = ?", (tweak_id,)).fetchone()
        if existe is None:   # já estava otimizado antes do app: sem original para guardar
            c.execute("INSERT INTO itens (tweak_id, nome, original, ativo, estado, atualizado_em) "
                      "VALUES (?,?,NULL,1,?,?)", (tweak_id, nome, DESCONHECIDO, _agora()))
    _atualizar(tweak_id, nome=nome, ativo=1, estado=PENDENTE_REINICIO if requer_reinicio else APLICADA,
               esperado=_j(esperado), aplicado_em=_agora(), requer_reinicio=int(bool(requer_reinicio)),
               sessao_id=_sessao_atual, observacao=None)
    _atualizar_espelho()


@_tolerante
def marcar_falha(tweak_id: str, ainda_ha_o_que_desfazer: bool, mensagem: str):
    if item(tweak_id) is None:
        return
    _atualizar(tweak_id, estado=FALHOU, ativo=int(ainda_ha_o_que_desfazer), observacao=mensagem[:500])
    _atualizar_espelho()


@_tolerante
def marcar_revertido(tweak_id: str, observacao: str | None = None):
    if item(tweak_id) is None:
        return
    _atualizar(tweak_id, ativo=0, estado=REVERTIDA, esperado=None, observacao=observacao)
    _atualizar_espelho()


@_tolerante
def aceitar_externo(tweak_id: str):
    """O usuário decidiu manter a mudança feita fora do app: o app para de controlá-la.
    O original continua guardado no banco (consulta/exportação), mas sai do 'desfazer'."""
    _atualizar(tweak_id, ativo=0, estado=ACEITO, observacao="mudança externa aceita pelo usuário")
    _atualizar_espelho()


@_tolerante
def definir_estado(tweak_id: str, estado: str, observacao: str | None = None, esperado=..., ):
    campos = {"estado": estado, "observacao": observacao}
    if esperado is not ...:
        campos["esperado"] = _j(esperado)
    _atualizar(tweak_id, **campos)


def itens_ativos() -> dict:
    with _db() as c:
        linhas = c.execute("SELECT * FROM itens WHERE ativo = 1 ORDER BY aplicado_em DESC, tweak_id").fetchall()
    saida = {}
    for r in linhas:
        d = dict(r)
        d["original"], d["esperado"] = _dj(d["original"]), _dj(d["esperado"])
        d["data"] = d["original_data"]          # compatível com o formato da V1
        saida[d["tweak_id"]] = d
    return saida


# =============================================================== sessões
@_tolerante
def iniciar_sessao(origem: str, descricao: str, total: int) -> int:
    global _sessao_atual
    with _db() as c:
        cur = c.execute("INSERT INTO sessoes (inicio, origem, descricao, simulacao, total) VALUES (?,?,?,?,?)",
                        (_agora(), origem, descricao, int(contexto.simular()), total))
        _sessao_atual = cur.lastrowid
    return _sessao_atual


@_tolerante
def registrar_ponto(sessao_id: int, ponto_status: str, ponto_msg: str):
    with _db() as c:
        c.execute("UPDATE sessoes SET ponto_status = ?, ponto_msg = ? WHERE id = ?",
                  (ponto_status, ponto_msg[:500], sessao_id))


@_tolerante
def finalizar_sessao(sessao_id: int, status_final: str, ok: int = 0, falhas: int = 0):
    global _sessao_atual
    with _db() as c:
        c.execute("UPDATE sessoes SET fim = ?, status = ?, ok = ?, falhas = ? WHERE id = ?",
                  (_agora(), status_final, ok, falhas, sessao_id))
    if _sessao_atual == sessao_id:
        _sessao_atual = None



def listar_sessoes(limite: int = 30) -> list[dict]:
    with _db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM sessoes ORDER BY id DESC LIMIT ?", (limite,))]


def itens_ativos_da_sessao(sessao_id: int) -> list[str]:
    """Itens que ESTA sessão aplicou e que continuam ativos (o que 'desfazer a sessão' reverte)."""
    with _db() as c:
        return [r[0] for r in c.execute(
            "SELECT tweak_id FROM itens WHERE ativo = 1 AND sessao_id = ? ORDER BY tweak_id", (sessao_id,))]


# ============================================================= operações
def registrar_operacao(tweak_id: str, nome: str, acao: str, ok: bool, antes=None, depois=None,
                       mensagem: str = "", requer_reinicio: bool = False):
    try:
        with _db() as c:
            c.execute("INSERT INTO operacoes (sessao_id, data, tweak_id, nome, acao, ok, antes, depois, "
                      "mensagem, requer_reinicio, simulacao) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (_sessao_atual, _agora(), tweak_id, nome, acao, int(ok), _j(antes), _j(depois),
                       mensagem[:1000], int(requer_reinicio), int(contexto.simular())))
    except Exception as e:   # registrar não pode derrubar a operação em si
        _log(f"não foi possível registrar a operação de '{tweak_id}': {e}")


def operacoes(tweak_id: str | None = None, sessao_id: int | None = None, limite: int = 200) -> list[dict]:
    sql, args = "SELECT * FROM operacoes", []
    cond = []
    if tweak_id:
        cond.append("tweak_id = ?")
        args.append(tweak_id)
    if sessao_id:
        cond.append("sessao_id = ?")
        args.append(sessao_id)
    if cond:
        sql += " WHERE " + " AND ".join(cond)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limite)
    with _db() as c:
        return [dict(r) for r in c.execute(sql, args)]


# ======================================================= verificação de estados
def _inicio_do_windows() -> datetime:
    import ctypes
    ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return datetime.now() - timedelta(milliseconds=ctypes.windll.kernel32.GetTickCount64())


def verificar(mapa_tweaks: dict) -> dict:
    """Confere cada item ativo contra o sistema real e atualiza o estado.
    NUNCA altera o Windows: só lê e classifica. Retorna {id: item atualizado}."""
    ativos = itens_ativos()
    boot = _inicio_do_windows()
    for id_, it in ativos.items():
        t = mapa_tweaks.get(id_)
        estado, obs, novo_esperado = it["estado"], it["observacao"], ...
        if it["estado"] == CONFLITO_RECUPERACAO:
            continue   # aguarda a escolha do usuário; não é reclassificado
        if t is None:
            estado, obs = DESCONHECIDO, "Função não encontrada neste PC (ex.: programa desinstalado)."
        elif contexto.simular() and t._sim_aplicado is not None:
            # Na simulação nada muda no Windows: o estado que vale é o simulado.
            estado = APLICADA if t._sim_aplicado else REVERTIDA
            obs = "simulação (nada foi alterado no Windows)"
        else:
            try:
                atual = t.capturar()
            except Exception as e:
                atual, estado, obs = None, DESCONHECIDO, f"Não foi possível ler o estado: {e}"
            if atual is not None:
                esperado, original = it["esperado"], it["original"]
                requer = it["requer_reinicio"] if it["requer_reinicio"] is not None else int(t.requer_reinicio)
                pendente = bool(requer) and it["aplicado_em"] and \
                    datetime.fromisoformat(it["aplicado_em"]) > boot
                if esperado is None:
                    if t.esta_aplicado(atual):     # item migrado: registra o estado atual como referência
                        novo_esperado = atual
                        estado, obs = (PENDENTE_REINICIO if pendente else APLICADA), None
                    else:
                        estado = EXTERNO
                        obs = "Não está mais no estado que o app aplicou (mudado fora do app ou antes da V2)."
                elif t._iguais(atual, esperado):
                    estado, obs = (PENDENTE_REINICIO if pendente else APLICADA), None
                elif original is not None and t._iguais(atual, original):
                    estado, obs = EXTERNO, "Voltou ao valor original fora do app."
                else:
                    estado, obs = EXTERNO, "Alterado fora do app depois de aplicado."
        if estado != it["estado"] or obs != it["observacao"] or novo_esperado is not ...:
            definir_estado(id_, estado, obs, novo_esperado)
            it["estado"], it["observacao"] = estado, obs
            if novo_esperado is not ...:
                it["esperado"] = novo_esperado
    return ativos
