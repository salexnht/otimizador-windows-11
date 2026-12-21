"""Histórico V2 — migração da V1, recuperação CONSERVADORA de banco danificado e
resolução de conflitos. Separado de historico.py (que cuida do uso do dia a dia).

Usa os utilitários de historico.py por meio do módulo (h._conectar, h._integro...),
para que testes que substituem essas funções continuem valendo aqui.
"""

import glob
import json
import os
import shutil
import sqlite3
from datetime import datetime

from core import historico as h



# ====================================================== migração da V1 (JSON)
def _ler_v1(espelho: str) -> dict:
    with open(espelho, encoding="utf-8") as f:
        dados = json.load(f)
    if not isinstance(dados, dict) or not isinstance(dados.get("itens"), dict):
        raise h.FalhaMigracao("backup.json não tem a estrutura esperada")
    for id_, item in dados["itens"].items():
        if not isinstance(item, dict) or "original" not in item:
            raise h.FalhaMigracao(f"item '{id_}' do backup.json sem valor original")
    return dados


def _importar_log_legado(conn, pasta) -> int:
    arq = os.path.join(pasta, "log.txt")
    if not os.path.exists(arq):
        return 0
    n = 0
    with open(arq, encoding="utf-8", errors="replace") as f:
        for linha in f:
            linha = linha.rstrip("\n")
            if not linha.strip():
                continue
            partes = [p.strip() for p in linha.split(" | ", 3)]
            data, modo, funcao, texto = (partes + ["", "", "", ""])[:4]
            conn.execute("INSERT INTO eventos (data, modo, funcao, texto, legado) VALUES (?,?,?,?,1)",
                         (data, modo, funcao, texto if len(partes) >= 4 else linha))
            n += 1
    return n


def _inserir_itens_v1(conn, dados: dict, agora: str, observacao: str):
    for id_, item in dados["itens"].items():
        conn.execute(
            "INSERT INTO itens (tweak_id, nome, original, original_data, ativo, estado, "
            "aplicado_em, atualizado_em, observacao) VALUES (?,?,?,?,1,?,?,?,?)",
            (id_, item.get("nome", id_), h._j(item["original"]), item.get("data"), h.APLICADA,
             item.get("data"), agora, observacao))
        h._falhar_se("durante_insercao")


def _migrar_da_v1(db: str, espelho: str, pasta: str) -> dict:
    """Converte backup.json (V1) em historico.db. Só troca o arquivo no fim, depois
    de conferir tudo. Qualquer erro → nada muda (h.FalhaMigracao)."""
    dados = _ler_v1(espelho)
    copia = h.copiar_seguranca("migracao_v1", arquivos=(h.ARQ_ESPELHO, "log.txt"))
    h._falhar_se("depois_da_copia")
    tmp = db + ".migrando"
    for lixo in (tmp, tmp + "-journal"):
        if os.path.exists(lixo):
            os.remove(lixo)
    conn = h._conectar(tmp)
    try:
        h._aplicar_esquema(conn, None)
        agora = h._agora()
        with conn:
            _inserir_itens_v1(conn, dados, agora, "migrado do backup.json (V1)")
            n_log = _importar_log_legado(conn, pasta)
            info = {"migrado_de": "backup.json (V1)", "migrado_em": agora, "itens": len(dados["itens"]),
                    "eventos_log": n_log, "copia_seguranca": copia,
                    "sha256_backup_json": h._sha256(espelho)}
            for k, v in info.items():
                conn.execute("INSERT INTO meta (chave, valor) VALUES (?, ?)", (f"migracao.{k}", str(v)))
        h._falhar_se("antes_da_conferencia")
        # Conferência item a item: o original precisa ser IDÊNTICO ao do JSON.
        linhas = {r["tweak_id"]: r for r in conn.execute("SELECT * FROM itens")}
        if set(linhas) != set(dados["itens"]):
            raise h.FalhaMigracao("a lista de itens migrados não confere com o backup.json")
        for id_, item in dados["itens"].items():
            r = linhas[id_]
            if h._dj(r["original"]) != item["original"] or r["original_data"] != item.get("data"):
                raise h.FalhaMigracao(f"valor original de '{id_}' não confere após a migração")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise h.FalhaMigracao("integrity_check falhou no banco migrado")
    except BaseException:
        conn.close()
        for lixo in (tmp, tmp + "-journal"):
            if os.path.exists(lixo):
                os.remove(lixo)
        raise
    conn.close()
    try:
        h._falhar_se("antes_de_ativar")
        os.replace(tmp, db)
    except BaseException:
        for lixo in (tmp, tmp + "-journal"):
            if os.path.exists(lixo):
                os.remove(lixo)
        raise
    return info


