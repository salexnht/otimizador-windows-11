"""Integração com o Hardware Analyzer: proteção de processos, filtro dos botões automáticos, veto no
núcleo dos ajustes, inicialização protegida e leitura segura do JSON. Tudo em simulação, com a trava ativa."""

import json
import os
import tempfile
from unittest import mock

from tests.base import TesteBase

from core import catalogo, hardware_analyzer as ha, otimizacao_maxima as OM, rotina


def doc(compat=None, processos=(), servicos=(), pdv=True):
    return {
        "contrato": {"versao": "1.0"},
        "compatibilidade": [{"otimizacao": i, "status": s, "politica": p, "recomendada": p == "pode_aplicar",
                             "justificativa": f"motivo de {i}"} for i, s, p in (compat or [])],
        "protecoes": {"modo_pdv_ativo": pdv,
                      "processos_nunca_fechar": [{"processo": x, "motivo": "Programa de caixa"} for x in processos],
                      "servicos_nunca_desativar": [{"servico": x, "motivo": "Spooler"} for x in servicos]},
        "dispositivo": {"rotulo": "Desktop", "confianca_rotulo": "alta"},
        "desempenho": {"classe_rotulo": "Muito fraco", "gargalos": []}, "perfil": {"nome": "Perfil B"},
    }


class TestSemAnalisador(TesteBase):
    def test_tudo_como_antes(self):
        self.assertIsNone(ha.decisao("widgets_off"))
        self.assertIsNone(ha.processo_protegido("syspdv.exe"))
        p = OM.planejar(admin=True)
        self.assertEqual(p.fora_pelo_analisador, [])

    def test_ajustes_de_caixa_nao_entram_sem_analisador(self):
        p = OM.planejar(admin=True)
        ids = {t.id for t in p.pendentes}
        for tid in ("usb_suspensao_seletiva_off", "suspensao_automatica_off_tomada", "desligar_disco_off_tomada"):
            self.assertNotIn(tid, ids)
        self.assertNadaBloqueado()


class TestFiltroDoLote(TesteBase):
    def test_so_entra_pode_aplicar(self):
        ha.definir_para_teste(doc([
            ("widgets_off", "compativel", "pode_aplicar"),
            ("plano_equilibrado", "compativel_com_ressalvas", "so_com_confirmacao"),
            ("mouse_sem_aceleracao", "desnecessaria", "nao_sugerir"),
            ("usb_suspensao_seletiva_off", "compativel", "pode_aplicar"),
        ]))
        p = OM.planejar(admin=True)
        ids = {t.id for t in p.pendentes}
        fora = {t.id: d["politica"] for t, d in p.fora_pelo_analisador}
        if catalogo.todos()["widgets_off"].get_estado().aplicado is False:
            self.assertIn("widgets_off", ids)
        for tid in ("plano_equilibrado", "mouse_sem_aceleracao"):
            if catalogo.todos()[tid].get_estado().aplicado is False:
                self.assertIn(tid, fora)
                self.assertNotIn(tid, ids)
        if catalogo.todos()["usb_suspensao_seletiva_off"].get_estado().aplicado is False:
            self.assertIn("usb_suspensao_seletiva_off", ids)      # recomendado → entra
        self.assertTrue(any("Hardware Analyzer" in a or "ficou de fora" in a or "não fazem diferença" in a
                            for a in p.avisos) or not fora)
        res = OM.executar(p)
        self.assertEqual(len(res["ajustes"]), len(p.pendentes))
        self.assertNadaBloqueado()


class TestVetoNoNucleo(TesteBase):
    def test_bloqueado_nao_aplica_mas_desfaz(self):
        t = catalogo.todos()["visual_reduzido"]
        r = t.aplicar()                                  # sem veto: aplica (simulação)
        self.assertTrue(r.ok, r.mensagem)
        ha.definir_para_teste(doc([("visual_reduzido", "potencialmente_prejudicial", "bloquear")]))
        r = t.desfazer()                                 # desfazer NUNCA é bloqueado
        self.assertTrue(r.ok, r.mensagem)
        r = t.aplicar()
        self.assertFalse(r.ok)
        self.assertIn("Hardware Analyzer", r.mensagem)
        self.assertFalse(t.get_estado().aplicado)
        self.assertNadaBloqueado()


