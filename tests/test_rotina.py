"""Botão "Otimizar agora": configuração, fechar programas (processos FALSOS), execução simulada e o
botão no Painel. Nenhum programa real é fechado e nada do Windows é alterado."""

import json
import os
import time
from unittest import mock

import psutil

from tests.base import TesteBase

from core import contexto, rotina


class _Proc:
    def __init__(self, pid, nome="jogo-launcher.exe", rss=100 * 2 ** 20, exe=r"C:\Jogos\launcher.exe"):
        self.pid = pid
        self.info = {"pid": pid, "name": nome, "exe": exe, "memory_info": mock.Mock(rss=rss)}


class TestConfig(TesteBase):
    simular = False

    def test_padrao_salvar_e_ler(self):
        cfg = rotina.carregar()
        self.assertFalse(cfg["configurado"])
        self.assertEqual(cfg["fechar"], [])
        self.assertNotIn("lixeira", cfg["limpar"])
        self.assertNotIn("shader_nvidia", cfg["limpar"])
        cfg["fechar"] = [{"nome": "Discord.exe", "rotulo": "Discord", "forcar": True}]
        rotina.salvar(cfg)
        lido = rotina.carregar()
        self.assertTrue(lido["configurado"])
        self.assertEqual(lido["fechar"], [{"nome": "discord.exe", "rotulo": "Discord", "forcar": True}])

    def test_arquivo_estragado_volta_ao_padrao(self):
        os.makedirs(contexto.pasta_dados(), exist_ok=True)
        with open(os.path.join(contexto.pasta_dados(), rotina.ARQ), "w") as f:
            f.write("{quebrado")
        self.assertEqual(rotina.carregar()["fechar"], [])

    def test_simulacao_nao_grava_arquivo(self):
        contexto.definir_simulacao(True)
        rotina.salvar(dict(rotina.PADRAO, dns=False))
        self.assertFalse(os.path.exists(os.path.join(contexto.pasta_dados(), rotina.ARQ)))
        self.assertFalse(rotina.carregar()["dns"])


class TestFechar(TesteBase):
    simular = False

    def rodar(self, vivos_apos_pedido, visiveis_depois=(), forcar=False, procs=None, novos=()):
        """vivos_apos_pedido(procs) -> os que não fecharam com o pedido normal."""
        procs = procs or [_Proc(901), _Proc(902)]
        postados, mortos = [], []
        janelas = iter([[(11, 901, True), (12, 902, False)],                       # para pedir para fechar
                        [(13, pid, True) for pid in visiveis_depois]])             # quem ainda tem janela
        esperas = iter([([], vivos_apos_pedido(procs)), ([], [])])
        listagens = iter([procs, list(procs) + [_Proc(pid) for pid in novos]])
        with mock.patch.object(psutil, "process_iter", side_effect=lambda *a, **k: next(listagens)), \
                mock.patch.object(rotina, "_janelas", side_effect=lambda pids: next(janelas, [])), \
                mock.patch.object(rotina, "_postar_fechar", side_effect=postados.append), \
                mock.patch.object(rotina, "_matar", side_effect=lambda p: mortos.append(p.pid)), \
                mock.patch.object(psutil, "wait_procs", side_effect=lambda *a, **k: next(esperas)), \
                mock.patch.object(rotina.time, "sleep"):
            r = rotina.fechar_programas([{"nome": "jogo-launcher.exe", "rotulo": "L", "forcar": forcar}])
        return r[0][1:], postados, mortos

    def test_fecha_pelo_pedido_normal(self):
        (ok, det, ram), postados, mortos = self.rodar(lambda p: [])
        self.assertTrue(ok)
        self.assertEqual(det, "fechado")
        self.assertEqual(postados, [11, 12])            # todas as janelas, como o taskkill sem /f
        self.assertEqual(mortos, [])
        self.assertEqual(ram, 200 * 2 ** 20)

    def test_escondido_perto_do_relogio_e_fechado_a_forca(self):
        (ok, det, _r), _p, mortos = self.rodar(lambda p: p)
        self.assertTrue(ok, det)
        self.assertIn("segundo plano", det)
        self.assertEqual(mortos, [901, 902])

    def test_com_janela_na_tela_fica_aberto_sem_forcar(self):
        (ok, det, _r), _p, mortos = self.rodar(lambda p: p, visiveis_depois=[901])
        self.assertFalse(ok)
        self.assertIn("salvar", det)
        self.assertEqual(mortos, [])

    def test_finalizar_tarefa_encerra_na_hora_sem_pedir(self):
        (ok, det, _r), postados, mortos = self.rodar(lambda p: [], forcar=True)
        self.assertTrue(ok)
        self.assertEqual(det, "tarefa finalizada")
        self.assertEqual(postados, [])                  # nem pede para fechar
        self.assertEqual(mortos, [901, 902])

    def test_avisa_quando_abre_de_novo_sozinho(self):
        (ok, det, _r), _p, _m = self.rodar(lambda p: p, novos=[950])
        self.assertFalse(ok)
        self.assertIn("abriu de novo", det)

    def test_protegidos_e_o_proprio_app_nunca(self):
        procs = [_Proc(os.getpid(), "jogo-launcher.exe"), _Proc(903, "explorer.exe"),
                 _Proc(904, "jogo-launcher.exe", exe=r"C:\Windows\System32\x.exe")]
        with mock.patch.object(psutil, "process_iter", return_value=procs), \
                mock.patch.object(rotina, "_postar_fechar") as post:
            self.assertEqual(rotina.fechar_programa("jogo-launcher.exe")[1], "não estava aberto")
            self.assertEqual(rotina.fechar_programa("explorer.exe")[1], "não estava aberto")
            self.assertEqual(rotina.fechar_programas([{"nome": "explorer.exe", "rotulo": "x"}]), [])
        post.assert_not_called()
        self.assertTrue(rotina.protegido("svchost.exe", None))
        self.assertTrue(rotina.protegido("x.exe", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "x.exe")))
        self.assertFalse(rotina.protegido("brave.exe", r"C:\Program Files\Brave\brave.exe"))

    def test_simulacao_nao_fecha(self):
        contexto.definir_simulacao(True)
        with mock.patch.object(psutil, "process_iter", return_value=[_Proc(901)]), \
                mock.patch.object(rotina, "_postar_fechar") as post:
            ok, det, _r = rotina.fechar_programa("jogo-launcher.exe")
        post.assert_not_called()
        self.assertTrue(ok)
        self.assertIn("Simulado", det)

    def test_lista_real_so_leitura(self):
        abertos = rotina.programas_abertos()
        nomes = {a["nome"] for a in abertos}
        self.assertFalse(nomes & rotina.PROTEGIDOS)
        self.assertNotIn("python.exe", nomes)
        self.assertEqual([a["ram"] for a in abertos], sorted((a["ram"] for a in abertos), reverse=True))


