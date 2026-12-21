"""OTIMIZAR AO MÁXIMO + COMPARADOR ANTES × DEPOIS — sem alterar o Windows (simulação e pasta temporária).

• comparação: só conta como ganho o que passa do ruído da própria medição; boot de antes da otimização
  não vale como "depois"; avisos de PC em uso e de "antes" com PC ligado há muito tempo;
• medição com leitor falso (rápida) e cancelamento;
• estado: aplicado → precisa reiniciar → reiniciou → medir depois → concluída; simulação só em memória;
• plano/execução em simulação: aplica só os ajustes seguros pendentes e não apaga nenhum arquivo;
• tela: a aba abre, executa o fluxo completo em simulação e mostra a tabela.
"""

import os
import threading
import time
from unittest import mock

from tests.base import TesteBase

from core import catalogo, comparador as CP, contexto, limpeza, otimizacao_maxima as OM


def retrato(ram=8000.0, cpu=3.0, proc=250.0, desvio_ram=20.0, desvio_cpu=0.5, desvio_proc=1.0, n=60,
            servicos=120, boot=None, uptime=600, em_uso=0.0):
    return {"t": time.time(), "ram_mb": {"media": ram, "desvio": desvio_ram, "n": n},
            "cpu_pct": {"media": cpu, "desvio": desvio_cpu, "n": n},
            "processos": {"media": proc, "desvio": desvio_proc, "n": n}, "servicos": servicos,
            "boot": boot, "uptime_s": uptime, "em_uso_frac": em_uso, "espaco_livre": 10**11}


def linha(cmp, id_):
    return next(l for l in cmp["linhas"] if l["id"] == id_)


class TestComparacao(TesteBase):
    def test_ganho_so_acima_do_ruido(self):
        cmp = CP.comparar(retrato(), retrato(ram=7400.0, cpu=2.9, proc=230.0, servicos=110))
        self.assertEqual(linha(cmp, "ram_mb")["veredito"], "melhor")
        self.assertEqual(linha(cmp, "ram_mb")["diferenca"], -600.0)
        self.assertEqual(linha(cmp, "cpu_pct")["veredito"], "igual")        # 0,1 pp < mínimo de 0,5
        self.assertEqual(linha(cmp, "processos")["veredito"], "melhor")
        self.assertEqual(linha(cmp, "servicos")["veredito"], "melhor")
        self.assertIn("600 MB de RAM a menos", cmp["resumo"])
        self.assertIn("10 serviços a menos", cmp["resumo"])

    def test_ruido_grande_vira_sem_diferenca(self):
        # 100 MB de diferença, mas desvio de 400 MB com 4 amostras: erro = 2·√(400²/4·2) ≈ 566 MB
        cmp = CP.comparar(retrato(desvio_ram=400.0, n=4), retrato(ram=7900.0, desvio_ram=400.0, n=4))
        self.assertEqual(linha(cmp, "ram_mb")["veredito"], "igual")
        self.assertGreater(linha(cmp, "ram_mb")["limite_ruido"], 500)

    def test_piora_e_mostrada(self):
        cmp = CP.comparar(retrato(), retrato(ram=9000.0))
        self.assertEqual(linha(cmp, "ram_mb")["veredito"], "pior")
        self.assertEqual(cmp["resumo"], "nenhum ganho acima da variação normal da medição")

    def test_boot(self):
        apl = {"t": 1000.0}
        antes = retrato(boot={"t": 500.0, "boot_ms": 40000})
        self.assertEqual(linha(CP.comparar(antes, retrato(boot={"t": 2000.0, "boot_ms": 30000}), apl), "boot")
                         ["veredito"], "melhor")                       # −10 s > max(2 s, 4 s)
        self.assertEqual(linha(CP.comparar(antes, retrato(boot={"t": 2000.0, "boot_ms": 38500}), apl), "boot")
                         ["veredito"], "igual")                        # −1,5 s: variação normal
        cmp = CP.comparar(antes, retrato(boot={"t": 900.0, "boot_ms": 20000}), apl)
        self.assertEqual(linha(cmp, "boot")["veredito"], "indisponivel")  # registro de ANTES da otimização
        self.assertTrue(any("inicialização indisponível" in a for a in cmp["avisos"]))

    def test_limpeza_e_avisos(self):
        cmp = CP.comparar(retrato(uptime=5 * 3600, em_uso=0.5), retrato(uptime=300),
                          {"t": 1.0, "limpeza_bytes": 3 * 2**30, "limpeza_arquivos": 1200})
        self.assertEqual(linha(cmp, "limpeza")["veredito"], "melhor")
        self.assertIn("liberados", cmp["resumo"])
        self.assertTrue(any("em uso durante a medição do antes" in a for a in cmp["avisos"]))
        self.assertTrue(any("efeito do reinício" in a for a in cmp["avisos"]))

    def test_dados_ausentes_nao_inventam(self):
        a, b = retrato(servicos=None), retrato()
        a["ram_mb"] = {"media": None, "desvio": None, "n": 0}
        cmp = CP.comparar(a, b)
        self.assertEqual(linha(cmp, "ram_mb")["veredito"], "indisponivel")
        self.assertEqual(linha(cmp, "servicos")["veredito"], "indisponivel")

    def test_formatar(self):
        self.assertEqual(CP.formatar_valor(512.0, "MB"), "512 MB")
        self.assertEqual(CP.formatar_valor(2048.0, "MB"), "2,00 GB")
        self.assertEqual(CP.formatar_valor(3.25, "%"), "3,2%")
        self.assertEqual(CP.formatar_valor(None, "s"), "—")