class TestProcessosProtegidos(TesteBase):
    def test_rotina_nunca_fecha_o_caixa(self):
        ha.definir_para_teste(doc(processos=["syspdv.exe"]))
        self.assertTrue(rotina.protegido("syspdv.exe", r"C:\SysPDV\SysPDV.exe"))
        self.assertTrue(ha.processo_protegido("SysPDV"))         # sem .exe e com maiúsculas
        cfg = dict(rotina.PADRAO, fechar=[{"nome": "syspdv.exe", "rotulo": "SysPDV"}], limpar=[], dns=False,
                   ajustes=False)
        with mock.patch.object(rotina, "fechar_programas", side_effect=AssertionError("não pode tentar fechar")):
            r = rotina.executar(cfg, admin=True)
        self.assertTrue(any("Manter SysPDV aberto" in l[1] for l in r["linhas"]), r["linhas"])
        self.assertNadaBloqueado()

    def test_inicializacao_protegida(self):
        from core import inicializacao
        ha.definir_para_teste(doc(processos=["syspdv.exe"]))
        item = inicializacao.ItemInicializacao("SysPDV", r'"C:\SysPDV\SysPDV.exe" /min', "Registro (usuário)", True,
                                               "HKCU", r"Software\X\StartupApproved\Run", "SysPDV")
        self.assertIsNotNone(inicializacao.protecao(item))
        self.assertEqual(inicializacao.nota(item)[0], "aviso")
        r = inicializacao.StartupTweak(item).aplicar()
        self.assertFalse(r.ok)
        self.assertIn("protegido", r.mensagem)
        self.assertNadaBloqueado()


class TestLeituraDoJson(TesteBase):
    def _com_arquivo(self, conteudo):
        pasta = tempfile.mkdtemp(dir=self._tmp_base())
        os.makedirs(os.path.join(pasta, "saida"))
        open(os.path.join(pasta, "analisar.py"), "w").close()
        with open(os.path.join(pasta, "saida", "perfil_hardware.json"), "w", encoding="utf-8") as f:
            f.write(conteudo if isinstance(conteudo, str) else json.dumps(conteudo))
        return pasta

    def _tmp_base(self):
        from core import contexto
        return contexto.pasta_dados()

    def _ler(self, pasta):
        ha._estado.update(doc=None, mtime=None, arquivo=None, desativado=False)
        with mock.patch.object(ha, "_candidatas", lambda: [pasta]):
            return ha.carregar()

    def test_contrato_ok(self):
        self.assertIsNotNone(self._ler(self._com_arquivo(doc())))

    def test_contrato_de_outra_versao_e_ignorado(self):
        d = doc()
        d["contrato"]["versao"] = "2.0"
        self.assertIsNone(self._ler(self._com_arquivo(d)))

    def test_json_quebrado_e_ignorado(self):
        self.assertIsNone(self._ler(self._com_arquivo("{ isto não é json")))

    def tearDown(self):
        ha.definir_para_teste(None)
        super().tearDown()


class TestAjustesDeCaixa(TesteBase):
    def test_existem_e_marcados(self):
        grupos = {t.id: (g, t) for g, t in catalogo.tweaks_seguros()}
        for tid in ("usb_suspensao_seletiva_off", "suspensao_automatica_off_tomada", "desligar_disco_off_tomada"):
            g, t = grupos[tid]
            self.assertEqual(g, "Máquina de trabalho (caixa)")
            self.assertTrue(t.so_com_analisador)

    def test_aplicar_e_desfazer_em_simulacao(self):
        t = catalogo.todos()["usb_suspensao_seletiva_off"]
        e = t.get_estado()
        if not e.disponivel:
            self.skipTest("configuração não existe neste PC")
        self.assertTrue(t.aplicar().ok)
        self.assertTrue(t.get_estado().aplicado)
        self.assertTrue(t.desfazer().ok)
        self.assertNadaBloqueado()

    def test_trava_bloqueia_escrita_real_de_energia(self):
        from core import contexto
        from tests.base import EscritaBloqueada
        contexto.definir_simulacao(False)
        t = catalogo.todos()["desligar_disco_off_tomada"]
        if not t.get_estado().disponivel:
            self.skipTest("configuração não existe neste PC")
        try:
            r = t.aplicar()
            self.assertFalse(r.ok)
        except EscritaBloqueada:
            pass
        self.assertTrue(any("powercfg /setacvalueindex" in x.lower() for x in map(str, self.trava.tentativas)))
        self.trava.tentativas.clear()
        self._tentativas_antes = 0