class TestExecutar(TesteBase):
    simular = True

    def test_tudo_simulado(self):
        cfg = dict(rotina.PADRAO, configurado=True, limpar=["temp_usuario", "lixeira"],
                   fechar=[{"nome": "jogo-launcher.exe", "rotulo": "Launcher", "forcar": True}])
        passos = []
        with mock.patch.object(psutil, "process_iter", return_value=[_Proc(901)]), \
                mock.patch("core.limpeza._consultar_lixeira", return_value=(5000, 2)):
            r = rotina.executar(cfg, lambda i, n, t: passos.append(t), admin=False)
        titulos = [t for _ok, t, _d in r["linhas"]]
        self.assertEqual(titulos[0], "Fechar Launcher")
        self.assertIn("Cache de DNS", titulos)
        self.assertIn("Ajustes seguros", titulos)
        self.assertEqual(r["bytes"], 0)                  # simulação: nada apagado
        self.assertEqual(passos[-1], "Concluído")
        self.assertNadaBloqueado()

    def test_sem_admin_pula_o_que_precisa(self):
        contexto.definir_simulacao(False)
        cfg = dict(rotina.PADRAO, configurado=True, limpar=["update_download"], dns=False, ajustes=False)
        r = rotina.executar(cfg, admin=False)
        self.assertEqual(r["linhas"], [(False, "Cache de download do Windows Update",
                                        "precisa do app aberto como administrador; ficou de fora")])


class TestAdmin(TesteBase):
    simular = False

    def test_sem_admin_oferece_reabrir_e_nao_roda(self):
        from ui.janela import App
        app = App(simular=False, admin=False, aba_inicial="dashboard", diagnostico=False)
        try:
            pg = app._paginas["dashboard"]
            pg.montar_agora()
            with mock.patch("ui.dialogos.perguntar", return_value=True) as perg, \
                    mock.patch("core.admin.relancar_como_admin", return_value="recusado") as rel, \
                    mock.patch("ui.dialogos.informar"), mock.patch.object(pg, "_executar") as exe:
                pg.otimizar_agora()
            perg.assert_called_once()
            rel.assert_called_once()
            exe.assert_not_called()
        finally:
            app.destroy()


