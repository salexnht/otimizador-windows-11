"""UNIDADE — lógica pura. Não lê nem altera o Windows (registro falso em memória,
arquivos só na pasta temporária do teste)."""

import os
import winreg
from datetime import datetime, timedelta
from unittest import mock

from tests.base import RegistroFalso, TesteBase, EscritaBloqueada

from core import aplicador, backup, contexto, formato, inicializacao, logger, protecao, registro, \
    restore_point, temperatura
from core.sistema import Saida
from core.tweaks import (ABA_SEGURA, ComboTweak, RegistryTweak, RegValor, Resultado,
                         ServiceTweak, Tweak)

DW = winreg.REG_DWORD
CAM = r"Software\Teste"


def tweak_reg(valores, **kw):
    base = dict(id="t_reg", nome="Teste registro", aba=ABA_SEGURA)
    base.update(kw)
    return RegistryTweak(valores, **base)


# =================================================================== trava
class TestTrava(TesteBase):
    def tearDown(self):
        # Estes testes provocam bloqueios de propósito: tira só os deles da contagem.
        del self.trava.tentativas[self._tentativas_antes:]
        super().tearDown()

    def test_bloqueia_registro_real(self):
        with self.assertRaises(EscritaBloqueada):
            registro.escrever("HKLM", r"SOFTWARE\Qualquer", "X", DW, 1)
        with self.assertRaises(EscritaBloqueada):
            registro.apagar_valor("HKCU", r"Software\Microsoft", "X")

    def test_bloqueia_comandos_que_alteram(self):
        from core import sistema
        for cmd in (["sc.exe", "config", "X", "start=", "disabled"], ["powercfg", "/setactive", "x"],
                    ["shutdown", "/r"], ["powershell", "Remove-AppxPackage x"]):
            with self.assertRaises(EscritaBloqueada):
                sistema.executar(cmd)

    def test_processo_filho_herda_o_isolamento(self):
        """Qualquer processo aberto pelos testes usa a pasta temporária sem precisar de argumento."""
        import subprocess
        import sys
        from tests.base import RAIZ
        r = subprocess.run([sys.executable, "-c", "from core import contexto; print(contexto.pasta_dados())"],
                           cwd=RAIZ, capture_output=True, text=True, timeout=60)
        pasta_filho = os.path.normcase(r.stdout.strip())
        from tests.base import PASTA_DADOS_REAL
        self.assertNotEqual(pasta_filho, PASTA_DADOS_REAL)
        self.assertEqual(pasta_filho, os.path.normcase(contexto.pasta_dados()))

    def test_pasta_de_dados_nao_e_a_real(self):
        from tests.base import PASTA_DADOS_REAL
        self.assertNotEqual(os.path.normcase(contexto.pasta_dados()), PASTA_DADOS_REAL)


# ================================================================= formato
class TestFormato(TesteBase):
    def test_formatar_bytes(self):
        f = formato.formatar_bytes
        self.assertEqual(f(0), "0 B")
        self.assertEqual(f(500), "500 B")
        self.assertEqual(f(2048), "2 KB")
        self.assertEqual(f(5 * 1024 ** 2), "5,0 MB")
        self.assertEqual(f(int(1.5 * 1024 ** 3)), "1,5 GB")
        self.assertEqual(f(2 * 1024 ** 4), "2,0 TB")
        self.assertEqual(f(None), "0 B")


# =================================================================== logger
class TestLogger(TesteBase):
    def test_formato_da_linha(self):
        logger.registrar("Função X", None, {"a": 1}, True, "linha1\r\n   linha2")
        linha = logger.ler_linhas()[-1]
        partes = [p.strip() for p in linha.split("|")]
        datetime.strptime(partes[0], "%Y-%m-%d %H:%M:%S")
        self.assertEqual(partes[1], "SIMULAÇÃO")
        self.assertEqual(partes[2], "Função X")
        self.assertIn("(não existe) → {\"a\": 1}", partes[3])
        self.assertEqual(partes[4], "OK")
        self.assertEqual(partes[5], "linha1 linha2")   # quebras de linha viram espaço

    def test_ler_ultimas(self):
        for i in range(5):
            logger.info("F", f"msg {i}")
        self.assertEqual(len(logger.ler_linhas(2)), 2)
        self.assertTrue(logger.ler_linhas(1)[0].endswith("msg 4"))