class TestAnalisadorEmbutido(TesteBase):
    """O Otimizador.exe leva o HardwareAnalyzer.exe dentro; ele é copiado para a pasta de dados."""

    def test_sem_externo_usa_o_embutido(self):
        from core import contexto
        recursos = tempfile.mkdtemp(dir=contexto.pasta_dados())
        os.makedirs(os.path.join(recursos, "hardware_analyzer"))
        with open(os.path.join(recursos, "hardware_analyzer", ha.NOME_EXE), "wb") as f:
            f.write(b"MZ-falso")
        ha._estado.update(desativado=False)
        with mock.patch.object(ha, "_candidatas", lambda: []), \
                mock.patch.object(contexto, "PASTA_RECURSOS", recursos):
            p = ha.pasta()
            self.assertEqual(p, os.path.join(contexto.pasta_dados(), "Hardware Analyzer"))
            self.assertTrue(os.path.isfile(os.path.join(p, ha.NOME_EXE)))
            self.assertEqual(ha.pasta(), p)          # segunda vez: não recopia, mesma pasta
        ha._estado.update(desativado=True)

    def test_externo_tem_preferencia(self):
        externo = tempfile.mkdtemp()
        open(os.path.join(externo, "analisar.py"), "w").close()
        with mock.patch.object(ha, "_candidatas", lambda: [externo]):
            self.assertEqual(ha.pasta(), os.path.abspath(externo))

    def test_sem_nada_continua_sem_analisador(self):
        ha._estado.update(desativado=False)
        with mock.patch.object(ha, "_candidatas", lambda: []):
            self.assertIsNone(ha.pasta())   # rodando do código-fonte não há exe embutido
        ha._estado.update(desativado=True)


class TestTelaDaAnalise(TesteBase):
    """Ponte da tela: estado ao vivo e o botão "Analisar de novo"."""

    def test_estado_traz_campos_da_tela(self):
        from webui.ponte import Api
        ha.definir_para_teste(doc())
        e = Api(admin=True, diagnostico=False).analise_estado()
        for k in ("disponivel", "rodando", "segundos", "resultado", "protegidos"):
            self.assertIn(k, e)
        self.assertFalse(e["rodando"])

    def test_refazer_nos_testes_nao_roda_nada(self):
        from webui.ponte import Api
        ha.definir_para_teste(None)
        r = Api(admin=True, diagnostico=False).analise_refazer()
        self.assertFalse(r["iniciado"])
        self.assertFalse(ha._estado["rodando"])

    def test_sem_analisador_nao_fica_preso_em_rodando(self):
        ha._estado.update(desativado=False, rodando=True, inicio=1.0)
        ha._terminou.clear()
        with mock.patch.object(ha, "_candidatas", lambda: []):
            self.assertFalse(ha.analisar_agora())
        self.assertFalse(ha._estado["rodando"])
        self.assertTrue(ha._terminou.is_set())
        ha.definir_para_teste(None)