class TestBotaoNoPainel(TesteBase):
    simular = True

    def test_primeiro_clique_abre_configuracao_e_depois_roda(self):
        from ui.janela import App
        app = App(simular=True, admin=False, aba_inicial="dashboard", diagnostico=False)
        try:
            pg = app._paginas["dashboard"]
            pg.montar_agora()
            abertos = []
            with mock.patch("ui.dialogo_rotina.DialogoRotina", side_effect=lambda *a: abertos.append(a)):
                pg.otimizar_agora()
                fim = time.time() + 10
                while not abertos and time.time() < fim:
                    app.update()
                    time.sleep(0.02)
            self.assertTrue(abertos, "a configuração não abriu no primeiro clique")
            rotina.salvar(dict(rotina.PADRAO, limpar=["temp_usuario"], ajustes=False, comparar=False))
            pg.otimizar_agora()
            self.assertTrue(pg._rodando)
            fim = time.time() + 30
            while pg._rodando and time.time() < fim:
                app.update()
                time.sleep(0.02)
            self.assertFalse(pg._rodando)
            self.assertEqual(pg._btn_agora.cget("text"), "Otimizar de novo")     # terminou: o botão convida a repetir
        finally:
            app.destroy()
        self.assertNadaBloqueado()


class TestInstalados(TesteBase):
    simular = False

    def test_atalhos_store_e_registro_sem_instaladores_e_protegidos(self):
        from core.sistema import Saida
        atalhos = [{"n": "Discord", "a": r"C:\Users\x\AppData\Local\Discord\Update.exe", "g": "--processStart Discord.exe"},
                   {"n": "Steam", "a": r"C:\Program Files (x86)\Steam\steam.exe", "g": ""},
                   {"n": "Uninstall Steam", "a": r"C:\Program Files (x86)\Steam\uninstall.exe", "g": ""},
                   {"n": "Setup", "a": r"C:\x\setup.exe", "g": ""},
                   {"n": "Bloco", "a": r"C:\Windows\notepad.exe", "g": ""},
                   {"n": "EAC", "a": r"C:\Program Files\EasyAntiCheat\EasyAntiCheat.exe", "g": ""},
                   {"n": "ScreenSketch", "a": r"C:\Program Files\WindowsApps\x\SnippingTool.exe", "g": ""}]
        reg = [("OBS Studio", "obs64.exe", r"C:\Program Files\obs\obs64.exe"),
               ("Steam (registro)", "steam.exe", r"C:\Program Files (x86)\Steam\steam.exe")]
        with mock.patch("core.sistema.powershell", return_value=Saida(0, json.dumps(atalhos), "")), \
                mock.patch.object(rotina, "_do_registro", return_value=reg):
            r = rotina.programas_instalados()
        self.assertEqual([(x["rotulo"], x["nome"]) for x in r],
                         [("Discord", "discord.exe"), ("Ferramenta de Captura", "snippingtool.exe"),
                          ("OBS Studio", "obs64.exe"), ("Steam", "steam.exe")])

    def test_leitura_real_so_leitura(self):
        r = rotina.programas_instalados()
        nomes = {x["nome"] for x in r}
        self.assertFalse(nomes & rotina.PROTEGIDOS)
        self.assertFalse([n for n in nomes if "unins" in n or "setup" in n])

    def test_tela_lista_busca_e_salva_instalado(self):
        from ui.dialogo_rotina import DialogoRotina
        from ui.janela import App
        contexto.definir_simulacao(True)
        app = App(simular=True, admin=True, aba_inicial="historico", diagnostico=False)
        salvo = {}
        try:
            abertos = [{"nome": "brave.exe", "rotulo": "Brave", "ram": 10, "n": 1, "janela": True, "sugerido": True}]
            inst = [{"nome": "steam.exe", "rotulo": "Steam", "caminho": "x"},
                    {"nome": "brave.exe", "rotulo": "Brave", "caminho": "y"}]
            d = DialogoRotina(app, rotina.carregar(), abertos, lambda c, r: salvo.update(c), inst)
            self.assertEqual(set(d._progs), {"brave.exe", "steam.exe"})          # sem repetir o aberto
            d._busca.insert(0, "ste")
            d._filtrar()
            app.update()
            self.assertEqual([t for _s, f, t in d._linhas if f.winfo_manager()], ["steam steam.exe"])
            d._var_todos.set(True)
            d._marcar_todos()                                             # "todos" = só os filtrados
            self.assertTrue(d._progs["steam.exe"][1].get())
            self.assertFalse(d._progs["brave.exe"][1].get())
            d._busca.delete(0, "end")
            d._filtrar()
            d._var_fin_todos.set(True)
            d._finalizar_todos()
            self.assertTrue(all(v.get() and vf.get() for _r, v, vf in d._progs.values()))
            d._var_fin_todos.set(False)
            d._finalizar_todos()
            d._progs["brave.exe"][1].set(False)
            d._salvar(False)
        finally:
            app.destroy()
        self.assertEqual(salvo["fechar"], [{"nome": "steam.exe", "rotulo": "Steam", "forcar": False}])