# ============================================================ recuperação
TABELAS_REGISTRO = ("sessoes", "operacoes", "eventos")
TABELAS = ("itens", "sessoes", "operacoes", "eventos", "meta", "conflitos_recuperacao", "recuperacoes")


def _copias_do_banco() -> list[str]:
    """Cópias de segurança utilizáveis, mais recentes primeiro. NUNCA inclui os arquivos
    danificados preservados por recuperações anteriores (pastas *_banco_danificado)."""
    pasta, _db, _e = h._caminhos()
    todas = glob.glob(os.path.join(pasta, h.PASTA_COPIAS, "*", h.ARQ_DB))
    return h._mais_recentes_primeiro([c for c in todas
                                    if not os.path.basename(os.path.dirname(c)).endswith("_banco_danificado")])


def _ler_tabelas(caminho: str, linha_a_linha: bool) -> tuple[dict, dict]:
    """Lê o que for legível de um banco, SEM escrever nele. Retorna (dados, erros).
    Com linha_a_linha=True, tabelas que falham na leitura em bloco são lidas registro
    por registro, aproveitando tudo o que ainda estiver íntegro."""
    dados, erros = {}, {}
    try:
        c = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as e:
        return {}, {"*": f"arquivo ilegível: {e}"}
    try:
        c.row_factory = sqlite3.Row
        c.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
    except sqlite3.Error as e:
        c.close()          # sem isto o Windows não deixa mexer no arquivo depois
        return {}, {"*": f"arquivo ilegível: {e}"}
    try:
        for tab in TABELAS:
            try:
                dados[tab] = [dict(r) for r in c.execute(f"SELECT * FROM {tab}")]
                continue
            except sqlite3.Error as e:
                erro = str(e)
            if not linha_a_linha:
                erros[tab] = erro
                continue
            try:
                maximo = c.execute(f"SELECT MAX(rowid) FROM {tab}").fetchone()[0] or 0
            except sqlite3.Error:
                erros[tab] = erro
                continue
            linhas, ruins = [], 0
            for rid in range(1, min(maximo, 200_000) + 1):
                try:
                    r = c.execute(f"SELECT * FROM {tab} WHERE rowid = ?", (rid,)).fetchone()
                    if r is not None:
                        linhas.append(dict(r))
                except sqlite3.Error:
                    ruins += 1
            dados[tab] = linhas
            if ruins:
                erros[tab] = f"{erro}; {ruins} registro(s) ilegível(is)"
    finally:
        c.close()
    return dados, erros


def _versao(fonte: str, r: dict) -> dict:
    """Versão comparável de um item vinda de uma fonte (banco ou backup.json)."""
    original = r.get("original")
    if isinstance(original, str):
        try:
            original = json.loads(original)
        except ValueError:
            pass
    return {"fonte": fonte, "nome": r.get("nome"), "ativo": int(r.get("ativo", 1)),
            "original": original, "original_data": r.get("original_data", r.get("data")),
            "estado": r.get("estado"), "aplicado_em": r.get("aplicado_em", r.get("data")),
            "esperado": r.get("esperado"), "requer_reinicio": r.get("requer_reinicio"),
            "sessao_id": r.get("sessao_id")}


def _chave(v: dict):
    """O que precisa CONCORDAR entre fontes: se está ativo e qual é o original."""
    return (v["ativo"], json.dumps(v["original"], sort_keys=True) if v["ativo"] else None)