# =================================================================== backup
class TestBackup(TesteBase):
    simular = False   # backup em disco (pasta temporária)

    def test_salva_original_uma_vez(self):
        self.assertTrue(backup.salvar_original("x", "X", {"v": 1}))
        self.assertFalse(backup.salvar_original("x", "X", {"v": 2}))   # não sobrescreve
        self.assertEqual(backup.obter("x"), {"v": 1})
        self.assertFalse(os.path.exists(backup.caminho_backup() + ".tmp"))

    def test_obter_devolve_copia(self):
        backup.salvar_original("x", "X", {"lista": [1]})
        backup.obter("x")["lista"].append(2)
        self.assertEqual(backup.obter("x"), {"lista": [1]})

    def test_remover_e_listar(self):
        backup.salvar_original("a", "A", 1)
        backup.salvar_original("b", "B", 2)
        backup.remover("a")
        self.assertEqual(set(backup.listar()), {"b"})
        self.assertIsNone(backup.obter("a"))

    def test_arquivo_corrompido_e_preservado(self):
        with open(backup.caminho_backup(), "w", encoding="utf-8") as f:
            f.write("{isto não é json")
        self.assertEqual(backup.listar(), {})
        pasta = os.path.dirname(backup.caminho_backup())
        self.assertTrue(any(".corrompido-" in n for n in os.listdir(pasta)))

    def test_simulacao_nao_grava_em_disco(self):
        contexto.definir_simulacao(True)
        backup._sim_dados = None
        backup.salvar_original("s", "S", 1)
        self.assertTrue(backup.tem("s"))
        self.assertFalse(os.path.exists(backup.caminho_backup()))


# ================================================================ proteção
class TestProtecao(TesteBase):
    def test_servicos_protegidos(self):
        for s in ("wuauserv", "WinDefend", "XblAuthManager", "Dhcp", "Dnscache", "GamingServices"):
            self.assertTrue(protecao.servico_protegido(s), s)
            with self.assertRaises(ValueError):
                ServiceTweak(s, "disabled", "auto", id="x", nome="x", aba=ABA_SEGURA)
        self.assertFalse(protecao.servico_protegido("SysMain"))

    def test_apps_protegidos(self):
        from core import apps
        for p in ("Microsoft.XboxGamingOverlay", "Microsoft.WindowsStore", "Microsoft.GamingApp",
                  "Microsoft.WindowsFeedbackHub", "Microsoft.DesktopAppInstaller",
                  "Microsoft.GamingServices", "NVIDIACorp.NVIDIAControlPanel"):
            self.assertTrue(protecao.app_protegido(p), p)
            with self.assertRaises(ValueError):
                apps.AppTweak(p, p, p, "")
        # Exceção explícita ao prefixo "microsoft.windows."
        apps.AppTweak("Microsoft.Windows.DevHome", "Dev Home", "Dev Home", "")

    def test_candidatos_nao_sao_protegidos_por_engano(self):
        from core import apps
        for pacote, *_ in apps.CANDIDATOS:
            self.assertFalse(apps._protegido(pacote), pacote)