class TestQuandoAnalisar(TesteBase):
    DOC = {"inventario": {"cpu": "Intel(R) Celeron(R) CPU J1800 @ 2.41GHz", "placa": "Fabricante H81M-K"},
           "componentes": {"memoria": {"dados": {"total_gb": 3.9}}}}

    def test_mesmo_pc_nao_reanalisa(self):
        agora = {"cpu": "intel(r) celeron(r) cpu  j1800 @ 2.41ghz", "placa": "h81m-k", "ram_gb": 3.9}
        self.assertIsNone(ha.pc_mudou(self.DOC, agora))

    def test_pasta_copiada_de_outro_pc(self):
        agora = {"cpu": "amd ryzen 7 5800x3d 8-core processor", "placa": "rog strix b550-f gaming", "ram_gb": 63.9}
        self.assertIn("processador", ha.pc_mudou(self.DOC, agora))

    def test_troca_de_ram_e_placa(self):
        self.assertIn("memória", ha.pc_mudou(self.DOC, {"cpu": None, "placa": None, "ram_gb": 7.9}))
        self.assertIn("placa", ha.pc_mudou(self.DOC, {"cpu": None, "placa": "b450m", "ram_gb": None}))

    def test_leitura_falha_nao_e_mudanca(self):
        self.assertIsNone(ha.pc_mudou(self.DOC, {"cpu": None, "placa": None, "ram_gb": None}))

    def test_otimizar_espera_a_primeira_analise(self):
        import threading
        ha._estado["rodando"] = True
        ha._terminou.clear()
        def termina():
            ha.definir_para_teste(doc([("widgets_off", "compativel", "pode_aplicar")]))   # libera a espera
        threading.Timer(0.3, termina).start()
        p = OM.planejar(admin=True)
        self.assertFalse(any("ainda não terminou" in a for a in p.avisos))
        self.assertNadaBloqueado()

    def test_espera_com_limite(self):
        ha._estado["rodando"] = True
        ha._terminou.clear()
        try:
            self.assertFalse(ha.aguardar_analise(timeout=0.1))
        finally:
            ha.definir_para_teste(None)


class TestTipoMarcadoPeloUsuario(TesteBase):
    """Tela "Tipo deste PC": grava só tipo_aparelho e maquina_de_caixa no config do analisador."""

    def _pasta(self, cfg=None):
        from core import contexto
        pasta = tempfile.mkdtemp(dir=contexto.pasta_dados())
        open(os.path.join(pasta, "analisar.py"), "w").close()
        if cfg is not None:
            os.makedirs(os.path.join(pasta, "config"))
            with open(os.path.join(pasta, "config", "uso_trabalho.json"), "w", encoding="utf-8") as f:
                json.dump(cfg, f)
        return pasta

    def _gravar(self, pasta, tipo, caixa):
        ha._estado.update(doc=None, mtime=None, arquivo=None, desativado=False)
        try:
            with mock.patch.object(ha, "_candidatas", lambda: [pasta]), \
                    mock.patch.object(ha, "atualizar_em_segundo_plano") as reanalisa:
                ok = ha.definir_manual(tipo, caixa)
                lido = ha.ler_manual()
        finally:
            ha.definir_para_teste(None)
        with open(os.path.join(pasta, "config", "uso_trabalho.json"), encoding="utf-8") as f:
            return ok, lido, json.load(f), reanalisa

    def test_marca_nao_e_caixa_e_mantem_o_resto_do_config(self):
        pasta = self._pasta({"programas_protegidos": ["meucaixa.exe"], "maquina_de_caixa": None})
        ok, lido, cfg, reanalisa = self._gravar(pasta, "desktop", False)
        self.assertTrue(ok)
        self.assertEqual(lido, {"tipo": "desktop", "caixa": False})
        self.assertEqual(cfg["programas_protegidos"], ["meucaixa.exe"])
        self.assertIs(cfg["maquina_de_caixa"], False)
        reanalisa.assert_called_once_with(forcar=True)

    def test_automatico_volta_a_null(self):
        ok, lido, cfg, _ = self._gravar(self._pasta({"tipo_aparelho": "notebook", "maquina_de_caixa": True}), None, None)
        self.assertEqual(lido, {"tipo": None, "caixa": None})
        self.assertIsNone(cfg["tipo_aparelho"])
        self.assertIsNone(cfg["maquina_de_caixa"])

    def test_tipo_invalido_vira_automatico(self):
        _ok, lido, cfg, _ = self._gravar(self._pasta(), "maquina_virtual", "talvez")
        self.assertEqual(lido, {"tipo": None, "caixa": None})

    def test_ponte_converte_sim_nao(self):
        from webui.ponte import Api
        ha.definir_para_teste(doc(pdv=False))
        r = Api(admin=True, diagnostico=False).analise_tipo_salvar("notebook", "nao")
        self.assertTrue(r["ok"])
        self.assertEqual(ha.ler_manual(), {"tipo": "notebook", "caixa": False})
        e = ha.resumo()
        self.assertEqual(e["manual"], {"tipo": "notebook", "caixa": False})
        self.assertFalse(e["modo_pdv"])
        self.assertNadaBloqueado()