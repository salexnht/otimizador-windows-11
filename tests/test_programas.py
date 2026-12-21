"""Aba Programas (desinstalar em lote) e "Proteger um programa". Tudo em simulação, com a trava ativa:
nenhum desinstalador é executado."""

import json
import os
import tempfile
from unittest import mock

from tests.base import TesteBase

from core import contexto, desinstalar as D, hardware_analyzer as ha, protegidos, rotina


def prog(nome, editor="", tipo="win32", exes=(), pacote=None, jogo=False, **extra):
    p = {"id": f"HKLM\\{nome}", "tipo": tipo, "nome": nome, "editor": editor, "exes": list(exes),
         "pacote": pacote, "jogo": jogo, "versao": "1", "tamanho": None, "data": None, "local": None,
         "_unins": f'"C:\\Program Files\\{nome}\\uninstall.exe"', "_quiet": None, "_msi": False, "_chave": nome}
    p.update(extra)
    return p


CAIXA = D.Perfil(conhecido=True, caixa=True, tipo="desktop", rotulo="caixa",
                 exes_protegidos={"syspdv.exe": "Programa de caixa"})
DESKTOP = D.Perfil(conhecido=True, tipo="desktop", rotulo="desktop")
NOTEBOOK = D.Perfil(conhecido=True, tipo="notebook", portatil=True, rotulo="notebook")


class TestClassificacao(TesteBase):
    def nivel(self, p, perfil):
        return D.classificar(p, perfil)[0]

    def test_programa_de_caixa_do_analisador_fica_travado(self):
        self.assertEqual(self.nivel(prog("SysPDV", exes=["syspdv.exe"]), CAIXA), D.BLOQUEADO)

    def test_bibliotecas_drivers_e_windows_sempre_travados(self):
        for nome in ("Microsoft Visual C++ 2015-2022 Redistributable (x64)", "Microsoft .NET Desktop Runtime 8.0",
                     "Realtek Audio Driver", "NVIDIA Driver de gráficos 621.24", "AMD Chipset Software",
                     "Microsoft Edge WebView2 Runtime", "Otimizador Windows 11"):
            for perfil in (CAIXA, DESKTOP, NOTEBOOK):
                self.assertEqual(self.nivel(prog(nome), perfil), D.BLOQUEADO, nome)
        self.assertEqual(self.nivel(prog("HEVCVideoExtension", tipo="store", pacote="Microsoft.HEVCVideoExtension"),
                                    DESKTOP), D.BLOQUEADO)
        self.assertEqual(self.nivel(prog("Xbox", tipo="store", pacote="Microsoft.XboxApp"), DESKTOP), D.BLOQUEADO)

    def test_depende_do_perfil(self):
        casos = [  # (programa, caixa, desktop, notebook)
            ("Java 8 Update 401", D.BLOQUEADO, D.NAO_RECOMENDADO, D.NAO_RECOMENDADO),
            ("Firebird 3.0", D.BLOQUEADO, D.NAO_RECOMENDADO, D.NAO_RECOMENDADO),
            ("TeamViewer", D.BLOQUEADO, D.NAO_RECOMENDADO, D.NAO_RECOMENDADO),
            ("Driver Elgin i9", D.BLOQUEADO, D.NAO_RECOMENDADO, D.NAO_RECOMENDADO),
            ("Steam", D.RECOMENDADO, D.NEUTRO, D.NEUTRO),
            ("Spotify", D.RECOMENDADO, D.NEUTRO, D.NEUTRO),
            ("WhatsApp", D.NEUTRO, D.NEUTRO, D.NEUTRO),
            ("Lenovo Vantage", D.NEUTRO, D.NEUTRO, D.NAO_RECOMENDADO),
        ]
        for nome, c, d, n in casos:
            self.assertEqual([self.nivel(prog(nome), p) for p in (CAIXA, DESKTOP, NOTEBOOK)], [c, d, n], nome)

    def test_jogo_pela_pasta(self):
        self.assertEqual(self.nivel(prog("Cyberpunk 2077", jogo=True), CAIXA), D.RECOMENDADO)

    def test_propaganda_e_otimizador_de_fundo_recomendados(self):
        for nome in ("Candy Crush Saga", "CCleaner", "Driver Booster 11", "McAfee WebAdvisor"):
            self.assertEqual(self.nivel(prog(nome), DESKTOP), D.RECOMENDADO, nome)

    def test_comum_e_voce_decide(self):
        self.assertEqual(self.nivel(prog("7-Zip 24.08"), DESKTOP), D.NEUTRO)


class TestComando(TesteBase):
    def test_msi_vira_silencioso(self):
        p = prog("X", _unins="MsiExec.exe /I{12345678-1234-1234-1234-1234567890AB}", _msi=True)
        self.assertEqual(D.comando(p), "msiexec.exe /x {12345678-1234-1234-1234-1234567890AB} /qn /norestart")
        self.assertEqual(D._modo(p), "sozinho")

    def test_inno_setup_vira_silencioso(self):
        p = prog("X", _chave="Programa_is1")
        self.assertIn("/VERYSILENT", D.comando(p))
        self.assertEqual(D._modo(p), "sozinho")

    def test_desconhecido_abre_a_janela_do_programa(self):
        self.assertEqual(D._modo(prog("X")), "janela")