# ====================================================== RegistryTweak (real, registro falso)
class TestRegistryTweak(TesteBase):
    simular = False

    def test_ausente_equivale(self):
        t = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=0, ausente_equivale=1)])
        self.assertFalse(t.esta_aplicado([{"existe": False, "valor": None}]))
        self.assertTrue(t.esta_aplicado([{"existe": True, "valor": 0}]))
        t2 = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=1, ausente_equivale=1)])
        self.assertTrue(t2.esta_aplicado([{"existe": False, "valor": None}]))

    def test_aplicar_e_desfazer_com_backup(self):
        with RegistroFalso({("HKCU", CAM, "A"): (DW, 1)}) as reg:
            t = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=0, padrao=1)])
            r = t.aplicar()
            self.assertTrue(r.ok, r.mensagem)
            self.assertEqual(reg.valores[("HKCU", CAM, "A")], (DW, 0))
            self.assertTrue(backup.tem("t_reg"))
            r = t.desfazer()
            self.assertTrue(r.ok, r.mensagem)
            self.assertEqual(reg.valores[("HKCU", CAM, "A")], (DW, 1))
            self.assertFalse(backup.tem("t_reg"))

    def test_valor_que_nao_existia_e_apagado_ao_desfazer(self):
        with RegistroFalso() as reg:
            t = tweak_reg([RegValor("HKLM", CAM, "B", otimizado=1)])
            self.assertTrue(t.aplicar().ok)
            self.assertIn(("HKLM", CAM, "B"), reg.valores)
            self.assertTrue(t.desfazer().ok)
            self.assertNotIn(("HKLM", CAM, "B"), reg.valores)

    def test_sem_backup_volta_ao_padrao_do_windows(self):
        with RegistroFalso({("HKCU", CAM, "A"): (DW, 0)}) as reg:
            t = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=0, padrao=1)])
            r = t.desfazer()
            self.assertTrue(r.ok)
            self.assertIn("padrão do Windows", r.mensagem)
            self.assertEqual(reg.valores[("HKCU", CAM, "A")][1], 1)

    def test_ja_aplicado_nao_grava_backup(self):
        with RegistroFalso({("HKCU", CAM, "A"): (DW, 0)}):
            t = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=0)])
            r = t.aplicar()
            self.assertTrue(r.ok)
            self.assertIn("Já estava", r.mensagem)
            self.assertFalse(backup.tem("t_reg"))

    def test_erro_no_meio_restaura_o_estado_anterior(self):
        with RegistroFalso({("HKCU", CAM, "A"): (DW, 1), ("HKCU", CAM, "B"): (DW, 1)}) as reg:
            t = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=0),
                           RegValor("HKCU", CAM, "B", otimizado=0)])
            escrever = registro.escrever

            def falha_no_b(h, c, n, tp, v):
                if n == "B":
                    raise OSError("simulando falha")
                escrever(h, c, n, tp, v)
            with mock.patch.object(registro, "escrever", falha_no_b):
                r = t.aplicar()
            self.assertFalse(r.ok)
            self.assertEqual(reg.valores[("HKCU", CAM, "A")], (DW, 1))   # revertido

    def test_conferencia_falha_mantem_backup(self):
        with RegistroFalso({("HKCU", CAM, "A"): (DW, 0)}):
            t = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=0, padrao=1)])
            backup.salvar_original("t_reg", "x", [{"chave": "k", "existe": True, "tipo": DW, "valor": 1}])
            with mock.patch.object(registro, "escrever", lambda *a: None):   # "escreve" sem efeito
                r = t.desfazer()
            self.assertFalse(r.ok)
            self.assertTrue(backup.tem("t_reg"))


# ============================================================ ServiceTweak e Combo
class TestServicoECombo(TesteBase):
    simular = False
    SVC = r"SYSTEM\CurrentControlSet\Services\SvcTeste"

    def test_leitura_de_inicio_com_atraso(self):
        with RegistroFalso({("HKLM", self.SVC, "Start"): (DW, 2), ("HKLM", self.SVC, "DelayedAutostart"): (DW, 1)}):
            t = ServiceTweak("SvcTeste", "disabled", "auto", id="s", nome="s", aba=ABA_SEGURA)
            self.assertEqual(t.capturar(), {"existe": True, "inicio": "delayed-auto"})

    def test_servico_ausente_fica_indisponivel(self):
        with RegistroFalso():
            t = ServiceTweak("NaoExiste", "disabled", "auto", id="s", nome="s", aba=ABA_SEGURA)
            e = t.get_estado()
            self.assertFalse(e.disponivel)

    def test_aplicar_servico_usa_sc_config(self):
        estado = {"Start": 2}
        with RegistroFalso({("HKLM", self.SVC, "Start"): (DW, 2)}) as reg:
            t = ServiceTweak("SvcTeste", "disabled", "auto", id="s", nome="s", aba=ABA_SEGURA,
                             parar_ao_aplicar=False)
            chamadas = []

            def sc(inicio):
                chamadas.append(inicio)
                reg.valores[("HKLM", self.SVC, "Start")] = (DW, {"disabled": 4, "auto": 2}[inicio])
            from core import tweaks as mod_tweaks
            outros = []
            with mock.patch.object(t, "_sc_config", sc), \
                    mock.patch.object(mod_tweaks, "executar", lambda args, *a, **k: outros.append(args)):
                self.assertTrue(t.aplicar().ok)
                self.assertTrue(t.desfazer().ok)
            self.assertEqual(chamadas, ["disabled", "auto"])
            self.assertEqual(outros, [["sc.exe", "start", "SvcTeste"]])   # religa ao voltar p/ automático

    def test_combo_so_aplicado_se_todas_as_partes(self):
        a = tweak_reg([RegValor("HKCU", CAM, "A", otimizado=0)], id="a")
        b = tweak_reg([RegValor("HKCU", CAM, "B", otimizado=0)], id="b")
        c = ComboTweak([a, b], id="c", nome="c", aba=ABA_SEGURA)
        with RegistroFalso({("HKCU", CAM, "A"): (DW, 0), ("HKCU", CAM, "B"): (DW, 1)}) as reg:
            self.assertFalse(c.esta_aplicado(c.capturar()))
            self.assertTrue(c.aplicar().ok)
            self.assertEqual(reg.valores[("HKCU", CAM, "B")], (DW, 0))
            self.assertTrue(c.desfazer().ok)
            self.assertEqual(reg.valores[("HKCU", CAM, "B")], (DW, 1))
            self.assertEqual(reg.valores[("HKCU", CAM, "A")], (DW, 0))


