"""JOGOS (Etapa 5b) — série do gráfico, comparação de FPS antes × depois e a aba (simulação, PresentMon FALSO,
"jogo" falso). Sem jogo real, sem internet e sem alterar o Windows."""

import os
import subprocess
import sys
import time
from unittest import mock

from tests.base import TesteBase
from tests.test_jogos import FALSO, q

from core import contexto
from core.jogos import captura as C, comparacao as CMP, estatisticas as E, presentmon as PM
from core.jogos import registro as RJ


def cap(t, fps, low=None, sit="completa", comparavel=True, dur=60, driver="1.0", pm="2.6.0"):
    return {"t": t, "situacao": sit, "duracao_pedida": dur, "driver_gpu": driver, "pm_versao": pm,
            "resultado": {"fps_medio": fps, "low_1": low if low is not None else fps * 0.8, "low_01": None,
                          "comparavel": comparavel}}


class TestSerie(TesteBase):
    def test_reduz_e_guarda_o_pior_de_cada_trecho(self):
        quadros = [q(10.0)] * 1200
        quadros[700] = q(80.0)
        s = E.serie(quadros, pontos=100)
        self.assertLessEqual(len(s), 100)
        self.assertEqual(max(ms for _t, ms in s), 80.0)            # a travada não some
        self.assertEqual(E.serie([]), [])
        self.assertIn("serie", E.calcular(quadros))


class TestComparacaoFPS(TesteBase):
    def test_melhorou_acima_da_variacao(self):
        caps = [cap(1, 100), cap(2, 102), cap(3, 98), cap(11, 110), cap(12, 112), cap(13, 108)]
        r = CMP.comparar(caps, 10)
        fps = r["linhas"][0]
        # antes 100 (desvio 2), depois 110 (desvio 2): Δ = +10; limite = max(3, 2·√(4/3+4/3)) = 3,27
        self.assertEqual(fps["diferenca"], 10.0)
        self.assertEqual(fps["veredito"], "melhor")
        self.assertEqual(r["veredito"], "melhor")
        self.assertIn("+10,0 (+10,0%)", r["resumo"])

    def test_dentro_da_variacao_e_igual(self):
        caps = [cap(1, 100), cap(2, 106), cap(3, 94), cap(11, 102), cap(12, 108), cap(13, 96)]
        self.assertEqual(CMP.comparar(caps, 10)["veredito"], "igual")      # Δ +2 < 3% e < ruído

    def test_poucas_capturas_e_inconclusivo(self):
        r = CMP.comparar([cap(1, 100), cap(2, 100), cap(11, 150)], 10)
        self.assertEqual(r["veredito"], "inconclusivo")
        self.assertIn("1 antes", r["resumo"])
        self.assertIn("2 depois", r["resumo"])

    def test_so_entram_completas_marcadas_e_mesma_duracao(self):
        caps = [cap(1, 100), cap(2, 100), cap(3, 100), cap(4, 500, comparavel=False), cap(5, 500, sit="parcial"),
                cap(11, 100), cap(12, 100), cap(13, 100), cap(14, 500, dur=30)]
        r = CMP.comparar(caps, 10)
        self.assertEqual((r["n_antes"], r["n_depois"]), (3, 3))
        self.assertEqual(r["veredito"], "igual")

    def test_avisa_driver_diferente(self):
        caps = [cap(1, 100), cap(2, 100), cap(3, 100), cap(11, 120, driver="2.0"), cap(12, 120, driver="2.0"),
                cap(13, 120, driver="2.0")]
        self.assertTrue(any("driver" in a for a in CMP.comparar(caps, 10)["avisos"]))

    def test_sessoes_de_corte_so_com_algo_aplicado(self):
        sessoes = [{"id": 2, "inicio": "2026-12-14T10:00:00", "origem": "Otimizar ao máximo", "ok": 5, "simulacao": 0},
                   {"id": 1, "inicio": "2026-12-13T10:00:00", "origem": "Segura", "ok": 0, "simulacao": 0},
                   {"id": 3, "inicio": "2026-12-14T11:00:00", "origem": "x", "ok": 2, "simulacao": 1}]
        with mock.patch("core.historico.listar_sessoes", return_value=sessoes):
            r = CMP.sessoes_de_corte()
        self.assertEqual([s["id"] for s in r], [2])
        self.assertIn("Otimizar ao máximo", r[0]["texto"])