class TestDesinstalarEmSimulacao(TesteBase):
    def setUp(self):
        super().setUp()
        contexto.definir_simulacao(True)
        self.progs = [prog("CCleaner"), prog("SysPDV", exes=["syspdv.exe"])]
        for p in self.progs:
            p["nivel"], p["motivo"] = D.classificar(p, CAIXA)
            p["modo"] = D._modo(p)

    def tearDown(self):
        contexto.definir_simulacao(False)
        super().tearDown()

    def test_nao_desinstalar_e_recomendacao_nao_trava(self):
        with mock.patch.object(D, "listar", lambda: {"perfil": CAIXA, "programas": self.progs}):
            r = D.desinstalar([p["id"] for p in self.progs])
        nomes = {l[1]: l for l in r["linhas"]}
        self.assertEqual(self.progs[1]["nivel"], D.BLOQUEADO)          # recomendação: não desinstalar…
        self.assertIn("SIMULAÇÃO", nomes["SysPDV"][2])                # …mas você pode, se confirmar
        self.assertEqual(r["ok"], 2)
        self.assertNadaBloqueado()

    def test_o_proprio_otimizador_continua_travado(self):
        eu = prog("Otimizador Windows 11")
        eu["nivel"], eu["motivo"] = D.classificar(eu, CAIXA)
        eu["modo"], eu["travado"] = D._modo(eu), True
        with mock.patch.object(D, "listar", lambda: {"perfil": CAIXA, "programas": [eu]}):
            r = D.desinstalar([eu["id"]])
        self.assertEqual(r["ok"], 0)
        self.assertIn("não desinstalado", r["linhas"][0][2])

    def test_nao_cria_ponto_de_restauracao(self):
        from core import restore_point
        with mock.patch.object(D, "listar", lambda: {"perfil": CAIXA, "programas": self.progs}), \
                mock.patch.object(restore_point, "criar_ponto", side_effect=AssertionError("criou ponto")):
            r = D.desinstalar([self.progs[0]["id"]])
        self.assertEqual(r["ok"], 1)

    def test_listar_de_verdade_so_le(self):
        r = D.listar()                       # lê o registro e a Store deste PC (só leitura)
        self.assertIsInstance(r["programas"], list)
        for p in r["programas"]:
            self.assertIn(p["nivel"], D.ORDEM)
        self.assertNadaBloqueado()


class TestProtegidos(TesteBase):
    def test_proteger_vale_para_fechar_inicializacao_e_desinstalar(self):
        protegidos.adicionar(nome="meucaixa.exe", rotulo="Meu Caixa")
        self.assertEqual(ha.processo_protegido("MeuCaixa"), "protegido por você")
        self.assertTrue(rotina.protegido("meucaixa.exe", None))
        self.assertEqual(D.classificar(prog("Meu Caixa", exes=["meucaixa.exe"]), DESKTOP)[0], D.BLOQUEADO)
        protegidos.remover("meucaixa.exe")
        self.assertIsNone(ha.processo_protegido("meucaixa.exe"))

    def test_proteger_programa_instalado(self):
        protegidos.adicionar(programa="Sistema Loja", rotulo="Sistema Loja", exes=["loja.exe", "servidor.exe"])
        self.assertEqual(D.classificar(prog("Sistema Loja"), DESKTOP)[0], D.BLOQUEADO)
        self.assertEqual(ha.processo_protegido("servidor.exe"), "protegido por você")
        protegidos.remover("sistema loja")
        self.assertEqual(protegidos.listar(), [])

    def test_avisa_o_analisador_sem_apagar_o_que_e_seu(self):
        pasta = tempfile.mkdtemp(dir=contexto.pasta_dados())
        os.makedirs(os.path.join(pasta, "config"))
        arq = os.path.join(pasta, "config", "uso_trabalho.json")
        with open(arq, "w", encoding="utf-8") as f:
            json.dump({"programas_protegidos": ["manual.exe"]}, f)
        ha._estado.update(desativado=False)
        try:
            with mock.patch.object(ha, "pasta", lambda: pasta):
                protegidos.adicionar(nome="caixa.exe")
                with open(arq, encoding="utf-8") as f:
                    self.assertEqual(json.load(f)["programas_protegidos"], ["caixa.exe", "manual.exe"])
                protegidos.remover("caixa.exe")
                with open(arq, encoding="utf-8") as f:
                    self.assertEqual(json.load(f)["programas_protegidos"], ["manual.exe"])
        finally:
            ha.definir_para_teste(None)


class TestPonte(TesteBase):
    def test_desinstalar_sem_admin_pede_admin(self):
        from webui.ponte import Api
        contexto.definir_simulacao(False)
        self.assertEqual(Api(admin=False, diagnostico=False).programas_desinstalar(["x"]),
                         {"iniciado": False, "motivo": "admin"})

    def test_listar_e_proteger_pela_ponte(self):
        from webui.ponte import Api
        api = Api(admin=True, diagnostico=False)
        r = api.programas_listar()
        self.assertIn("perfil", r)
        self.assertTrue(all("_unins" not in p for p in r["programas"]))   # comandos não vão para a tela
        self.assertEqual(api.protegidos_adicionar({"nome": "x.exe", "rotulo": "X"})[0]["nome"], "x.exe")
        self.assertEqual(api.protegidos_remover("x.exe"), [])