# ================================================================ inicialização
class TestInicializacao(TesteBase):
    def test_desativado(self):
        d = inicializacao.desativado
        self.assertFalse(d({"existe": False, "valor": None}))
        self.assertFalse(d({"existe": True, "valor": ""}))
        self.assertFalse(d({"existe": True, "valor": "020000000000000000000000"}))
        self.assertTrue(d({"existe": True, "valor": "030000000000000000000000"}))
        self.assertTrue(d({"existe": True, "valor": b"\x03\x00"}))
        self.assertFalse(d({"existe": True, "valor": "zz"}))   # ilegível = habilitado

    def test_valor_desativado_igual_ao_gerenciador(self):
        v = inicializacao._valor_desativado()
        self.assertTrue(v.startswith("03000000"))
        self.assertEqual(len(bytes.fromhex(v)), 12)


# ================================================================ aplicador
class _Fake(Tweak):
    def __init__(self, i, falha=False):
        super().__init__(id=f"fake{i}", nome=f"Fake {i}", aba=ABA_SEGURA)
        self.falha = falha

    def aplicar(self):
        if self.falha:
            raise RuntimeError("explodiu")
        return Resultado(True, "ok")

    def desfazer(self, forcar=False):
        return Resultado(True, "ok")


class TestAplicador(TesteBase):
    def test_lote_simulado(self):
        res = aplicador.executar_lote([(_Fake(1), aplicador.APLICAR), (_Fake(2, falha=True), aplicador.APLICAR)])
        self.assertEqual([r.resultado.ok for r in res], [True, False])   # 1 erro não derruba o lote

    def test_cancela_sem_ponto_se_usuario_recusar(self):
        falhou = restore_point.ResultadoPonto(restore_point.FALHOU, "sem proteção")
        with mock.patch.object(aplicador, "criar_ponto", return_value=falhou):
            self.assertIsNone(aplicador.executar_lote([(_Fake(1), aplicador.APLICAR)],
                                                      confirmar_sem_ponto=lambda m: False))
            res = aplicador.executar_lote([(_Fake(1), aplicador.APLICAR)], confirmar_sem_ponto=lambda m: True)
            self.assertEqual(len(res), 1)

    def test_protecao_desligada_liga_e_cria_o_ponto(self):
        """Notebook com a Proteção do Sistema desligada: pergunta, liga e cria o ponto de novo."""
        desligada = restore_point.ResultadoPonto(restore_point.FALHOU, "desligada", "protecao_desligada")
        criado = restore_point.ResultadoPonto(restore_point.CRIADO, "ok")
        perguntas, sem_ponto = [], []
        with mock.patch.object(aplicador, "criar_ponto", side_effect=[desligada, criado]) as cp, \
                mock.patch.object(restore_point, "ligar_protecao", return_value=(True, "ligada")) as liga:
            res = aplicador.executar_lote([(_Fake(1), aplicador.APLICAR)],
                                          ligar_protecao=lambda m: perguntas.append(m) or True,
                                          confirmar_sem_ponto=lambda m: sem_ponto.append(m) or False)
        self.assertEqual(len(res), 1)
        self.assertEqual((len(perguntas), cp.call_count, liga.call_count, sem_ponto), (1, 2, 1, []))

    def test_protecao_desligada_e_pessoa_recusa(self):
        desligada = restore_point.ResultadoPonto(restore_point.FALHOU, "desligada", "protecao_desligada")
        with mock.patch.object(aplicador, "criar_ponto", return_value=desligada), \
                mock.patch.object(restore_point, "ligar_protecao", side_effect=AssertionError("não pode ligar")):
            self.assertIsNone(aplicador.executar_lote([(_Fake(1), aplicador.APLICAR)],
                                                      ligar_protecao=lambda m: False,
                                                      confirmar_sem_ponto=lambda m: False))

    def test_outra_falha_nao_oferece_ligar(self):
        outra = restore_point.ResultadoPonto(restore_point.FALHOU, "x", "outra")
        with mock.patch.object(aplicador, "criar_ponto", return_value=outra):
            res = aplicador.executar_lote([(_Fake(1), aplicador.APLICAR)],
                                          ligar_protecao=lambda m: self.fail("não devia perguntar"),
                                          confirmar_sem_ponto=lambda m: True)
        self.assertEqual(len(res), 1)

    def test_nao_permite_dois_lotes_ao_mesmo_tempo(self):
        aplicador._em_execucao.acquire()
        try:
            with self.assertRaises(RuntimeError):
                aplicador.executar_lote([(_Fake(1), aplicador.APLICAR)])
        finally:
            aplicador._em_execucao.release()