def _retrato(ram, cpu=2.0, proc=300.0, serv=150):
    return {"t": time.time(), "uptime_s": 100, "em_uso_frac": 0.5, "servicos": serv, "espaco_livre": 1, "boot": None,
            "ram_mb": {"media": ram, "desvio": 20.0, "n": 10}, "cpu_pct": {"media": cpu, "desvio": 0.3, "n": 10},
            "processos": {"media": proc, "desvio": 0.0, "n": 10}}


class TestComparacaoNoPainel(TesteBase):
    simular = True

    def test_comparar_rapido_sem_boot_e_sem_aviso_de_uso(self):
        from core import comparador
        self.assertEqual(comparador.DURACAO_PADRAO_S, 10)
        r = comparador.comparar_rapido(_retrato(8000), _retrato(6800, proc=280, serv=150), 500 * 2 ** 20)
        ids = {l["id"]: l for l in r["linhas"]}
        self.assertNotIn("boot", ids)
        self.assertEqual(ids["ram_mb"]["veredito"], "melhor")
        self.assertEqual(ids["cpu_pct"]["veredito"], "igual")
        self.assertEqual(ids["processos"]["veredito"], "melhor")
        self.assertEqual(ids["servicos"]["veredito"], "igual")
        self.assertEqual(ids["limpeza"]["nome"], "Espaço liberado")
        self.assertEqual(r["avisos"], [])                       # clique no botão não conta como "PC em uso"
        self.assertIn("RAM a menos", r["resumo"])

    def test_otimizar_agora_mede_antes_e_depois_e_mostra(self):
        from core import comparador
        from ui.janela import App
        medidas = iter([_retrato(8000), _retrato(6800, proc=280)])
        chamadas = []

        def medir(duracao, **k):
            chamadas.append((duracao, k["ler_boot"]()))
            k["progresso"](10, 10)
            return next(medidas)
        app = App(simular=True, admin=True, aba_inicial="dashboard", diagnostico=False)
        try:
            pg = app._paginas["dashboard"]
            pg.montar_agora()
            rotina.salvar(dict(rotina.PADRAO, limpar=[], ajustes=False, dns=False))
            with mock.patch.object(comparador, "medir", side_effect=medir), \
                    mock.patch("ui.pagina_dashboard.time.sleep"):
                pg.otimizar_agora()
                fim = time.monotonic() + 30
                while pg._rodando and time.monotonic() < fim:
                    app.update()
            app.update()
            self.assertFalse(pg._rodando)
            self.assertEqual(chamadas, [(10, None), (10, None)])         # 10 s cada, sem ler o boot
            self.assertTrue(pg._cmp_card.winfo_manager())                # cartão Antes × Depois apareceu
            textos = []

            def coletar(w):
                for x in w.winfo_children():
                    try:
                        textos.append(str(x.cget("text")))
                    except Exception:
                        pass
                    coletar(x)
            coletar(pg._cmp_card)
            self.assertIn("Antes × Depois", textos)
            self.assertTrue(any("RAM a menos" in t for t in textos), textos)
            self.assertIn("RAM a menos", pg._anel.itemcget(pg._anel_sub, "text"))
        finally:
            app.destroy()
        self.assertNadaBloqueado()


class TestPastaDeDados(TesteBase):
    def test_instalado_usa_localappdata_e_avulso_usa_pasta_do_exe(self):
        from core import contexto as c
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        self.assertTrue(c._instalado(os.path.join(pf, "Otimizador Windows 11")))
        self.assertFalse(c._instalado(r"F:\Projetos\Otimizador"))
        self.assertFalse(c._instalado(pf + "X"))
        with mock.patch.object(c.sys, "frozen", True, create=True), \
                mock.patch.object(c, "PASTA_APP", os.path.join(pf, "Otimizador Windows 11")):
            self.assertEqual(c._pasta_dados_padrao(),
                             os.path.join(os.environ["LOCALAPPDATA"], "Otimizador Windows 11", "data"))
        with mock.patch.object(c.sys, "frozen", True, create=True), mock.patch.object(c, "PASTA_APP", r"F:\X"):
            self.assertEqual(c._pasta_dados_padrao(), r"F:\X\data")
