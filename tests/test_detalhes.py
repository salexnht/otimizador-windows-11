"""UNIDADE — coletas sob demanda (core.detalhes) e histórico de métricas (core.metricas).

Nada aqui envia pings, abre PowerShell ou lê sensores: entradas são textos/objetos falsos.
O metricas.db usado é o da pasta de dados TEMPORÁRIA dos testes (isolamento automático).
"""

import os
from unittest import mock

from tests.base import TesteBase
from tests.test_monitor import FonteFalsa, Relogio, rodar

from core import contexto, detalhes, historico, metricas
from core.hardware import ModuloRAM
from core.monitor import Monitor

PING_PT = """
Disparando 1.1.1.1 com 32 bytes de dados:
Resposta de 1.1.1.1: bytes=32 tempo=12ms TTL=57
Resposta de 1.1.1.1: bytes=32 tempo=20ms TTL=57
Esgotado o tempo limite do pedido.
Resposta de 1.1.1.1: bytes=32 tempo=14ms TTL=57

Estatísticas do Ping para 1.1.1.1:
    Pacotes: Enviados = 4, Recebidos = 3, Perdidos = 1 (25% de perda),
"""
PING_EN = """
Reply from 192.168.0.1: bytes=32 time<1ms TTL=64
Reply from 192.168.0.1: bytes=32 time=2ms TTL=64
Request timed out.
Reply from 192.168.0.10: Destination host unreachable.
"""


class TestPing(TesteBase):
    def test_interpreta_saida_em_portugues(self):
        recebidos, tempos = detalhes.interpretar_ping(PING_PT, 4)
        self.assertEqual((recebidos, tempos), (3, [12.0, 20.0, 14.0]))
        # "Esgotado o tempo limite" NÃO pode ser confundido com uma resposta

    def test_interpreta_saida_em_ingles_e_inacessivel_nao_conta(self):
        recebidos, tempos = detalhes.interpretar_ping(PING_EN, 4)
        self.assertEqual((recebidos, tempos), (2, [1.0, 2.0]))

    def test_perda_media_e_jitter(self):
        r = detalhes.ResultadoPing("x", 4, 3, [12.0, 20.0, 14.0])
        self.assertAlmostEqual(r.perda_pct, 25.0)
        self.assertAlmostEqual(r.media_ms, 46 / 3)
        self.assertAlmostEqual(r.jitter_ms, (8 + 6) / 2)          # |20-12| e |14-20|

    def test_sem_respostas_nao_inventa_valores(self):
        r = detalhes.ResultadoPing("x", 20, 0, [])
        self.assertEqual(r.perda_pct, 100.0)
        self.assertIsNone(r.media_ms)
        self.assertIsNone(r.jitter_ms)
        self.assertIsNone(detalhes.ResultadoPing("x", 20, 1, [5.0]).jitter_ms)   # 1 resposta: sem jitter
        self.assertEqual(detalhes.ResultadoPing("x", 0, 0, []).perda_pct, 100.0)


class TestModulosRAM(TesteBase):
    def test_velocidade_do_codigo_do_modelo(self):
        for modelo, esperado in (("KF3200C16D4/16GX", 3200), ("CMK32GX4M2B3600C18", 3600),
                                 ("F5-6000J3038F16G", 6000), ("M378A2K43DB1-CTD", None), (None, None),
                                 ("CT16G4DFRA32A", None), ("ABC32000", None)):
            with self.subTest(modelo):
                self.assertEqual(detalhes._mhz_do_modelo(modelo), esperado)

    def test_abaixo_da_velocidade_do_modulo_vira_possibilidade_nao_conclusao(self):
        mods = [ModuloRAM(16 * 2**30, 2133, 2133, "Kingston", "KF3200C16D4/16GX", "A1"),   # XMP desligado?
                ModuloRAM(16 * 2**30, 3200, 3200, "Kingston", "KF3200C16D4/16GX", "A2"),   # ok
                ModuloRAM(None, None, None, None, None, None)]                             # nada informado
        a = detalhes.analisar_modulos(mods)
        self.assertIn("abaixo", a[0].observacao)
        self.assertIn("Possível", a[0].observacao)
        self.assertEqual(a[0].mhz_do_modelo, 3200)
        self.assertIn("compatível", a[1].observacao)
        self.assertIsNone(a[2].observacao)            # sem dados: não opina
        self.assertIsNone(a[2].capacidade_gb)
        self.assertEqual(a[1].capacidade_gb, 16)