# ============================================================ ponto de restauração
class TestPontoRestauracao(TesteBase):
    simular = False

    def test_reaproveita_ponto_recente_do_app(self):
        recente = restore_point.Ponto(10, datetime.now() - timedelta(minutes=20), "Otimizador Windows 11 - x")
        with mock.patch.object(restore_point, "ultimo_ponto", return_value=recente), \
                mock.patch.object(restore_point, "powershell", side_effect=AssertionError("não deveria criar")):
            r = restore_point.criar_ponto()
        self.assertEqual(r.status, restore_point.RECENTE)
        self.assertTrue(r.protegido)

    def test_ponto_antigo_ou_de_outro_programa_nao_e_reaproveitado(self):
        for p in (restore_point.Ponto(1, datetime.now() - timedelta(hours=3), "Otimizador Windows 11"),
                  restore_point.Ponto(1, datetime.now() - timedelta(minutes=5), "Instalação de driver")):
            chamadas = []

            def ps_falso(*a, **k):
                chamadas.append(a)
                return Saida(1, "", "falhou")
            with mock.patch.object(restore_point, "ultimo_ponto", side_effect=[p, p]), \
                    mock.patch.object(restore_point, "powershell", side_effect=ps_falso):
                restore_point.criar_ponto()
            self.assertEqual(len(chamadas), 1, p.descricao)   # tentou criar um novo

    def test_reconhece_protecao_desligada_em_portugues(self):
        """Mensagem real do Windows em pt-BR: "desabilitado", não "desativado" (antes caía em "recusou")."""
        for d in ("Checkpoint-Computer : Este comando não pode ser executado devido ao erro: O serviço não pode ser "
                  "iniciado porque está desabilitado ou porque não tem dispositivos habilitados associados a ele.",
                  "This command cannot be run due to the error: The service cannot be started, either because it "
                  "is disabled or because it has no enabled devices associated with it.",
                  "Erro 0x80070422"):
            self.assertEqual(restore_point.classificar_falha(d), "protecao_desligada", d)
        self.assertEqual(restore_point.classificar_falha("Acesso negado"), "admin")
        self.assertEqual(restore_point.classificar_falha("erro de VSS 0x8004230f"), "outra")

    def test_falha_traz_a_causa(self):
        msg = "O serviço não pode ser iniciado porque está desabilitado"
        with mock.patch.object(restore_point, "ultimo_ponto", return_value=None), \
                mock.patch.object(restore_point, "powershell", return_value=Saida(1, "", msg)):
            r = restore_point.criar_ponto()
        self.assertEqual((r.status, r.causa), (restore_point.FALHOU, "protecao_desligada"))
        self.assertIn("Proteção do Sistema está desligada", r.mensagem)

    def test_ligar_protecao_na_simulacao_nao_roda_nada(self):
        contexto.definir_simulacao(True)
        with mock.patch.object(restore_point, "powershell", side_effect=AssertionError("rodou")):
            ok, msg = restore_point.ligar_protecao()
        self.assertTrue(ok)
        self.assertIn("SIMULAÇÃO", msg)

    def test_simulacao_nao_cria(self):
        contexto.definir_simulacao(True)
        self.assertEqual(restore_point.criar_ponto().status, restore_point.SIMULADO)