def _recuperar(db: str, espelho: str, pasta: str) -> dict:
    """Recuperação CONSERVADORA de um banco danificado.

    1. Copia o arquivo danificado (e -journal/-wal/-shm) para data/backups_historico/
       <data>_banco_danificado/ e confere a cópia (SHA-256) ANTES de qualquer coisa.
    2. Resgata do arquivo danificado tudo o que ainda for legível.
    3. Junta com a cópia íntegra mais recente e com o espelho backup.json.
       • Itens: se as fontes que conhecem o item CONCORDAM, ele é recuperado.
         Se DISCORDAM, nada é escolhido automaticamente (nem pela data): o item fica em
         "conflito de recuperação" — bloqueado para aplicar/desfazer — e as versões são
         guardadas para o usuário escolher no Histórico.
       • Sessões/operações/eventos: união das fontes; registros com o mesmo número e
         conteúdo diferente são anotados como divergentes no relatório.
    4. Monta o banco novo num arquivo temporário, confere a integridade e só então o
       coloca no lugar. Se algo falhar, nada é trocado (o app segue no modo legado).
    5. Grava um relatório (JSON) do que foi recuperado, de onde, e do que pode ter se perdido.
    """
    destino = os.path.join(pasta, h.PASTA_COPIAS, f"{datetime.now():%Y%m%d-%H%M%S}_banco_danificado")
    os.makedirs(destino, exist_ok=True)
    preservados = []
    for sufixo in ("", "-journal", "-wal", "-shm"):
        if os.path.exists(db + sufixo):
            alvo = os.path.join(destino, h.ARQ_DB + sufixo)
            shutil.copy2(db + sufixo, alvo)
            if h._sha256(db + sufixo) != h._sha256(alvo):
                raise OSError("a cópia do banco danificado não confere; recuperação cancelada")
            preservados.append(os.path.basename(alvo))
    h._falhar_se("recuperacao_depois_da_copia")

    resgate, erros_resgate = _ler_tabelas(db, linha_a_linha=True)
    copia_path = next((c for c in _copias_do_banco() if h._integro(c)), None)
    copia, _ = _ler_tabelas(copia_path, linha_a_linha=False) if copia_path else ({}, {})
    nome_copia = (f"cópia de {os.path.basename(os.path.dirname(copia_path))}" if copia_path else None)
    espelho_itens, espelho_ok = {}, False
    if os.path.exists(espelho):
        try:
            espelho_itens = _ler_v1(espelho)["itens"]
            espelho_ok = True
        except (h.FalhaMigracao, ValueError, OSError):
            pass

    rel = {"data": h._agora(), "arquivo_danificado_preservado_em": destino, "arquivos_preservados": preservados,
           "copia_usada": copia_path, "erros_no_resgate": erros_resgate,
           "itens": {"recuperados": [], "conflitos": []}, "registros": {}, "possiveis_perdas": []}

    # ---------------- itens
    fontes = []
    if "itens" in resgate:
        fontes.append(("banco danificado (resgate)", {r["tweak_id"]: r for r in resgate["itens"]}))
    if "itens" in copia:
        fontes.append((nome_copia, {r["tweak_id"]: r for r in copia["itens"]}))
    ids = set().union(*(f[1] for f in fontes)) | set(espelho_itens)
    itens_finais, conflitos = {}, []
    for id_ in sorted(ids):
        versoes = [_versao(nome, mapa[id_]) for nome, mapa in fontes if id_ in mapa]
        if espelho_ok:
            if id_ in espelho_itens:
                versoes.append(_versao("backup.json (espelho)", dict(espelho_itens[id_], ativo=1)))
            else:   # o espelho só lista itens ativos: ausência = "não ativo" segundo ele
                versoes.append({"fonte": "backup.json (espelho)", "nome": None, "ativo": 0, "original": None,
                                "original_data": None, "estado": "não consta no backup.json",
                                "aplicado_em": None, "esperado": None, "requer_reinicio": None, "sessao_id": None})
        chaves = {_chave(v) for v in versoes}
        nome = next((v["nome"] for v in versoes if v["nome"]), id_)
        if len(chaves) == 1:
            base = next(v for v in versoes if v["nome"] is not None)
            itens_finais[id_] = dict(base, nome=nome)
            rel["itens"]["recuperados"].append(
                {"id": id_, "fontes_concordantes": [v["fonte"] for v in versoes], "ativo": base["ativo"]})
        else:
            conflitos.append((id_, nome, versoes))
            rel["itens"]["conflitos"].append({"id": id_, "nome": nome, "versoes": versoes})

    # ---------------- registros (sessões, operações, eventos) e meta
    registros, divergentes = {}, []
    for tab in TABELAS_REGISTRO + ("conflitos_recuperacao", "recuperacoes"):
        por_id = {r["id"]: r for r in resgate.get(tab, [])}
        da_copia = 0
        for r in copia.get(tab, []):
            if r["id"] not in por_id:
                por_id[r["id"]] = r
                da_copia += 1
            elif por_id[r["id"]] != r:
                divergentes.append({"tabela": tab, "id": r["id"], "banco_danificado": por_id[r["id"]], nome_copia: r})
        registros[tab] = [por_id[k] for k in sorted(por_id)]
        rel["registros"][tab] = {"do_resgate": len(resgate.get(tab, [])), "da_copia": da_copia,
                                 "total": len(registros[tab])}
    rel["registros"]["divergentes_mantida_versao_do_banco_danificado"] = len(divergentes)
    meta = {r["chave"]: r["valor"] for r in copia.get("meta", [])}
    meta.update({r["chave"]: r["valor"] for r in resgate.get("meta", [])})

    for tab, erro in erros_resgate.items():
        if True:   # qualquer erro de leitura = possível perda naquela tabela
            alcance = "tudo" if tab == "*" else f"tabela '{tab}'"
            if copia_path:
                rel["possiveis_perdas"].append(
                    f"{alcance}: o que foi registrado depois da {nome_copia} e não pôde ser lido do banco "
                    f"danificado pode ter se perdido ({erro}).")
            else:
                rel["possiveis_perdas"].append(f"{alcance}: sem cópia íntegra para completar ({erro}).")

    # ---------------- monta o banco novo (temporário) e só então troca
    fontes_ok = {x["id"]: x["fontes_concordantes"] for x in rel["itens"]["recuperados"]}
    tmp = db + ".recuperando"
    for lixo in (tmp, tmp + "-journal"):
        if os.path.exists(lixo):
            os.remove(lixo)
    conn = h._conectar(tmp)
    try:
        h._aplicar_esquema(conn, None)
        agora = h._agora()
        with conn:
            for id_, v in itens_finais.items():
                conn.execute(
                    "INSERT INTO itens (tweak_id, nome, original, original_data, ativo, estado, esperado, "
                    "aplicado_em, requer_reinicio, sessao_id, atualizado_em, observacao) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (id_, v["nome"], h._j(v["original"]), v["original_data"], v["ativo"],
                     h.DESCONHECIDO if v["ativo"] else h.REVERTIDA,
                     v["esperado"] if isinstance(v["esperado"], str) else h._j(v["esperado"]),
                     v["aplicado_em"], v["requer_reinicio"], None, agora,
                     "recuperado; fontes concordantes: " + ", ".join(fontes_ok[id_])))
            for id_, nome, versoes in conflitos:
                conn.execute(
                    "INSERT INTO itens (tweak_id, nome, original, ativo, estado, atualizado_em, observacao) "
                    "VALUES (?,?,NULL,1,?,?,?)",
                    (id_, nome, h.CONFLITO_RECUPERACAO, agora,
                     "As fontes da recuperação discordam: escolha a versão correta no Histórico."))
                conn.execute("INSERT INTO conflitos_recuperacao (criado_em, tipo, chave, versoes) VALUES (?,?,?,?)",
                             (agora, "item", id_, h._j(versoes)))
            for tab in TABELAS_REGISTRO + ("conflitos_recuperacao", "recuperacoes"):
                for r in registros[tab]:
                    cols = list(r)
                    conn.execute(f"INSERT OR IGNORE INTO {tab} ({', '.join(cols)}) VALUES "
                                 f"({', '.join('?' * len(cols))})", [r[c] for c in cols])
            if not registros["eventos"]:
                rel["registros"]["eventos"]["do_log_txt"] = _importar_log_legado(conn, pasta)
            for k, v in meta.items():
                conn.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES (?, ?)", (k, v))
            conn.execute("INSERT INTO recuperacoes (data, relatorio) VALUES (?, ?)", (agora, h._j(rel)))
        h._falhar_se("recuperacao_antes_de_trocar")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise h.FalhaMigracao("o banco recuperado não passou na verificação de integridade")
    except BaseException:
        conn.close()
        for lixo in (tmp, tmp + "-journal"):
            if os.path.exists(lixo):
                os.remove(lixo)
        raise
    conn.close()
    try:
        for sufixo in ("-journal", "-wal", "-shm", ""):
            if os.path.exists(db + sufixo):
                os.remove(db + sufixo)          # já preservado (e conferido) em `destino`
        h._falhar_se("recuperacao_na_troca")
        os.replace(tmp, db)
    except BaseException:
        # Devolve o arquivo danificado ao lugar (da cópia conferida) e descarta o novo.
        for nome in preservados:
            original = os.path.join(pasta, nome)
            if not os.path.exists(original):
                shutil.copy2(os.path.join(destino, nome), original)
        if os.path.exists(tmp):
            os.remove(tmp)
        raise

    with open(os.path.join(destino, "relatorio_recuperacao.json"), "w", encoding="utf-8") as f:
        json.dump(rel, f, ensure_ascii=False, indent=2, default=str)
    n_ok, n_conf = len(rel["itens"]["recuperados"]), len(rel["itens"]["conflitos"])
    rel["resumo"] = (f"{n_ok} item(ns) recuperado(s) com fontes concordantes"
                     + (f"; {n_conf} item(ns) com CONFLITO aguardando sua escolha" if n_conf else "")
                     + (f"; possíveis perdas: {len(rel['possiveis_perdas'])}" if rel["possiveis_perdas"] else "")
                     + f". Arquivo danificado preservado e relatório salvo em {os.path.basename(destino)}.")
    return rel