class TestCapturaComparavel(TesteBase):
    simular = False

    def test_marca_comparavel_e_serie_no_banco(self):
        alvo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], creationflags=C.CREATE_NO_WINDOW)
        try:
            with mock.patch.object(C, "_driver_gpu", return_value=None):
                r = C.capturar(alvo.pid, 2, pronto=PM.Pronto([sys.executable, FALSO, "--modo", "normal"], "9", "x", True),
                               admin=True, comparavel=True)
        finally:
            alvo.kill()
            alvo.wait()
        self.assertTrue(r["resultado"]["comparavel"])
        db = RJ.JogosDB()
        db.abrir()
        salvo = db.captura(r["id"])
        db.fechar()
        self.assertTrue(salvo["resultado"]["comparavel"])
        self.assertTrue(salvo["resultado"]["serie"])


class TestAbaJogos(TesteBase):
    simular = True

    def setUp(self):
        super().setUp()
        self.alvo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                     creationflags=C.CREATE_NO_WINDOW)
        self.pronto = PM.Pronto([sys.executable, FALSO, "--modo", "travadas", "--fps", "500"], "9.9.9", "abc", True)
        self.patches = [
            mock.patch.object(PM, "localizar", return_value=PM.Estado(True, "download", "x.exe", "9.9.9", "abc", True)),
            mock.patch.object(PM, "preparar_para_captura", return_value=self.pronto),
            mock.patch.object(C, "listar_processos", return_value={
                "processos": [{"pid": self.alvo.pid, "nome": "jogo.exe", "exe": None, "gpu_pct": 55.0}], "aviso": ""}),
            mock.patch.object(C, "_driver_gpu", return_value="1.0"),
            mock.patch("ui.pagina_jogos.ATRASO_S", 1),
        ]
        for p in self.patches:
            p.start()
        from ui.janela import App
        self.app = App(simular=True, admin=True, aba_inicial="jogos", diagnostico=False)

    def tearDown(self):
        self.app.destroy()
        for p in reversed(self.patches):
            p.stop()
        if self.alvo.poll() is None:
            self.alvo.kill()
        self.alvo.wait()
        super().tearDown()

    def esperar(self, cond, seg):
        fim = time.time() + seg
        while time.time() < fim:
            self.app.update()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def test_medir_mostra_resultado_grafico_e_historico(self):
        pg = self.app._paginas["jogos"]
        pg.montar_agora()
        self.assertTrue(self.esperar(lambda: pg._processos and str(pg._b_medir.cget("state")) == "normal", 20),
                        "jogo/PresentMon não apareceram")
        self.assertIn("jogo.exe", pg._op_proc.get())
        pg._dur.set("30 s")
        with mock.patch.object(C, "DURACOES", (30, 60, 120)):
            pg.medir()
            self.assertTrue(self.esperar(lambda: not pg._medindo, 90), "a captura não terminou")
        textos = []

        def coletar(w):
            for c in w.winfo_children():
                try:
                    textos.append(str(c.cget("text")))
                except Exception:
                    pass
                coletar(c)
        coletar(pg._res_corpo)
        self.assertIn("FPS médio", textos)
        self.assertTrue(any(t.startswith("jogo.exe") or "COMPLETA" in t or "PARCIAL" in t for t in textos), textos[:5])
        self.assertTrue(any(c.winfo_class() == "Canvas" for c in pg._res_corpo.winfo_children()), "sem gráfico")
        self.assertFalse(os.path.exists(os.path.join(contexto.pasta_dados(), RJ.ARQ)))   # simulação: nada em disco
        self.assertNadaBloqueado()

    def test_cancelar_antes_de_comecar(self):
        pg = self.app._paginas["jogos"]
        pg.montar_agora()
        self.assertTrue(self.esperar(lambda: str(pg._b_medir.cget("state")) == "normal", 20))
        with mock.patch("ui.pagina_jogos.ATRASO_S", 5):
            pg.medir()
            pg.cancelar()
            self.assertTrue(self.esperar(lambda: not pg._medindo, 10))
        self.assertIn("Cancelado", pg._lbl_medir.cget("text"))