class TestMedicao(TesteBase):
    def kw(self):
        return dict(intervalo_s=0.01, ler_boot=lambda: {"t": 1.0, "boot_ms": 30000}, ler_servicos=lambda: 99,
                    ler_espaco=lambda: 123)

    def test_media_desvio_e_uso(self):
        vals = iter([(10.0, 1000.0, 200.0, 60.0), (20.0, 1100.0, 202.0, 1.0), (30.0, 1200.0, 204.0, 60.0),
                     (40.0, 1300.0, 206.0, 60.0)])

        def ler():
            c, r, p, o = next(vals)
            return {"cpu_pct": c, "ram_mb": r, "processos": p, "ocioso_s": o}
        r = CP.medir(0.04, ler_amostra=ler, **self.kw())
        self.assertEqual(r["cpu_pct"]["media"], 25.0)
        self.assertEqual(r["ram_mb"]["n"], 4)
        self.assertEqual(r["em_uso_frac"], 0.25)
        self.assertEqual(r["servicos"], 99)
        self.assertEqual(r["boot"]["boot_ms"], 30000)

    def test_cancelar(self):
        ev = threading.Event()
        ev.set()
        self.assertIsNone(CP.medir(5, cancelar=ev, **self.kw()))

    def test_leitura_real_rapida(self):
        a = CP.amostra()
        self.assertGreater(a["ram_mb"], 0)
        self.assertGreater(a["processos"], 0)


class TestEstado(TesteBase):
    simular = False

    def ajustes(self, reinicio):
        return [{"id": "x", "nome": "X", "ok": True, "requer_reinicio": reinicio, "mensagem": ""}]

    def test_fluxo_completo_em_arquivo(self):
        self.assertEqual(CP.situacao()["fase"], CP.FASE_NENHUMA)
        d = CP.registrar_aplicacao(retrato(), self.ajustes(True), 1000, 3)
        boot = d["aplicacao"]["boot_time"]
        self.assertTrue(os.path.exists(os.path.join(contexto.pasta_dados(), CP.ARQ)))
        s = CP.situacao(boot_time_atual=boot)
        self.assertTrue(s["precisa_reiniciar"])
        self.assertFalse(s["pode_medir"])
        s = CP.situacao(boot_time_atual=boot + 3600)                # reiniciou
        self.assertTrue(s["reiniciou"])
        self.assertTrue(s["pode_medir"])
        d = CP.registrar_depois(retrato(ram=7000.0))
        self.assertEqual(d["fase"], CP.FASE_CONCLUIDA)
        self.assertEqual(CP.situacao()["fase"], CP.FASE_CONCLUIDA)
        self.assertEqual(linha(CP.situacao()["dados"]["comparacao"], "limpeza")["diferenca"], 1000)
        with self.assertRaises(ValueError):
            CP.registrar_depois(retrato())                          # nada aguardando
        CP.descartar()
        self.assertEqual(CP.situacao()["fase"], CP.FASE_NENHUMA)

    def test_sem_reinicio_mede_na_hora_e_sem_antes_nao_compara(self):
        d = CP.registrar_aplicacao(retrato(), self.ajustes(False), 0)
        self.assertTrue(CP.situacao(d["aplicacao"]["boot_time"])["pode_medir"])
        d = CP.registrar_aplicacao(None, self.ajustes(False), 0)
        s = CP.situacao(d["aplicacao"]["boot_time"])
        self.assertTrue(s["sem_antes"])
        self.assertFalse(s["pode_medir"])

    def test_simulacao_so_em_memoria(self):
        contexto.definir_simulacao(True)
        CP.registrar_aplicacao(retrato(), self.ajustes(False), 0)
        self.assertEqual(CP.situacao()["fase"], CP.FASE_APLICADA)
        self.assertFalse(os.path.exists(os.path.join(contexto.pasta_dados(), CP.ARQ)))


def alvos_temporarios(pasta):
    """Alvos de limpeza apontando para uma pasta do teste (nunca o %TEMP% real)."""
    alvos = []
    for id_ in OM.ALVOS_LIMPEZA:
        raiz = os.path.join(pasta, id_, "temp")
        os.makedirs(raiz, exist_ok=True)
        p = os.path.join(raiz, "velho.tmp")
        with open(p, "wb") as f:
            f.write(b"x" * 4096)
        os.utime(p, (time.time() - 3 * 86400,) * 2)
        alvos.append(limpeza.Alvo(id_, f"Temporários {id_}", "teste", [raiz], 86400))
    alvos.append(limpeza.Alvo("shader_directx", "Shaders", "teste", [os.path.join(pasta, "shader")], 30 * 86400))
    return alvos