class _BaseMetricas(TesteBase):
    def fonte(self, minuto_inicial=1_700_000_040):
        """Monitor com relógio falso + gravação por minuto ligada a um relógio de parede falso."""
        r = Relogio()
        m = Monitor(relogio=r)
        m.registrar(FonteFalsa("cpu", r, valores={"cpu.uso": 42.0}))
        m.registrar(metricas.FonteHistoricoMetricas(m, relogio_parede=lambda: minuto_inicial + (r.t - 1000.0)))
        return m, r, minuto_inicial


class TestMetricasSimulacao(_BaseMetricas):
    simular = True

    def test_simulacao_fica_so_em_memoria(self):
        m, r, _ = self.fonte()
        rodar(m, r, 130)
        self.assertTrue(metricas.consultar("cpu.uso", 10 ** 10))
        self.assertFalse(os.path.exists(metricas.caminho()), "a simulação gravou metricas.db em disco")


class TestMetricas(_BaseMetricas):
    simular = False

    def test_grava_cada_ponto_no_seu_minuto_sem_perder_nenhum(self):
        m, r, t0 = self.fonte()
        rodar(m, r, 185)
        linhas = metricas.consultar("cpu.uso", 3600, agora=t0 + 185)
        self.assertTrue(os.path.exists(metricas.caminho()))
        self.assertTrue(os.path.normcase(metricas.caminho()).startswith(os.path.normcase(contexto.pasta_dados())))
        ts = [t for t, *_ in linhas]
        self.assertEqual(ts, sorted(set(ts)), "minutos repetidos")
        self.assertTrue(all(t % 60 == 0 for t in ts))
        for _t, media, minimo, maximo in linhas:
            self.assertEqual((media, minimo, maximo), (42.0, 42.0, 42.0))
        lidos = sum(1 for _ in m.serie("cpu.uso"))
        import sqlite3
        c = sqlite3.connect(metricas.caminho())
        gravados = c.execute("SELECT sum(n) FROM minuto WHERE id='cpu.uso'").fetchone()[0]
        c.close()
        # tudo o que foi lido depois que a gravação começou foi gravado (só o minuto em curso ainda não)
        self.assertGreaterEqual(gravados, lidos - 61)

    def test_mesmo_minuto_gravado_duas_vezes_e_mesclado(self):
        metricas.gravar([(600, "x", 10.0, 5.0, 20.0, 10)])
        metricas.gravar([(600, "x", 40.0, 1.0, 90.0, 30)])
        self.assertEqual(metricas.consultar("x", 10 ** 9, agora=700), [(600, 32.5, 1.0, 90.0)])

    def test_retencao_de_7_dias(self):
        agora = 1_999_999_980          # minuto inteiro, como os dados reais
        velho, novo = agora - 8 * 86400, agora - 6 * 86400
        metricas.gravar([(velho, "x", 1.0, 1.0, 1.0, 1), (novo, "x", 2.0, 2.0, 2.0, 1)])
        self.assertEqual(metricas.limpar_antigos(agora), 1)
        self.assertEqual([t for t, *_ in metricas.consultar("x", 30 * 86400, agora=agora)], [novo])

    def test_sem_banco_ainda_consulta_vazia_sem_criar_arquivo(self):
        self.assertEqual(metricas.consultar("cpu.uso", 3600), [])
        self.assertFalse(os.path.exists(metricas.caminho()))

    def test_falha_no_metricas_nao_afeta_monitor_nem_historico(self):
        os.makedirs(os.path.join(contexto.pasta_dados(), "ocupado"), exist_ok=True)
        invalido = os.path.join(contexto.pasta_dados(), "ocupado")          # uma PASTA no lugar do .db
        with mock.patch.object(metricas, "caminho", return_value=invalido):
            m, r, _ = self.fonte()
            rodar(m, r, 10)
            est = {e.id: e for e in m.estados()}
            self.assertEqual(est["historico_metricas"].status, "erro_preparo")
            self.assertEqual(est["cpu"].status, "ativa")
            self.assertGreater(est["cpu"].leituras, 5)
            historico.inicializar(forcar=True)
            self.assertTrue(historico.usando_sqlite(), "o histórico de alterações dependeu do metricas.db")
        historico.fechar()

    # ------------------------------------------------------------ etapa 3b (ajustes)
    def test_banco_da_versao_anterior_e_migrado_sem_perder_dados(self):
        import sqlite3
        c = sqlite3.connect(metricas.caminho())          # formato da 1ª versão (com rowid, sem user_version)
        c.execute("CREATE TABLE minuto (t INTEGER NOT NULL, id TEXT NOT NULL, media REAL, minimo REAL, "
                  "maximo REAL, n INTEGER, PRIMARY KEY (t, id))")
        c.executemany("INSERT INTO minuto VALUES (?,?,?,?,?,?)", [(60 * i, "cpu.uso", 10.0, 1.0, 50.0 + i, 30)
                                                                for i in range(100)])
        c.commit(); c.close()
        self.assertEqual(len(metricas.consultar("cpu.uso", 10 ** 9, agora=6000)), 100)
        c = sqlite3.connect(metricas.caminho())
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], metricas.VERSAO_ESQUEMA)
        ddl = c.execute("SELECT sql FROM sqlite_master WHERE name='minuto'").fetchone()[0]
        c.close()
        self.assertIn("WITHOUT ROWID", ddl)

    def test_agrupar_para_o_grafico_nunca_esconde_o_pico(self):
        linhas = [(600 + 60 * i, "cpu.uso", 10.0, 5.0, 12.0, 60) for i in range(60)]
        linhas[37] = (600 + 60 * 37, "cpu.uso", 14.0, 5.0, 99.0, 60)        # pico de 99% num único minuto
        metricas.gravar(linhas)
        agrupado = metricas.consultar("cpu.uso", 10 ** 9, agora=10 ** 5, balde_s=3600)
        self.assertEqual(len(agrupado), 2)                                    # minutos caem em 2 horas
        self.assertEqual(max(x[3] for x in agrupado), 99.0)                   # o pico continua lá
        self.assertEqual(min(x[2] for x in agrupado), 5.0)
        media_geral = sum(x[2] for x in linhas) / 60
        n_por_balde = {}
        for t, *_ in linhas:
            n_por_balde[t // 3600] = n_por_balde.get(t // 3600, 0) + 1
        ponderada = sum(m * n_por_balde[t // 3600] for t, m, *_ in agrupado) / 60
        self.assertAlmostEqual(ponderada, media_geral)                       # média ponderada, não "média de médias"

    def test_banco_danificado_e_guardado_e_recriado(self):
        with open(metricas.caminho(), "wb") as f:
            f.write(b"isto nao e um banco sqlite" * 100)
        metricas.gravar([(600, "x", 1.0, 1.0, 1.0, 1)])
        self.assertEqual(metricas.consultar("x", 10 ** 9, agora=700), [(600, 1.0, 1.0, 1.0)])
        guardados = [n for n in os.listdir(contexto.pasta_dados()) if n.startswith("metricas_danificado_")]
        self.assertEqual(len(guardados), 1, "o arquivo danificado deveria ter sido guardado, não apagado")

    def test_arquivo_apagado_com_o_app_aberto_e_recriado(self):
        metricas.gravar([(600, "x", 1.0, 1.0, 1.0, 1)])
        os.remove(metricas.caminho())
        metricas.gravar([(660, "x", 2.0, 2.0, 2.0, 1)])
        self.assertEqual(metricas.consultar("x", 10 ** 9, agora=700), [(660, 2.0, 2.0, 2.0)])