# ======================================================= conflitos de recuperação
def conflitos_pendentes() -> list[dict]:
    with h._db() as c:
        linhas = c.execute("SELECT * FROM conflitos_recuperacao WHERE status = 'pendente' ORDER BY id").fetchall()
    saida = []
    for r in linhas:
        d = dict(r)
        d["versoes"] = h._dj(d["versoes"])
        saida.append(d)
    return saida


def resolver_conflito(conflito_id: int, indice_versao: int) -> dict:
    """O usuário escolheu qual versão vale. Nada é alterado no Windows: só o histórico."""
    with h._db() as c:
        r = c.execute("SELECT * FROM conflitos_recuperacao WHERE id = ? AND status = 'pendente'",
                      (conflito_id,)).fetchone()
        if r is None:
            raise ValueError("conflito não encontrado ou já resolvido")
        versoes = h._dj(r["versoes"])
        v = versoes[indice_versao]
        agora = h._agora()
        if v["ativo"]:
            c.execute("UPDATE itens SET original = ?, original_data = ?, ativo = 1, estado = ?, esperado = ?, "
                      "aplicado_em = ?, atualizado_em = ?, observacao = ? WHERE tweak_id = ?",
                      (h._j(v["original"]), v["original_data"], h.DESCONHECIDO,
                       v["esperado"] if isinstance(v["esperado"], str) else h._j(v["esperado"]),
                       v["aplicado_em"], agora, f"conflito resolvido pelo usuário: {v['fonte']}", r["chave"]))
        else:
            c.execute("UPDATE itens SET ativo = 0, estado = ?, esperado = NULL, atualizado_em = ?, observacao = ? "
                      "WHERE tweak_id = ?", (h.REVERTIDA, agora, f"conflito resolvido pelo usuário: {v['fonte']}",
                                             r["chave"]))
        c.execute("UPDATE conflitos_recuperacao SET status = 'resolvido', resolvido_em = ?, escolha = ? WHERE id = ?",
                  (agora, v["fonte"], conflito_id))
    h._atualizar_espelho()
    h._log(f"Conflito de recuperação de '{r['chave']}' resolvido pelo usuário: {v['fonte']}")
    return v