# ============================================================ temperatura e limpeza
class TestTemperaturaELimpeza(TesteBase):
    def test_classificar_temperatura_so_com_limite_confiavel(self):
        self.assertEqual(temperatura.classificar(45, 90)[0], "ok")
        self.assertEqual(temperatura.classificar(70, 90)[0], "info")
        self.assertEqual(temperatura.classificar(85, 90)[0], "aviso")
        self.assertEqual(temperatura.classificar(89, 90)[0], "risco")
        for t in (45, 85, 99):   # sem limite: nunca alerta, nunca "seguro"
            nivel, txt = temperatura.classificar(t, None)
            self.assertEqual(nivel, "neutro")
            self.assertIn("não identificado", txt)

    def test_tabela_de_limites(self):
        f = temperatura.tjmax_por_modelo
        self.assertEqual(f("AMD Ryzen 7 5800X3D 8-Core Processor"), 90)
        self.assertEqual(f("AMD Ryzen 7 7800X3D 8-Core Processor"), 89)
        self.assertEqual(f("AMD Ryzen 7 9800X3D 8-Core Processor"), 95)
        self.assertEqual(f("AMD Ryzen 5 5600X 6-Core Processor"), 95)
        self.assertIsNone(f("AMD Ryzen 5 5600 6-Core Processor"))        # sem 'X': não está na tabela
        self.assertIsNone(f("Intel(R) Core(TM) i5-12400F"))               # Intel vem do sensor
        self.assertIsNone(f("AMD Ryzen 7 2700X Eight-Core Processor"))    # Tctl com deslocamento
        self.assertIsNone(f(""))

    def test_pasta_segura(self):
        from core import limpeza
        self.assertFalse(limpeza._pasta_segura("C:\\"))
        self.assertFalse(limpeza._pasta_segura("C:\\Windows"))
        self.assertFalse(limpeza._pasta_segura(os.path.expanduser("~")))
        self.assertTrue(limpeza._pasta_segura(os.path.expandvars(r"%LOCALAPPDATA%\Temp")))
        self.assertTrue(limpeza._pasta_segura(os.path.expandvars(r"%LOCALAPPDATA%\NVIDIA\DXCache")))

    def test_limpar_so_apaga_antigos_e_nao_segue_links(self):
        import subprocess as sp
        import time
        from core import limpeza
        base = os.path.join(self.trava.pasta_temp, "temp_falso")
        alvo = os.path.join(base, "temp")
        fora = os.path.join(base, "FORA")
        os.makedirs(os.path.join(alvo, "sub"))
        os.makedirs(fora)
        velho = time.time() - 3 * 86400
        for p in ("a.tmp", os.path.join("sub", "b.tmp")):
            with open(os.path.join(alvo, p), "w") as f:
                f.write("x" * 100)
            os.utime(os.path.join(alvo, p), (velho, velho))
        with open(os.path.join(alvo, "novo.tmp"), "w") as f:
            f.write("novo")
        importante = os.path.join(fora, "importante.txt")
        with open(importante, "w") as f:
            f.write("não apagar")
        os.utime(importante, (velho, velho))
        sp.run(["cmd", "/c", "mklink", "/J", os.path.join(alvo, "link"), fora], capture_output=True)

        a = limpeza.Alvo("t", "teste", "", [alvo], 86400)
        m = limpeza.medir(a)
        self.assertEqual((m.n, m.ignorados_recentes), (2, 1))
        contexto.definir_simulacao(True)
        self.assertEqual(limpeza.limpar(a, m).apagados, 0)          # simulação não apaga
        self.assertEqual(limpeza.medir(a).n, 2)
        contexto.definir_simulacao(False)
        r = limpeza.limpar(a, m)
        self.assertEqual(r.apagados, 2)
        self.assertTrue(os.path.exists(os.path.join(alvo, "novo.tmp")))
        self.assertTrue(os.path.exists(importante))                  # junction não foi seguida
        os.rmdir(os.path.join(alvo, "link"))
