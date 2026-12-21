"""MIGRAÇÃO EM CÓPIA — ensaio, numa CÓPIA dos dados reais, do que o app novo fará na
primeira abertura:
  • se ainda não houver historico.db: migração backup.json (V1) → SQLite;
  • se houver historico.db em versão antiga: atualização do esquema (com cópia antes).

Os arquivos reais (data/) são apenas LIDOS e copiados para a pasta temporária do teste.
Ao final confere-se que eles não mudaram (SHA-256) e que todos os itens ativos foram
preservados idênticos. O resultado é impresso para o relatório.
"""

import hashlib
import json
import os
import shutil
import sqlite3

from tests.base import PASTA_DADOS_REAL, TesteBase

from core import backup, contexto, historico


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


class TestMigracaoEmCopia(TesteBase):
    simular = False

    def test_ensaio_com_copia_dos_dados_reais(self):
        reais = {n: os.path.join(PASTA_DADOS_REAL, n) for n in ("backup.json", "log.txt", "historico.db")}
        reais = {n: p for n, p in reais.items() if os.path.exists(p)}
        if "backup.json" not in reais and "historico.db" not in reais:
            self.skipTest("não há dados reais neste computador")
        antes = {p: sha(p) for p in reais.values()}
        destino = contexto.pasta_dados()
        self.assertNotEqual(os.path.normcase(destino), PASTA_DADOS_REAL)
        for p in reais.values():
            shutil.copy2(p, destino)

        versao_antes, ativos_antes = None, None
        if "historico.db" in reais:
            c = sqlite3.connect(f"file:{reais['historico.db']}?mode=ro", uri=True)
            versao_antes = c.execute("PRAGMA user_version").fetchone()[0]
            ativos_antes = {r[0]: (json.loads(r[1]) if r[1] else None, r[2], r[3]) for r in c.execute(
                "SELECT tweak_id, original, original_data, estado FROM itens WHERE ativo = 1")}
            c.close()
        else:
            dados = json.load(open(reais["backup.json"], encoding="utf-8"))
            ativos_antes = {k: (v["original"], v.get("data"), None) for k, v in dados["itens"].items()}

        historico.fechar()
        st = historico.inicializar(forcar=True)
        self.assertEqual(st["modo"], "sqlite", st["avisos"])
        c = sqlite3.connect(os.path.join(destino, "historico.db"))
        versao_depois = c.execute("PRAGMA user_version").fetchone()[0]
        integridade = c.execute("PRAGMA integrity_check").fetchone()[0]
        c.close()
        self.assertEqual(versao_depois, historico.VERSAO_ESQUEMA)
        self.assertEqual(integridade, "ok")

        ativos = backup.listar()
        self.assertEqual(set(ativos), set(ativos_antes))
        for id_, (orig, data, estado) in ativos_antes.items():
            self.assertEqual(ativos[id_]["original"], orig, id_)
            self.assertEqual(ativos[id_]["data"], data, id_)
            if estado:
                self.assertEqual(ativos[id_]["estado"], estado, id_)     # a atualização não muda estados

        copias = os.listdir(os.path.join(destino, historico.PASTA_COPIAS))
        if versao_antes is not None and versao_antes < historico.VERSAO_ESQUEMA:
            self.assertTrue(any(f"esquema_v{versao_antes}_para_v" in n for n in copias), copias)

        for p, h in antes.items():
            self.assertEqual(sha(p), h, f"arquivo real alterado: {p}")

        print("\n----- ENSAIO EM CÓPIA DOS DADOS REAIS -----")
        if versao_antes is None:
            print(f"migração backup.json → SQLite: {st['migracao']['itens']} itens, "
                  f"{st['migracao']['eventos_log']} linhas do log")
        else:
            print(f"atualização do banco: versão {versao_antes} → {versao_depois} "
                  f"(cópia antes: {[n for n in copias if 'esquema' in n]})")
        print(f"itens ativos preservados: {len(ativos)} de {len(ativos_antes)} · integridade: {integridade}")
        for id_ in sorted(ativos):
            print(f"   ✔ {id_:28} {ativos[id_]['estado']:12} original idêntico")
        print("arquivos reais intactos (SHA-256): " + ", ".join(os.path.basename(p) for p in antes))
