"""INTERFACE — abre a janela de verdade em modo simulação, monta todas as abas e
exercita os interruptores e as pendências. Nada é aplicado (sem confirmar diálogos)."""

import time

from tests.base import TesteBase


def _n_paginas():
    from ui.paginas import PAGINAS
    return len(PAGINAS)


def _aba(app, chave):
    """Abas são montadas sob demanda (sem pré-montagem): cria e monta já, sem trocar a aba visível."""
    pg = app._paginas.get(chave) or app._criar_pagina(chave)
    pg.montar_agora()
    return pg


class TestInterface(TesteBase):
    simular = True

    def setUp(self):
        super().setUp()
        from ui.janela import App
        self.app = App(simular=True, admin=False)
        self.app.geometry("1180x760+40+40")
        self.esperar(lambda: "dashboard" in self.app._paginas and _aba(self.app, "dashboard").pronta, 30)

    def tearDown(self):
        self.app.destroy()
        super().tearDown()

    def esperar(self, cond, seg):
        fim = time.time() + seg
        while time.time() < fim:
            self.app.update()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def test_todas_as_abas_abrem_rapido(self):
        from ui.paginas import PAGINAS
        for chave in [p[0] for p in PAGINAS] + ["dashboard"]:
            with self.subTest(chave):
                t = time.perf_counter()
                self.app.mostrar_pagina(chave)
                # update_idletasks = a troca desenhada na tela. (update() rodaria TODO o carregamento
                # progressivo da aba, que de propósito continua nos ciclos seguintes sem travar a tela.)
                self.app.update_idletasks()
                self.assertLess(time.perf_counter() - t, 0.5, "troca de aba lenta")
                self.assertEqual(self.app.pagina_atual, chave)
                self.assertTrue(self.esperar(lambda: self.app._paginas[chave].pronta, 10))

    # Critérios DEFINIDOS ANTES (correção do travamento na abertura): medidos 64–79 ms e 101 ms;
    # os limites têm margem de ~2,5x para variação da máquina, sem esconder uma regressão real.
    LIMITE_APARECER_MS = 200          # 1ª abertura de cada aba: título + "Carregando…" na tela
    LIMITE_BLOQUEIO_OCIOSO_MS = 250   # app parado: maior tempo sem a tela responder (batimento de 10 ms)

    def test_abertura_sem_pre_montagem_e_sem_travar(self):
        import time as _t
        from ui.paginas import PAGINAS
        batidas = []

        def batida():
            batidas.append(_t.perf_counter())
            self.app.after(10, batida)
        self.app.after(10, batida)
        self.esperar(lambda: False, 5)
        maior = max((b - a) * 1000 for a, b in zip(batidas, batidas[1:]))
        self.assertEqual(set(self.app._paginas), {"dashboard"}, "nenhuma aba deve ser pré-montada")
        self.assertLess(maior, self.LIMITE_BLOQUEIO_OCIOSO_MS, f"tela parada por {maior:.0f} ms com o app ocioso")
        for chave in [p[0] for p in PAGINAS if p[0] != "dashboard"]:
            with self.subTest(chave):
                t = _t.perf_counter()
                self.app.mostrar_pagina(chave)
                self.app.update_idletasks()
                ms = (_t.perf_counter() - t) * 1000
                self.assertLess(ms, self.LIMITE_APARECER_MS, f"{chave} levou {ms:.0f} ms para aparecer")
                self.assertTrue(self.esperar(lambda: self.app._paginas[chave].pronta, 5), f"{chave} não montou")
    def test_aplicar_bloqueado_enquanto_o_estado_e_lido(self):
        from unittest import mock
        pg = _aba(self.app, "segura")                    # monta o 1º lote de cards; estado ainda não lido
        self.app.mostrar_pagina("segura")
        primeiro = next(iter(pg._cards.values()))
        self.assertEqual(pg._estados, {})
        self.assertEqual(primeiro.switch.cget("state"), "disabled", "interruptor liberado sem saber o estado")
        primeiro._clicou()                               # mesmo forçando o clique: nada vira pendente
        self.assertEqual(pg._pendentes, {})
        self.assertTrue(self.esperar(lambda: pg._montado and pg._estados and not pg._carregando, 30))
        card = pg._cards["sugestoes_off"]
        self.assertEqual(card.switch.cget("state"), "normal")
        card.switch.toggle()
        self.app.update()
        self.assertEqual(pg._btn_aplicar.cget("state"), "normal")
        pg._carregando = True                            # estado sendo relido (ex.: a aba voltou a aparecer)
        pg._atualizar_botoes()
        self.assertEqual(pg._btn_aplicar.cget("state"), "disabled")
        self.assertIn("Lendo o estado atual", pg._btn_aplicar.cget("text"))
        with mock.patch("ui.pagina_tweaks.executar_mudancas") as executar:
            pg.aplicar()
            executar.assert_not_called()
        pg._carregando = False
        pg._atualizar_botoes()
        self.assertEqual(pg._btn_aplicar.cget("state"), "normal")
        pg.descartar()
        self.assertNadaBloqueado()
    def test_cards_batem_com_o_catalogo_e_estados_carregam(self):
        from core import catalogo, catalogo_agressivo
        for chave, lista in (("segura", catalogo.tweaks_seguros()),
                             ("agressiva", catalogo_agressivo.tweaks_agressivos())):
            pg = _aba(self.app, chave)
            self.app.mostrar_pagina(chave)
            self.assertTrue(self.esperar(lambda: pg._montado and pg._estados, 30), chave)
            for _g, t in lista:
                self.assertIn(t.id, pg._cards)
                self.assertIn(t.id, pg._estados)

    def test_interruptor_vira_pendente_e_descartar_limpa(self):
        pg = _aba(self.app, "segura")
        self.app.mostrar_pagina("segura")
        self.assertTrue(self.esperar(lambda: pg._montado and pg._estados, 30))
        card = pg._cards["sugestoes_off"]
        card.switch.toggle()
        self.app.update()
        self.assertIn("sugestoes_off", pg._pendentes)
        self.assertIn("(1)", pg._btn_aplicar.cget("text"))
        pg.descartar()
        self.assertEqual(pg._pendentes, {})
        self.assertNadaBloqueado()

    def test_dashboard_monta_cartoes_a_partir_das_fontes(self):
        pg = _aba(self.app, "visao")                     # o monitor fica em Hardware > Visão geral
        self.app.mostrar_pagina("visao")
        self.assertTrue(self.esperar(lambda: {"cpu", "ram", "app"} <= set(pg._cards_vivos), 30))
        self.assertTrue(self.esperar(lambda: "uptime" in pg._cards, 30))     # seção Sistema continua
        pg._alternar_sensores()
        self.app.update()
        self.assertTrue(pg._lbls_sens)
        self.assertTrue(pg.monitor.ativo)
        self.app.mostrar_pagina("segura")                                   # saiu do Dashboard: pausa
        self.assertFalse(pg.monitor.ativo)

    def test_historico_v2_mostra_itens_e_sessao_simulada(self):
        """Simulação: aplica 1 item por um lote e confere que o Histórico mostra a sessão e o item."""
        from core import aplicador, catalogo, historico
        livres = [t for t in catalogo.todos().values()
                  if (e := t.get_estado()).disponivel and e.aplicado is False]
        if not livres:
            self.skipTest("todos os itens já estão aplicados neste PC")
        t = livres[0]
        aplicador.executar_lote([(t, aplicador.APLICAR)], origem="Teste de interface")
        pg = _aba(self.app, "historico")
        self.app.mostrar_pagina("historico")
        self.assertTrue(self.esperar(lambda: not pg._carregando and t.id in pg._itens, 30))
        sessoes = historico.listar_sessoes()
        self.assertEqual(sessoes[0]["origem"], "Teste de interface")
        self.assertEqual(sessoes[0]["simulacao"], 1)
        self.assertIn("(1)", pg._btn_tudo.cget("text"))
        self.assertNadaBloqueado()

    def test_nenhuma_leitura_com_janela_minimizada_ou_outra_aba(self):
        pg = _aba(self.app, "visao")
        self.app.mostrar_pagina("visao")
        self.assertTrue(self.esperar(lambda: {"cpu", "ram"} <= set(pg._cards_vivos), 30))

        def total():
            return sum(e.leituras for e in pg.monitor.estados())

        n = total()
        self.esperar(lambda: False, 3)
        self.assertGreater(total(), n)                       # aberto: lendo

        self.app.iconify()
        self.esperar(lambda: False, 2)                       # tempo para o Dashboard notar
        n = total()
        self.esperar(lambda: False, 4)
        self.assertEqual(total(), n, "o monitor continuou lendo com a janela minimizada")
        self.assertFalse(pg.monitor.ativo)

        self.app.deiconify()
        self.esperar(lambda: False, 3)
        self.assertGreater(total(), n)                       # voltou a ler
        self.app.mostrar_pagina("limpeza")
        self.esperar(lambda: False, 1)
        n = total()
        self.esperar(lambda: False, 4)
        self.assertEqual(total(), n, "o monitor continuou lendo com o Dashboard oculto")

    # ------------------------------------------------------------ abas de hardware (etapa 3b)
    def test_abas_de_hardware_assinam_o_monitor_so_quando_visiveis(self):
        mon = _aba(self.app, "visao").monitor
        for chave in ("cpu", "gpu", "ram", "armazenamento", "rede"):
            with self.subTest(chave):
                self.app.mostrar_pagina(chave)
                self.esperar(lambda: False, 1.5)
                self.assertEqual(mon._assinantes, {chave}, "só a aba visível pode estar assinando")
        self.app.mostrar_pagina("limpeza")
        self.esperar(lambda: False, 0.5)
        self.assertEqual(mon._assinantes, set())
        self.assertFalse(mon.ativo)

    def test_cpu_mostra_uma_barra_por_nucleo_logico(self):
        import psutil
        pg = _aba(self.app, "cpu")
        self.app.mostrar_pagina("cpu")
        n = psutil.cpu_count(logical=True)
        self.assertTrue(self.esperar(lambda: len(pg._barras._barras) == n, 20),
                        f"esperava {n} barras, vieram {len(pg._barras._barras)}")
        self.assertIn(f"{n} núcleos lógicos", pg._lbl_nucleos.cget("text"))
        self.assertTrue(pg._lbl_termico.cget("text"))           # sempre diz algo (avaliado ou não, e por quê)

    def test_grafico_de_historico_le_o_metricas_db(self):
        from core import metricas
        agora = int(time.time() // 60 * 60)
        metricas.gravar([(agora - 60 * i, "cpu.uso", 10.0 + i, 5.0, 30.0 + i, 60) for i in range(1, 11)])
        pg = _aba(self.app, "cpu")
        self.app.mostrar_pagina("cpu")
        self.assertTrue(self.esperar(lambda: "cpu.uso" in pg._graficos, 20))
        g = pg._graficos["cpu.uso"]
        self.assertTrue(self.esperar(lambda: "maior pico 40 %" in g._rodape.cget("text"), 20),
                        g._rodape.cget("text"))
        self.esperar(lambda: False, 0.3)
        self.assertTrue(g._pontos, "nada foi desenhado")
        self.assertTrue(g._cv.find_withtag("rotulo_pico"), "o maior pico não foi marcado")
        pg._seg.set("7 dias"); pg._mudar_periodo("7 dias")
        self.assertTrue(self.esperar(lambda: g._dados and g._dados[1] == 7 * 86400, 20))
        self.assertEqual(g._dados[2], 3600)                       # 7 dias: 1 ponto por hora...
        self.assertEqual(max(p[3] for p in g._dados[0]), 40.0)     # ...e o pico continua 40
    def test_teste_de_rede_sem_pings_reais_e_falha_nao_trava_o_botao(self):
        from unittest import mock
        from core import detalhes
        pg = _aba(self.app, "rede")
        self.app.mostrar_pagina("rede")
        pg._gateways = ["192.168.0.1"]

        def falso(d, n=20, timeout_ms=1000):
            if d == "1.1.1.1":
                raise OSError("rede caiu")
            return detalhes.ResultadoPing(d, n, 20, [2.0] * 20)
        with mock.patch.object(detalhes, "testar_latencia", side_effect=falso) as m:
            pg._testar()
            self.assertTrue(self.esperar(lambda: pg._btn_teste.cget("text") == "Testar de novo", 15))
        self.assertEqual(sorted(c.args[0] for c in m.call_args_list), ["1.1.1.1", "192.168.0.1"])
        textos = [w.cget("text") for w in pg._tab_ping._linhas]
        self.assertIn("192.168.0.1", textos)
        self.assertTrue(any("falhou" in x and "rede caiu" in x for x in textos))


class TestTelaDeConflito(TesteBase):
    """Fluxo completo da tela de conflito de recuperação, gerado pelo caminho REAL da recuperação."""
    simular = False

    def test_conflito_aparece_bloqueia_e_e_resolvido_pela_janela(self):
        import json
        import os
        import time
        from unittest import mock
        import customtkinter as ctk
        from core import backup, contexto, historico
        from ui.janela import App

        p = contexto.pasta_dados()
        v1 = {"versao": 1, "itens": {
            "svc_maps": {"nome": "Gerenciador de Mapas", "data": "2026-11-17T21:25:31",
                         "original": {"existe": True, "inicio": "delayed-auto"}},
            "svc_retaildemo": {"nome": "RetailDemo", "data": "2026-11-17T21:25:31",
                               "original": {"existe": True, "inicio": "demand"}}}}
        json.dump(v1, open(os.path.join(p, "backup.json"), "w", encoding="utf-8"))
        historico.fechar(); historico.inicializar(forcar=True)
        historico.fechar(); historico.inicializar(forcar=True)          # cópia de rotina: 2 ativos
        historico.marcar_revertido("svc_maps")                           # depois da cópia
        historico.fechar()
        integro = historico._integro
        principal = os.path.normcase(os.path.join(p, "historico.db"))
        with mock.patch.object(historico, "_integro",
                               side_effect=lambda c: False if os.path.normcase(c) == principal else integro(c)):
            historico.inicializar(forcar=True)
        self.assertEqual([c["chave"] for c in historico.conflitos_pendentes()], ["svc_maps"])

        app = App(simular=False, admin=False, aba_inicial="historico")
        try:
            def esperar(cond, seg):
                fim = time.time() + seg
                while time.time() < fim:
                    app.update()
                    if cond():
                        return True
                    time.sleep(0.02)
                return False
            pg = _aba(app, "historico")
            self.assertTrue(esperar(lambda: not pg._carregando and "svc_maps" in pg._itens, 30))
            self.assertEqual(pg._itens["svc_maps"]["estado"], historico.CONFLITO_RECUPERACAO)
            self.assertNotIn("svc_maps", [t.id for t in pg._reversiveis()[0]])     # fora do "Desfazer tudo"
            escolhida = {}

            def escolher():
                d = next(w for w in app.winfo_children() if isinstance(w, ctk.CTkToplevel)
                         and w.title() == "Conflito de recuperação") if any(
                    isinstance(w, ctk.CTkToplevel) for w in app.winfo_children()) else None
                if d is None:                       # o diálogo é filho da página
                    d = next(w for w in pg.winfo_children() if isinstance(w, ctk.CTkToplevel))
                versoes = pg._conflitos["svc_maps"]["versoes"]
                escolhida["i"] = next(n for n, v in enumerate(versoes) if v["fonte"].startswith("banco danificado"))
                d._usar(escolhida["i"])
            app.after(800, escolher)
            pg._escolher_versao("svc_maps")
            self.assertIn("i", escolhida)
            self.assertTrue(esperar(lambda: not pg._carregando and "svc_maps" not in pg._itens, 30))
            self.assertEqual(historico.conflitos_pendentes(), [])
            self.assertFalse(backup.tem("svc_maps"))
            self.assertTrue(backup.tem("svc_retaildemo"))
        finally:
            app.destroy()
        self.assertNadaBloqueado()


class TestRobustez(TesteBase):
    """Sem o banco do histórico, o resto do app continua funcionando."""
    simular = False

    def test_sem_historico_dashboard_e_abas_funcionam(self):
        import time
        from unittest import mock
        from core import diagnostico, historico
        from ui.janela import App

        def legado(forcar=False):
            historico._status.update(modo="legado", avisos=["banco indisponível (teste)"])
            return historico.status()
        with mock.patch.object(historico, "inicializar", side_effect=legado):
            self.assertFalse(historico.usando_sqlite())
            self.assertTrue(diagnostico.coletar().sistema)          # diagnóstico não depende do banco
            app = App(simular=False, admin=False)
            try:
                fim = time.time() + 25
                pg = None
                app.mostrar_pagina("visao")
                while time.time() < fim:
                    app.update()
                    pg = app._paginas.get("visao")
                    if pg and pg.pronta and {"cpu", "ram"} <= set(pg._cards_vivos):
                        break
                    time.sleep(0.02)
                self.assertTrue({"cpu", "ram"} <= set(pg._cards_vivos))
                from ui.paginas import PAGINAS
                for chave in [p[0] for p in PAGINAS if p[0] != "dashboard"]:
                    app.mostrar_pagina(chave)
                    app.update()
                hist = _aba(app, "historico")
                fim = time.time() + 15
                while time.time() < fim and hist._carregando:
                    app.update()
                    time.sleep(0.02)
                self.assertFalse(hist._carregando)
            finally:
                app.destroy()
        historico._status.update(modo="nao_iniciado", avisos=[])
        historico.fechar()
        self.assertNadaBloqueado()


def _textos(w) -> list[str]:
    """Todos os textos visíveis dentro de um widget (recursivo)."""
    saida = []
    for c in w.winfo_children():
        try:
            txt = c.cget("text")
            if txt:
                saida.append(str(txt))
        except Exception:
            pass
        saida += _textos(c)
    return saida


class _BaseAbasIsoladas(TesteBase):
    """Abre o app em simulação SEM administrador, com o que for preciso trocado por dados falsos,
    e registra qualquer exceção na tela (Tk) ou nas threads (coletas)."""
    simular = True
    ABAS = ("cpu", "gpu", "ram", "armazenamento", "rede")

    def abrir(self):
        import threading
        from ui.janela import App
        self.erros = []
        self._hook_antigo = threading.excepthook
        threading.excepthook = lambda a: self.erros.append(("thread", a.exc_type, a.exc_value))
        self.app = App(simular=True, admin=False)
        self.app.report_callback_exception = lambda *a: self.erros.append(("tk",) + a[:2])
        self.app.geometry("1180x760+40+40")
        self.esperar(lambda: "dashboard" in self.app._paginas and _aba(self.app, "dashboard").pronta, 30)

    def fechar(self):
        import threading
        self.app.destroy()
        threading.excepthook = self._hook_antigo

    def esperar(self, cond, seg):
        fim = time.time() + seg
        while time.time() < fim:
            self.app.update()
            if cond():
                return True
            time.sleep(0.02)
        return False

    def visitar_todas(self, seg=4):
        for chave in self.ABAS:
            self.app.mostrar_pagina(chave)
            self.esperar(lambda: False, seg)


class TestAbasSemAdminEComFalhas(_BaseAbasIsoladas):
    def test_nenhuma_aba_quebra_quando_tudo_falha(self):
        from unittest import mock
        from core import detalhes, hardware, metricas

        def falha(*_a, **_k):
            raise PermissionError("acesso negado (simulado)")
        with mock.patch.object(hardware, "inventario", side_effect=falha), \
                mock.patch.object(detalhes, "processos", side_effect=falha), \
                mock.patch.object(detalhes, "saude_discos", return_value=([], "requer administrador")), \
                mock.patch.object(detalhes, "trim_ativo", return_value=(None, "requer administrador")), \
                mock.patch.object(detalhes, "volumes", side_effect=falha), \
                mock.patch.object(detalhes, "config_rede", side_effect=falha), \
                mock.patch.object(metricas, "consultar", side_effect=falha):
            self.abrir()
            try:
                self.visitar_todas()
                self.assertEqual(self.erros, [], "uma aba deixou escapar exceção")
                for chave in self.ABAS:
                    pg = _aba(self.app, chave)
                    with self.subTest(chave):
                        self.assertTrue(any("Não foi possível ler o inventário" in x for x in _textos(pg._info)))
                        self.assertTrue(pg._cards, "o monitor ao vivo deveria continuar")     # cartões ao vivo
                cpu = _aba(self.app, "cpu")
                self.app.mostrar_pagina("cpu")
                self.assertTrue(self.esperar(lambda: cpu._lbl_falha.winfo_manager() == "grid", 10))
                self.assertIn("acesso negado", cpu._lbl_falha.cget("text"))
                for g in cpu._graficos.values():
                    self.assertIn("Histórico indisponível", g._rodape.cget("text"))
                self.assertEqual(self.erros, [])
            finally:
                self.fechar()
        self.assertNadaBloqueado()


def _inventario_outros_fabricantes():
    from core.hardware import CPU, GPU, AdaptadorRede, Disco, Inventario, ModuloRAM
    return Inventario(
        cpu=CPU("Intel(R) Core(TM) i5-12400", "Intel", 6, 12, None),
        gpus=[GPU("AMD Radeon RX 7800 XT", "AMD", False, False, "PCI\\VEN_1002&DEV_747E", "31.0.24027.1012",
                  "2024-03-01", 16 * 2**30),
              GPU("Intel(R) UHD Graphics 730", "Intel", False, True, "PCI\\VEN_8086&DEV_4692"),
              GPU("Microsoft Basic Display Adapter", "Microsoft", True, None, "ROOT\\BasicDisplay")],
        ram_total=None,
        ram_modulos=[ModuloRAM(8 * 2**30, 3200, 2400, "Crucial", "CT8G4DFRA32A", "ChannelA-DIMM0"),
                     ModuloRAM(None, None, None, None, None, None)],
        discos=[Disco(0, "WDC WD10EZEX", "HDD", "SATA", 10**12, "Warning", ["D"]),
                Disco(1, "Pendrive", None, "USB", None, None, [])],
        rede=[AdaptadorRede("Wi-Fi", "Intel(R) Wi-Fi 6 AX201", None, False)],
        coletado_em=0.0)


def _inventario_minimo():
    from core.hardware import CPU, Inventario
    return Inventario(CPU(), [], None, [], [], [], 0.0, {"tudo": "WMI indisponível"})


class TestAbasOutrosFabricantes(_BaseAbasIsoladas):
    """O PC do teste é AMD + NVIDIA; aqui as abas recebem um PC Intel + AMD Radeon + Intel integrada,
    HDD com aviso de saúde, pendrive sem dados e Wi-Fi — e um PC sem nada identificado."""

    def _rodar(self, inv):
        from unittest import mock
        from core import detalhes, hardware
        with mock.patch.object(hardware, "inventario", return_value=inv), \
                mock.patch.object(detalhes, "saude_discos", return_value=([detalhes.SaudeDisco(0, None, None, 41000, 0, 0)],
                                                                           None)), \
                mock.patch.object(detalhes, "trim_ativo", return_value=(False, "")), \
                mock.patch.object(detalhes, "config_rede", return_value=detalhes.ConfigRede([], [])):
            self.abrir()
            try:
                self.visitar_todas(3)
                self.assertEqual(self.erros, [])
                return {k: " | ".join(_textos(_aba(self.app, k).conteudo)) for k in self.ABAS}
            finally:
                self.fechar()

    def test_intel_amd_radeon_hdd_e_wifi(self):
        txt = self._rodar(_inventario_outros_fabricantes())
        self.assertIn("Intel(R) Core(TM) i5-12400", txt["cpu"])
        self.assertIn("Clock nominal: não informado", txt["cpu"])
        self.assertIn("AMD Radeon RX 7800 XT", txt["gpu"])
        self.assertIn("integrada", txt["gpu"])
        self.assertIn("adaptador virtual/remoto", txt["gpu"])           # Basic Display reconhecido como virtual
        self.assertEqual(txt["gpu"].count("Abrir o site oficial de drivers"), 2)   # AMD e Intel; virtual não
        self.assertIn("abaixo dos 3200 MT/s", txt["ram"])                # 2400 configurado x 3200 do modelo
        self.assertIn("Warning", txt["armazenamento"])
        self.assertIn("não identificado", txt["armazenamento"])         # pendrive sem tipo
        self.assertIn("TRIM: DESATIVADO", txt["armazenamento"])
        self.assertIn("Wi-Fi", txt["rede"])
        self.assertIn("Gateway (roteador): nenhum", txt["rede"])

    def test_pc_sem_nada_identificado(self):
        txt = self._rodar(_inventario_minimo())
        self.assertIn("Modelo: não identificado", txt["cpu"])
        self.assertIn("Nenhuma placa de vídeo encontrada", txt["gpu"])
        self.assertIn("0 módulo(s)", txt["ram"])
        self.assertIn("nenhum adaptador físico encontrado", txt["rede"])


class TestDiagnosticoDanificadoNaoAfetaAsAbas(_BaseAbasIsoladas):
    """Etapa 4a: diagnostico.db ilegível + motor rodando numa thread enquanto todas as abas são usadas."""

    def test_abas_funcionam_com_o_banco_de_diagnosticos_danificado(self):
        import os
        import threading
        from core import contexto
        from core.inteligencia import registro as R
        from core.inteligencia.motor import Motor
        from tests import fabrica_pcs as F
        from ui.paginas import PAGINAS
        with open(os.path.join(contexto.pasta_dados(), R.ARQ), "wb") as arq:
            arq.write(b"arquivo danificado" * 300)
        resultado = {}

        def rodar():
            try:
                resultado["rel"] = Motor(R.Registro(simular=False)).avaliar(F.pc_gamer_saudavel())
            except Exception as e:                       # o teste falha se o motor estourar
                resultado["erro"] = e
        self.abrir()
        try:
            th = threading.Thread(target=rodar)
            th.start()
            for chave in [p[0] for p in PAGINAS]:
                self.app.mostrar_pagina(chave)
                self.esperar(lambda: False, 0.8)
            th.join(30)
            self.esperar(lambda: False, 1)
            self.assertEqual(self.erros, [])
            self.assertNotIn("erro", resultado)
            self.assertEqual(resultado["rel"].registro["modo"], "ok")       # recuperado
            self.assertTrue(resultado["rel"].recuperacao["arquivo_preservado"])
        finally:
            self.fechar()


class TestAbaRecomendacoes(_BaseAbasIsoladas):
    """Etapa 4b: aba Recomendações com dados simulados (o coletor real é trocado por um falso)."""

    def preparar(self, fatos, registro=None, aberturas=(1.0,)):
        from core.inteligencia.motor import Motor
        from core.inteligencia.registro import Registro
        from tests.test_inteligencia_servico import SistemaFalso
        self.abrir()
        srv = self.app.diagnostico
        srv.parar()                                    # nada de avaliação real em segundo plano
        reg = registro or Registro(simular=True)
        srv._coletor = SistemaFalso(fatos)
        for ab in aberturas:
            srv.motor = Motor(reg, abertura=ab)
            srv._executar(None)
        self.app.mostrar_pagina("recomendacoes")
        self.esperar(lambda: False, 0.8)
        return srv, _aba(self.app, "recomendacoes")

    def test_pc_sem_problemas_diz_isso_e_mostra_o_que_falta_verificar(self):
        from tests import fabrica_pcs as F
        f = F.pc_gamer_saudavel()
        f.metricas = {}
        try:
            _srv, pg = self.preparar(f)
            txt = " | ".join(_textos(pg._corpo))
            self.assertIn("Nenhum problema identificado nas", txt)
            self.assertIn("AINDA NÃO VERIFICADO", txt)
            self.assertIn("Pressão de memória comprometida", txt)
            self.assertNotIn("MERECE ATENÇÃO", txt)
            self.assertEqual(pg.cards, {})                       # nenhum cartão inventado
            self.assertEqual(self.app._botoes_nav["recomendacoes"].cget("text").count("("), 0)
            self.assertEqual(self.erros, [])
        finally:
            self.fechar()

    def test_problemas_cartoes_ignorar_e_detalhes(self):
        from tests.test_inteligencia_servico import pc_em_economia
        f = pc_em_economia()
        f.discos[0].saude = "Warning"
        try:
            srv, pg = self.preparar(f, aberturas=(1.0, 2.0))
            r13 = [k for k in pg.cards if k.startswith("R13")][0]
            self.assertIn("R20|energia", pg.cards)
            self.assertTrue(hasattr(pg.cards["R20|energia"], "btn_aplicar"))     # ajuste reversível existente
            srv.estado = "avaliando"                                             # reavaliando: não aplica
            pg.atualizar()
            self.assertEqual(pg.cards["R20|energia"].btn_aplicar.cget("state"), "disabled")
            from unittest import mock
            with mock.patch("ui.fluxo.executar_mudancas") as executar:
                pg.aplicar(pg.cards["R20|energia"].r)
                executar.assert_not_called()
            srv.estado = "pronto"
            pg.atualizar()
            self.assertEqual(pg.cards["R20|energia"].btn_aplicar.cget("state"), "normal")
            self.assertIn("(1)", self.app._botoes_nav["recomendacoes"].cget("text"))
            pg.cards[r13].alternar_detalhes()
            self.app.update()
            self.assertTrue(any("informado pelo dispositivo" in x for x in _textos(pg.cards[r13])))
            alvo = pg.cards[r13].r
            pg.decidir("ignorar", alvo, "já sei, troco semana que vem")
            self.assertTrue(srv.aguardar(10))
            self.esperar(lambda: r13 not in pg.cards, 5)
            self.assertNotIn(r13, pg.cards)
            txt = " | ".join(_textos(pg._corpo))
            self.assertIn("Ignoradas, adiadas e silenciadas (1)", txt)
            self.assertIn("Aviso (informado pelo Windows)", txt)      # ignorado, mas continua na área de saúde
            self.assertEqual(self.erros, [])
        finally:
            self.fechar()

    def test_banco_de_diagnosticos_indisponivel_avisa_e_recomenda_mesmo_assim(self):
        import os
        import sqlite3
        from core import contexto
        from core.inteligencia.registro import ARQ, Registro
        from tests import fabrica_pcs as F
        c = sqlite3.connect(os.path.join(contexto.pasta_dados(), ARQ))
        c.execute("PRAGMA user_version = 99")
        c.commit()
        c.close()
        f = F.pc_gamer_saudavel()
        f.discos[0].saude = "Unhealthy"
        try:
            _srv, pg = self.preparar(f, registro=Registro(simular=False))
            txt = " | ".join(_textos(pg._corpo))
            self.assertIn("Registro de diagnósticos indisponível", txt)
            self.assertTrue([k for k in pg.cards if k.startswith("R13")])   # o alerta crítico aparece
            for chave in ("dashboard", "cpu", "historico", "segura"):          # o resto do app segue normal
                self.app.mostrar_pagina(chave)
                self.esperar(lambda: False, 0.5)
            self.assertEqual(self.erros, [])
        finally:
            self.fechar()

    def test_abertura_do_app_nao_espera_o_diagnostico(self):
        import time as _t
        from ui.janela import App
        t0 = _t.perf_counter()
        app = App(simular=True, admin=False)
        dur = _t.perf_counter() - t0
        try:
            self.assertEqual(app.diagnostico.estado, "aguardando")      # nada foi coletado ainda
            self.assertIsNone(app.diagnostico.relatorio)
            self.assertLess(dur, 5.0)
        finally:
            app.destroy()