class TestPlanoEExecucao(TesteBase):
    simular = True

    def test_simulacao_aplica_so_os_seguros_e_nao_apaga_nada(self):
        alvos = alvos_temporarios(os.path.join(contexto.pasta_dados(), "lixo"))
        with mock.patch.object(limpeza, "ALVOS", alvos):
            p = OM.planejar(admin=True)
            ids_seguros = {t.id for _g, t in catalogo.tweaks_seguros()}
            self.assertTrue({t.id for t in p.pendentes} <= ids_seguros)
            self.assertEqual([a.id for a, _m in p.limpeza], list(OM.ALVOS_LIMPEZA))   # sem shaders
            self.assertEqual(p.limpeza_arquivos, 2)
            res = OM.executar(p)
        self.assertEqual(len(res["ajustes"]), len(p.pendentes))
        self.assertTrue(all(a["ok"] for a in res["ajustes"]), res["ajustes"])
        for t in p.pendentes:
            self.assertTrue(t.get_estado().aplicado)                 # aplicado na simulação
        self.assertEqual(res["limpeza_bytes"], 0)                       # simulação: nada apagado
        for a in alvos[:2]:
            self.assertTrue(os.path.exists(os.path.join(a.pastas[0], "velho.tmp")))
        self.assertTrue(OM.planejar(admin=True).pendentes == [])        # 2ª vez: nada pendente
        self.assertNadaBloqueado()

    def test_sem_admin_temp_do_windows_fica_de_fora(self):
        contexto.definir_simulacao(False)
        alvos = alvos_temporarios(os.path.join(contexto.pasta_dados(), "lixo"))
        alvos[1].requer_admin = True
        with mock.patch.object(limpeza, "ALVOS", alvos), mock.patch.object(catalogo, "tweaks_seguros",
                                                                            return_value=[]):
            p = OM.planejar(admin=False)
        self.assertEqual([a.id for a, _m in p.limpeza], ["temp_usuario"])
        self.assertTrue(p.avisos)


class TestAbaOtimizar(TesteBase):
    simular = True

    def setUp(self):
        super().setUp()
        self._alvos = mock.patch.object(limpeza, "ALVOS", alvos_temporarios(os.path.join(contexto.pasta_dados(), "lixo")))
        self._alvos.start()
        self._boot = mock.patch.object(CP, "ultimo_boot", return_value=None)
        self._boot.start()
        from ui.janela import App
        self.app = App(simular=True, admin=False, aba_inicial="otimizar", diagnostico=False)

    def tearDown(self):
        self.app.destroy()
        self._boot.stop()
        self._alvos.stop()
        super().tearDown()

    def esperar(self, cond, seg):
        fim = time.time() + seg
        while time.time() < fim:
            self.app.update()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def test_fluxo_completo_na_tela(self):
        pg = self.app._paginas["otimizar"]
        pg.montar_agora()
        pg.DURACAO_S = 2
        self.assertTrue(self.esperar(lambda: pg._plano is not None, 30), "plano não carregou")
        self.assertIn("O que o botão faz agora", pg._lbl_plano.cget("text"))
        pg._executar(pg._plano, medir_antes=True)
        self.assertTrue(self.esperar(lambda: not pg._ocupado, 60), "otimização não terminou")
        s = CP.situacao()
        self.assertEqual(s["fase"], CP.FASE_APLICADA)
        self.assertIsNotNone(s["dados"]["antes"])
        pg.medir_depois()
        self.assertTrue(self.esperar(lambda: not pg._ocupado, 30), "medição do depois não terminou")
        self.assertEqual(CP.situacao()["fase"], CP.FASE_CONCLUIDA)
        textos = []

        def coletar(w):
            for c in w.winfo_children():
                try:
                    textos.append(str(c.cget("text")))
                except Exception:
                    pass
                coletar(c)
        coletar(pg._card_cmp)
        self.assertIn("RAM em uso com o PC parado", textos)
        self.assertIn("Resultado", textos)
        self.assertNadaBloqueado()

    def test_abre_na_aba_otimizar_depois_do_reinicio(self):
        d = CP.registrar_aplicacao(retrato(), [{"id": "x", "nome": "X", "ok": True, "requer_reinicio": True,
                                                "mensagem": ""}], 0)
        from ui.janela import App
        with mock.patch.object(CP.psutil, "boot_time", return_value=d["aplicacao"]["boot_time"] + 3600):
            self.assertEqual(App._aba_ao_abrir(["dashboard", "otimizar"]), "otimizar")
        self.assertEqual(App._aba_ao_abrir(["dashboard", "otimizar"]), "dashboard")   # ainda não reiniciou
