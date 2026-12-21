"""INTELIGÊNCIA — integridade do diagnostico.db: criação, migrações seguras, recuperação conservadora,
falhas no meio da gravação e independência do resto do app. Tudo na pasta de testes isolada."""

import glob
import hashlib
import json
import os
import sqlite3
from unittest import mock

from tests import fabrica_pcs as F
from tests.base import TesteBase

from core import contexto
from core.inteligencia import registro as R
from core.inteligencia.motor import Motor


def sha(caminho):
    with open(caminho, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class TestRegistroDiagnostico(TesteBase):
    simular = False

    def setUp(self):
        super().setUp()
        R._FALHA_TESTE = None

    def tearDown(self):
        R._FALHA_TESTE = None
        super().tearDown()

    def motor(self, abertura=1.0):
        return Motor(R.Registro(), abertura=abertura)

    def com_warning(self):
        f = F.pc_gamer_saudavel()
        f.discos[1].saude = "Warning"
        return f

    def test_cria_esquema_verificado_e_copia_de_rotina(self):
        m = self.motor()
        rel = m.avaliar(F.pc_gamer_saudavel())
        self.assertEqual(rel.registro["modo"], "ok")
        self.assertTrue(R.integro(m.registro.caminho))
        c = sqlite3.connect(m.registro.caminho)
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], R.VERSAO_ESQUEMA)
        c.close()
        m.registro.fechar()
        self.assertEqual(len(glob.glob(os.path.join(contexto.pasta_dados(), R.PASTA_COPIAS, "*_rotina"))), 0,
                         "banco novo e vazio não precisa de cópia")  # a 1ª cópia é feita na abertura seguinte
        m2 = self.motor(2.0)
        m2.avaliar(F.pc_gamer_saudavel())
        self.assertEqual(len(glob.glob(os.path.join(contexto.pasta_dados(), R.PASTA_COPIAS, "*_rotina"))), 1)

    def test_arquivo_ilegivel_e_preservado_e_recuperado_da_copia(self):
        m = self.motor()
        rel = m.avaliar(self.com_warning())
        chave = [r.chave for r in rel.recomendacoes if r.regra == "R13"][0]
        m.ignorar(chave, "já sei")
        m.registro.fechar()
        m2 = self.motor(2.0)
        m2.avaliar(self.com_warning())                                # faz a cópia de rotina (com a decisão)
        m2.registro.fechar()
        caminho = os.path.join(contexto.pasta_dados(), R.ARQ)
        with open(caminho, "wb") as f:
            f.write(b"lixo que nao e sqlite" * 500)
        sha_danificado = sha(caminho)
        m3 = self.motor(3.0)
        rel = m3.avaliar(self.com_warning())
        self.assertEqual(rel.registro["modo"], "ok")
        self.assertIn("recuperado", " ".join(rel.registro["avisos"]))
        preservado = rel.recuperacao["arquivo_preservado"]
        self.assertEqual(sha(preservado), sha_danificado, "o arquivo danificado não foi preservado intacto")
        self.assertTrue(rel.recuperacao["copia_usada"])
        self.assertTrue(rel.recuperacao["possiveis_perdas"])         # diz o que pode ter sido perdido
        self.assertTrue(os.path.exists(os.path.join(contexto.pasta_dados(), R.ARQ_RELATORIO)))
        self.assertEqual([r.chave for r in rel.ignoradas], [chave])   # a decisão voltou da cópia

    def test_recuperacao_soma_o_que_e_legivel_e_nao_apaga_decisoes(self):
        m = self.motor()
        rel = m.avaliar(self.com_warning())
        chave = [r.chave for r in rel.recomendacoes if r.regra == "R13"][0]
        m.registro.fechar()
        m2 = self.motor(2.0)
        m2.avaliar(self.com_warning())                                # cópia de rotina SEM a decisão
        m2.ignorar(chave, "decidido depois da cópia")
        m2.registro.fechar()
        caminho = os.path.join(contexto.pasta_dados(), R.ARQ)
        original = R.integro
        with mock.patch.object(R, "integro", side_effect=lambda c: False if os.path.normcase(c) ==
                               os.path.normcase(caminho) else original(c)):
            reg = R.Registro()
            reg.abrir()
        self.assertEqual(reg.status["modo"], "ok")
        self.assertGreaterEqual(reg.recuperacao["linhas_recuperadas_do_danificado"]["decisoes"], 1)
        self.assertEqual(reg.decisoes(chave)[-1]["motivo"], "decidido depois da cópia")
        self.assertTrue(all(reg.recuperacao["tabelas_lidas_por_completo"].values()))
        reg.fechar()

    def test_banco_de_versao_mais_nova_nao_e_tocado_e_o_motor_segue(self):
        caminho = os.path.join(contexto.pasta_dados(), R.ARQ)
        c = sqlite3.connect(caminho)
        c.execute("CREATE TABLE x (a)")
        c.execute("PRAGMA user_version = 99")
        c.commit()
        c.close()
        antes = sha(caminho)
        rel = self.motor().avaliar(self.com_warning())
        self.assertEqual(rel.registro["modo"], "indisponivel")
        self.assertIn("mais nova", " ".join(rel.registro["avisos"]))
        self.assertEqual(sha(caminho), antes)
        self.assertTrue([r for r in rel.recomendacoes if r.regra == "R13"])   # alerta crítico aparece mesmo assim
        self.assertIn("registro de diagnósticos indisponível", rel.mensagem)

    def test_migracao_que_falha_volta_atras_sem_perder_dados(self):
        m = self.motor()
        rel = m.avaliar(self.com_warning())
        chave = [r.chave for r in rel.recomendacoes if r.regra == "R13"][0]
        m.ignorar(chave)
        m.registro.fechar()
        caminho = os.path.join(contexto.pasta_dados(), R.ARQ)
        prox = R.VERSAO_ESQUEMA + 1                      # sempre "a próxima versão" que ainda não existe
        nova = dict(R.MIGRACOES)
        nova[prox] = "ALTER TABLE achados ADD COLUMN teste TEXT;"
        with mock.patch.object(R, "MIGRACOES", nova), mock.patch.object(R, "VERSAO_ESQUEMA", prox):
            R._FALHA_TESTE = f"migracao_{prox}"
            rel = self.motor(2.0).avaliar(self.com_warning())
            self.assertEqual(rel.registro["modo"], "indisponivel")
            R._FALHA_TESTE = None
        c = sqlite3.connect(caminho)
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], prox - 1)
        self.assertNotIn("teste", [r[1] for r in c.execute("PRAGMA table_info(achados)")])
        c.close()
        self.assertTrue(glob.glob(os.path.join(contexto.pasta_dados(), R.PASTA_COPIAS, f"*_antes_v{prox}")))
        reg = R.Registro()                                             # versão atual continua abrindo normal
        reg.abrir()
        self.assertEqual(reg.decisoes(chave)[-1]["decisao"], "ignorar")
        reg.fechar()
        with mock.patch.object(R, "MIGRACOES", nova), mock.patch.object(R, "VERSAO_ESQUEMA", prox):
            reg = R.Registro()                                          # migração sem falha: dados preservados
            reg.abrir()
            self.assertEqual(reg.status["modo"], "ok")
            self.assertEqual(reg.decisoes(chave)[-1]["decisao"], "ignorar")
            reg.fechar()

    def test_falha_ao_gravar_nao_deixa_metade_e_o_relatorio_sai(self):
        m = self.motor()
        m.avaliar(F.pc_gamer_saudavel())
        R._FALHA_TESTE = "salvar"
        rel = m.avaliar(self.com_warning())
        R._FALHA_TESTE = None
        self.assertTrue([r for r in rel.recomendacoes if r.regra == "R13"])
        self.assertTrue(any("não foi possível registrar" in a for a in rel.registro["avisos"]))
        c = sqlite3.connect(m.registro.caminho)
        n = c.execute("SELECT COUNT(*) FROM achados WHERE regra = 'R13'").fetchone()[0]
        c.close()
        self.assertEqual(n, 0, "gravação parcial: transação não foi desfeita")

    def test_preservar_falhou_entao_nada_e_alterado(self):
        caminho = os.path.join(contexto.pasta_dados(), R.ARQ)
        with open(caminho, "wb") as f:
            f.write(b"x" * 4096)
        antes = sha(caminho)
        R._FALHA_TESTE = "recuperar"
        rel = self.motor().avaliar(F.pc_gamer_saudavel())
        R._FALHA_TESTE = None
        self.assertEqual(rel.registro["modo"], "indisponivel")
        self.assertEqual(sha(caminho), antes)
        self.assertTrue(rel.tudo_certo)                               # o diagnóstico em si continua

    def test_historico_v2_nao_e_tocado(self):
        from core import historico
        historico.fechar()
        historico.inicializar(forcar=True)
        historico.fechar()
        db = os.path.join(contexto.pasta_dados(), "historico.db")
        antes = sha(db)
        m = self.motor()
        rel = m.avaliar(self.com_warning())
        m.ignorar([r.chave for r in rel.recomendacoes if r.regra == "R13"][0])
        m.registro.fechar()
        self.assertEqual(sha(db), antes)
        self.assertNadaBloqueado()

    def test_relatorio_de_recuperacao_e_json_legivel(self):
        caminho = os.path.join(contexto.pasta_dados(), R.ARQ)
        with open(caminho, "wb") as f:
            f.write(b"\x00" * 2048)
        self.motor().avaliar(F.pc_gamer_saudavel())
        with open(os.path.join(contexto.pasta_dados(), R.ARQ_RELATORIO), encoding="utf-8") as f:
            rel = json.load(f)
        self.assertIn("arquivo_preservado", rel)
        self.assertIn("não havia cópia de rotina para completar", rel["possiveis_perdas"])

    def test_migracao_real_v1_para_v2_preserva_decisoes(self):
        """Quem tem um diagnostico.db da 4a (v1) ganha as tabelas de ações/resultados sem perder nada."""
        caminho = os.path.join(contexto.pasta_dados(), R.ARQ)
        c = sqlite3.connect(caminho)
        c.executescript(R.MIGRACOES[1])
        c.execute("INSERT INTO decisoes (t, chave, decisao, motivo) VALUES (1, 'R12|x', 'ignorar', 'da 4a')")
        c.execute("PRAGMA user_version = 1")
        c.commit()
        c.close()
        reg = R.Registro()
        reg.abrir()
        self.assertEqual(reg.status["modo"], "ok")
        self.assertEqual(reg.decisoes("R12|x")[-1]["motivo"], "da 4a")
        self.assertEqual(reg.acoes(), [])
        reg.fechar()
        c = sqlite3.connect(caminho)
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 2)
        c.close()
        self.assertTrue(glob.glob(os.path.join(contexto.pasta_dados(), R.PASTA_COPIAS, "*_antes_v2")))
