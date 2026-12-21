"""Interface nova (WebView2): a ponte Python ↔ tela, sem abrir janela.

- toda chamada App.api.X do JavaScript existe na ponte (nenhum botão ligado a um método inexistente);
- os arquivos que o index.html carrega existem;
- os fluxos (otimizar agora, aplicar ajustes, limpeza, reparos, histórico, hardware) rodam em simulação e
  avisam a tela pelos eventos certos — com a trava de testes ligada (nada é escrito no sistema).
"""

import json
import os
import re
import threading
import time
import unittest

from tests.base import TesteBase

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(RAIZ, "web")


class JanelaFalsa:
    """Recebe os eventos que a ponte mandaria para a tela."""

    def __init__(self):
        self.eventos = []
        self._ev = threading.Condition()

    def evaluate_js(self, js):
        m = re.search(r"App\.evento\((.*)\)\s*$", js, re.S)
        if m:
            with self._ev:
                self.eventos.append(json.loads(m.group(1)))
                self._ev.notify_all()

    def destroy(self):
        pass

    def esperar(self, tipo, timeout=60):
        fim = time.time() + timeout
        with self._ev:
            while time.time() < fim:
                achados = [e for e in self.eventos if e["tipo"] == tipo]
                if achados:
                    return achados[-1]
                self._ev.wait(0.2)
        raise AssertionError(f"evento '{tipo}' não chegou; recebidos: {[e['tipo'] for e in self.eventos]}")


def _api(admin=True):
    from webui.ponte import Api
    api = Api(admin=admin, diagnostico=False)
    api._ev.janela = JanelaFalsa()
    return api


class TestArquivos(unittest.TestCase):
    def test_todas_as_chamadas_do_js_existem_na_ponte(self):
        from webui.ponte import Api
        usados = set()
        for raiz, _d, arqs in os.walk(os.path.join(WEB, "js")):
            for a in arqs:
                if a.endswith(".js"):
                    with open(os.path.join(raiz, a), encoding="utf-8") as f:
                        usados |= set(re.findall(r"App\.api\.([a-zA-Z_]\w*)", f.read()))
        self.assertTrue(usados)
        faltando = sorted(n for n in usados if n.startswith("_") or not callable(getattr(Api, n, None)))
        self.assertEqual(faltando, [], "métodos chamados pela tela que não existem na ponte")

    def test_index_carrega_arquivos_que_existem(self):
        with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
            html = f.read()
        refs = re.findall(r'(?:src|href)="([^"]+\.(?:js|css))"', html)
        self.assertGreaterEqual(len(refs), 10)
        for r in refs:
            self.assertTrue(os.path.isfile(os.path.join(WEB, r)), r)

    def test_todas_as_paginas_do_menu_existem(self):
        with open(os.path.join(WEB, "js", "app.js"), encoding="utf-8") as f:
            app = f.read()
        chaves = set(re.findall(r'chave: "(\w+)"', app)) | set(re.findall(r'\["(\w+)", "[^"]+"\]', app))
        registradas = set()
        for raiz, _d, arqs in os.walk(os.path.join(WEB, "js", "paginas")):
            for a in arqs:
                with open(os.path.join(raiz, a), encoding="utf-8") as f:
                    txt = f.read()
                registradas |= set(re.findall(r'App\.pagina\("(\w+)"', txt))
                registradas |= set(re.findall(r'^\s+(\w+): \{ titulo:', txt, re.M))       # hardware: uma por aba
                if "pagina(\"segura\"" in txt:
                    registradas |= {"segura", "agressiva"}
        self.assertEqual(sorted(chaves - registradas), [], "páginas do menu sem tela na interface nova")

    def test_ponte_nao_expoe_atributos_internos(self):
        from webui.ponte import Api
        publicos = [n for n in vars(Api) if not n.startswith("_")]
        self.assertNotIn("janela", publicos)
        self.assertIn("responder", publicos)


class TestPergunta(unittest.TestCase):
    def test_pergunta_espera_a_resposta_da_tela(self):
        from webui.eventos import Eventos
        ev = Eventos()
        ev.janela = JanelaFalsa()
        r = {}
        t = threading.Thread(target=lambda: r.setdefault("v", ev.perguntar("t", "x", "Sim", "Não")))
        t.start()
        p = ev.janela.esperar("pergunta", 5)
        self.assertTrue(t.is_alive())
        ev.responder(p["id"], True)
        t.join(5)
        self.assertTrue(r["v"])

    def test_fechar_a_janela_libera_quem_espera(self):
        from webui.eventos import Eventos
        ev = Eventos()
        ev.janela = JanelaFalsa()
        r = {}
        t = threading.Thread(target=lambda: r.setdefault("v", ev.perguntar("t", "x", "Sim", "Não")))
        t.start()
        ev.janela.esperar("pergunta", 5)
        ev.cancelar_todas()
        t.join(5)
        self.assertFalse(r["v"])


class TestPonte(TesteBase):
    simular = True

    def setUp(self):
        super().setUp()
        self.api = _api()

    def tearDown(self):
        self.api._desligar()
        super().tearDown()

    def test_info_e_resumo(self):
        i = self.api.info()
        self.assertTrue(i["simular"])
        self.assertIn("windows", i["rodape"])
        r = self.api.painel_resumo()
        for k in ("limpeza", "ajustes", "inicio", "programas", "disco", "diagnostico"):
            self.assertIn(k, r)
        self.assertGreater(r["ajustes"]["total"], 20)
        m = self.api.memoria()
        self.assertTrue(0 <= m["pct"] <= 100)

    def test_configurar_o_botao(self):
        self.assertFalse(self.api.rotina_carregar()["cfg"]["configurado"])
        self.assertEqual(self.api.otimizar_agora(), {"iniciado": False, "motivo": "configurar"})
        r = self.api.rotina_salvar({"fechar": [{"nome": "Teste.exe", "rotulo": "Teste", "forcar": True}],
                                    "limpar": ["temp_usuario"], "dns": False, "ajustes": False, "comparar": False})
        self.assertTrue(r["cfg"]["configurado"])
        self.assertEqual(r["cfg"]["fechar"], [{"nome": "teste.exe", "rotulo": "Teste", "forcar": True}])

    def test_otimizar_agora_emite_progresso_e_fim(self):
        self.api.rotina_salvar({"fechar": [], "limpar": [], "dns": True, "ajustes": False, "comparar": False})
        self.assertTrue(self.api.otimizar_agora()["iniciado"])
        fim = self.api._ev.janela.esperar("otimizar_fim")
        self.assertIsNone(fim["erro"])
        self.assertTrue(fim["simular"])
        self.assertTrue(self.api.otimizar_detalhes()["linhas"])
        self.assertNadaBloqueado()

    def test_ajustes_previa_e_aplicar(self):
        L = self.api.ajustes_listar("segura")
        ids = [t["id"] for g in L["grupos"] for t in g["itens"]]
        self.assertIn("finalizar_tarefa_barra", ids)
        est = self.api.ajustes_estados("segura")
        self.assertIn("modo_jogo", est["estados"])
        p = self.api.lote_previa("segura", [{"id": "modo_jogo", "aplicar": False}])
        self.assertTrue(p["simular"])
        self.assertEqual(p["itens"][0]["nome"], "Modo de Jogo ligado")
        self.assertTrue(self.api.lote_executar("segura", [{"id": "modo_jogo", "aplicar": False}], "teste")["iniciado"])
        fim = self.api._ev.janela.esperar("lote_fim")
        self.assertEqual((fim["ok"], fim["total"]), (1, 1))
        self.assertTrue(self.api.ajustes_listar("agressiva")["aviso"])
        self.assertNadaBloqueado()

    def test_limpeza_mede_e_simula(self):
        info = self.api.limpeza_info()
        self.assertTrue(any(a["id"] == "lixeira" for a in info["alvos"]))
        m = self.api.limpeza_medir()
        self.assertIn("temp_usuario", m["res"])
        ids = [i for i, x in m["res"].items() if x.get("n")]
        self.assertTrue(self.api.limpeza_executar(ids, False)["iniciado"])
        fim = self.api._ev.janela.esperar("limpeza_fim")
        self.assertTrue(fim["simular"])
        self.assertNadaBloqueado()

    def test_otimizar_ao_maximo_plano(self):
        p = self.api.otim_plano()
        self.assertIn("pendentes", p)
        self.assertEqual(self.api.otim_situacao()["fase"], "nenhuma")

    def test_reparo_simulado(self):
        lista = self.api.reparos_listar()
        self.assertTrue(any(r["id"] == "dns" for r in lista))
        self.assertTrue(self.api.reparo_executar("dns")["iniciado"])
        fim = self.api._ev.janela.esperar("reparo_fim")
        self.assertTrue(fim["simular"])
        self.assertNadaBloqueado()

    def test_historico_e_hardware(self):
        h = self.api.hist_ler()
        self.assertIsNone(h["erro"])
        self.assertIsInstance(h["itens"], list)
        v = self.api.hw_vivo("visao")
        self.assertIn("cards", v)
        self.assertIn("chips", self.api.hw_info("cpu"))
        self.api.hw_parar("visao")
        self.assertTrue(self.api.rec_ler()["desligado"])


class TestSemAdmin(TesteBase):
    simular = False

    def test_nada_e_alterado_sem_administrador(self):
        api = _api(admin=False)
        try:
            self.assertTrue(api.precisa_admin())
            self.assertEqual(api.lote_executar("segura", [{"id": "modo_jogo", "aplicar": False}]),
                             {"iniciado": False, "motivo": "admin"})
            api.rotina_salvar({"fechar": [], "limpar": [], "dns": True, "ajustes": False, "comparar": False})
            self.assertEqual(api.otimizar_agora(), {"iniciado": False, "motivo": "admin"})
            self.assertEqual(api.otim_executar(False)["motivo"], "admin")
        finally:
            api._desligar()
        self.assertNadaBloqueado()


if __name__ == "__main__":
    unittest.main()
