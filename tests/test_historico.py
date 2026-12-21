"""HISTÓRICO — banco SQLite, migração da V1, recuperação, sessões, conflitos e estados.

Tudo roda na pasta de dados TEMPORÁRIA dos testes, com dados simulados e um registro
falso em memória. Nenhum arquivo real (data/) e nenhuma configuração do Windows é usada.
"""

import hashlib
import json
import os
import sqlite3
import winreg
from datetime import datetime, timedelta
from unittest import mock

from tests.base import RegistroFalso, TesteBase

from core import aplicador, backup, contexto, historico, registro
from core.restore_point import ResultadoPonto
from core.tweaks import ABA_SEGURA, RegistryTweak, RegValor

DW = winreg.REG_DWORD
CAM = r"Software\TesteHist"

# Dados V1 simulados, com os mesmos formatos que existem no backup.json real:
# lista de valores de registro, serviço, binário em hex, combo (lista de snapshots) e app.
V1 = {
    "versao": 1,
    "itens": {
        "copilot_off": {"nome": "Copilot desligado (política)", "data": "2026-11-17T21:24:14",
                        "original": [{"chave": "HKCU\\X\\TurnOffWindowsCopilot", "existe": False, "tipo": None, "valor": None},
                                     {"chave": "HKLM\\X\\TurnOffWindowsCopilot", "existe": False, "tipo": None, "valor": None}]},
        "svc_maps": {"nome": "Gerenciador de Mapas", "data": "2026-11-17T21:25:31",
                     "original": {"existe": True, "inicio": "delayed-auto"}},
        "startup::HKCU::Run::X": {"nome": "Inicialização: X", "data": "2026-11-17T21:26:00",
                                  "original": [{"chave": "k", "existe": True, "tipo": 3, "valor": "020000000000000000000000"}]},
        "telemetria_min": {"nome": "Telemetria", "data": "2026-11-17T23:00:00",
                           "original": [{"existe": True, "inicio": "auto"},
                                        [{"chave": "k", "existe": False, "tipo": None, "valor": None}]]},
        "app::Microsoft.WindowsAlarms": {"nome": "Remover: Alarmes", "data": "2026-11-17T23:10:00",
                                         "original": {"instalado": True, "versao": "1.1.192.0"}},
        "acentuação_é": {"nome": "Ação com acentuação ç ã é", "data": "2026-11-18T00:00:00",
                         "original": {"texto": "olá — “aspas” ☃", "lista": [1, 2.5, None, True]}},
    },
}
LOG_V1 = ("2026-11-17 21:24:14 | REAL      | Copilot desligado | x → y | OK\n"
          "2026-11-17 21:25:31 | REAL      | Lote | Concluído: 1/1 com sucesso\n"
          "linha estranha sem separadores\n")


def sha(caminho):
    return hashlib.sha256(open(caminho, "rb").read()).hexdigest()


class BaseHist(TesteBase):
    simular = False

    def pasta(self):
        return contexto.pasta_dados()

    def caminho(self, nome):
        return os.path.join(self.pasta(), nome)

    def gravar_v1(self, dados=V1, log=LOG_V1):
        with open(self.caminho("backup.json"), "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
        with open(self.caminho("log.txt"), "w", encoding="utf-8") as f:
            f.write(log)

    def reiniciar_app(self):
        """Equivale a fechar e abrir o app de novo."""
        historico.fechar()
        return historico.inicializar(forcar=True)


# =================================================================== migração
class TestMigracao(BaseHist):
    def test_migra_todos_os_itens_identicos(self):
        self.gravar_v1()
        h_json, h_log = sha(self.caminho("backup.json")), sha(self.caminho("log.txt"))
        st = self.reiniciar_app()
        self.assertEqual(st["modo"], "sqlite")
        self.assertEqual(st["migracao"]["itens"], len(V1["itens"]))
        self.assertEqual(st["migracao"]["eventos_log"], 3)
        ativos = backup.listar()
        self.assertEqual(set(ativos), set(V1["itens"]))
        for id_, it in V1["itens"].items():
            self.assertEqual(ativos[id_]["original"], it["original"], id_)   # idêntico, inclusive tipos
            self.assertEqual(ativos[id_]["data"], it["data"])
            self.assertEqual(backup.obter(id_), it["original"])
            self.assertTrue(backup.tem(id_))
        # backup.json continua intacto byte a byte; o log só GANHA linhas no fim
        self.assertEqual(sha(self.caminho("backup.json")), h_json)
        self.assertTrue(open(self.caminho("log.txt"), encoding="utf-8").read().startswith(LOG_V1))
        self.assertEqual(sha(os.path.join(st["migracao"]["copia_seguranca"], "log.txt")), h_log)

    def test_copia_de_seguranca_antes_de_migrar(self):
        self.gravar_v1()
        h_json, h_log = sha(self.caminho("backup.json")), sha(self.caminho("log.txt"))
        st = self.reiniciar_app()
        copia = st["migracao"]["copia_seguranca"]
        self.assertTrue(os.path.isdir(copia))
        self.assertEqual(sha(os.path.join(copia, "backup.json")), h_json)   # cópia = original de antes
        self.assertEqual(sha(os.path.join(copia, "log.txt")), h_log)

    def test_falha_em_qualquer_ponto_nao_perde_nada(self):
        for ponto in ("depois_da_copia", "durante_insercao", "antes_da_conferencia", "antes_de_ativar"):
            with self.subTest(ponto):
                for n in os.listdir(self.pasta()):   # começa do zero
                    p = self.caminho(n)
                    (os.remove(p) if os.path.isfile(p) else __import__("shutil").rmtree(p))
                self.gravar_v1()
                h = sha(self.caminho("backup.json"))
                historico._FALHA_TESTE = ponto
                st = self.reiniciar_app()
                historico._FALHA_TESTE = None
                self.assertEqual(st["modo"], "legado")
                self.assertTrue(st["avisos"])
                self.assertFalse(os.path.exists(self.caminho("historico.db")))
                self.assertFalse(os.path.exists(self.caminho("historico.db.migrando")))
                self.assertEqual(sha(self.caminho("backup.json")), h)
                # O app continua funcionando no modo legado, com todos os itens
                self.assertEqual(set(backup.listar()), set(V1["itens"]))
                self.assertEqual(backup.obter("svc_maps"), V1["itens"]["svc_maps"]["original"])
                # Na próxima abertura (sem falha) a migração acontece normalmente
                st = self.reiniciar_app()
                self.assertEqual(st["modo"], "sqlite")
                self.assertEqual(set(backup.listar()), set(V1["itens"]))

    def test_backup_json_ilegivel_mantem_modo_legado(self):
        with open(self.caminho("backup.json"), "w", encoding="utf-8") as f:
            f.write("{quebrado")
        st = self.reiniciar_app()
        self.assertEqual(st["modo"], "legado")
        self.assertFalse(os.path.exists(self.caminho("historico.db")))

    def test_sem_dados_antigos_cria_banco_vazio(self):
        st = self.reiniciar_app()
        self.assertEqual(st["modo"], "sqlite")
        self.assertIsNone(st["migracao"])
        self.assertEqual(backup.listar(), {})

    def test_simulacao_nao_migra_nem_grava(self):
        self.gravar_v1()
        contexto.definir_simulacao(True)
        st = self.reiniciar_app()
        self.assertEqual(st["modo"], "sqlite")
        self.assertEqual(set(backup.listar()), set(V1["itens"]))     # lido do JSON, em memória
        backup.remover("svc_maps")
        self.assertFalse(backup.tem("svc_maps"))
        self.assertFalse(os.path.exists(self.caminho("historico.db")))
        contexto.definir_simulacao(False)
        self.reiniciar_app()
        self.assertTrue(backup.tem("svc_maps"))                        # nada foi gravado


# ================================================================ recuperação
# ========================================================= operações e estados
def tweak(id_="t1", nome="Teste", reinicio=False, valores=None):
    return RegistryTweak(valores or [RegValor("HKCU", CAM, id_, otimizado=0, padrao=1)],
                         id=id_, nome=nome, aba=ABA_SEGURA, requer_reinicio=reinicio)


class TestOperacoesEConflitos(BaseHist):
    def setUp(self):
        super().setUp()
        self.reiniciar_app()

    def test_aplicar_registra_estado_esperado_e_operacao(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1)}):
            t = tweak()
            self.assertTrue(t.aplicar().ok)
            it = historico.item("t1")
            self.assertEqual(it["estado"], historico.APLICADA)
            self.assertEqual(it["esperado"][0]["valor"], 0)
            self.assertEqual(it["original"][0]["valor"], 1)
            ops = historico.operacoes("t1")
            self.assertEqual((ops[0]["acao"], ops[0]["ok"]), ("aplicar", 1))
            espelho = json.load(open(self.caminho("backup.json"), encoding="utf-8"))
            self.assertIn("t1", espelho["itens"])                # espelho legível atualizado
            self.assertTrue(t.desfazer().ok)
            self.assertEqual(historico.item("t1")["estado"], historico.REVERTIDA)
            self.assertNotIn("t1", json.load(open(self.caminho("backup.json"), encoding="utf-8"))["itens"])

    def test_alteracao_externa_nao_e_sobrescrita(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1)}) as reg:
            t = tweak()
            t.aplicar()
            reg.valores[("HKCU", CAM, "t1")] = (DW, 7)           # outro programa/usuário mudou
            r = t.desfazer()
            self.assertFalse(r.ok)
            self.assertTrue(r.conflito)
            self.assertEqual(reg.valores[("HKCU", CAM, "t1")], (DW, 7))   # NADA sobrescrito
            self.assertEqual(historico.item("t1")["estado"], historico.EXTERNO)
            self.assertTrue(backup.tem("t1"))
            r = t.desfazer(forcar=True)                         # só com confirmação explícita
            self.assertTrue(r.ok)
            self.assertEqual(reg.valores[("HKCU", CAM, "t1")], (DW, 1))

    def test_voltou_ao_original_fora_do_app(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1)}) as reg:
            t = tweak()
            t.aplicar()
            reg.valores[("HKCU", CAM, "t1")] = (DW, 1)
            r = t.desfazer()
            self.assertTrue(r.ok)
            self.assertIn("Já estava no valor original", r.mensagem)
            self.assertFalse(backup.tem("t1"))

    def test_falha_com_reversao_automatica(self):
        with RegistroFalso({("HKCU", CAM, "a"): (DW, 1), ("HKCU", CAM, "b"): (DW, 1)}) as reg:
            t = tweak("t2", valores=[RegValor("HKCU", CAM, "a", otimizado=0), RegValor("HKCU", CAM, "b", otimizado=0)])
            escrever = registro.escrever
            falhas = {"b": 1}          # falha só na 1ª escrita de "b"; a reversão funciona

            def falha_b(h, c, n, tp, v):
                if falhas.get(n):
                    falhas[n] -= 1
                    raise OSError("simulada")
                escrever(h, c, n, tp, v)
            with mock.patch.object(registro, "escrever", falha_b):
                self.assertFalse(t.aplicar().ok)
            it = historico.item("t2")
            self.assertEqual(it["estado"], historico.FALHOU)
            self.assertEqual(it["ativo"], 0)                     # revertido: nada a desfazer
            self.assertEqual(reg.valores[("HKCU", CAM, "a")], (DW, 1))
            self.assertEqual(historico.operacoes("t2")[0]["ok"], 0)

    def test_verificar_classifica_estados(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1), ("HKCU", CAM, "t3"): (DW, 1),
                            ("HKCU", CAM, "t4"): (DW, 1)}) as reg:
            t1, t3, t4 = tweak("t1"), tweak("t3", reinicio=True), tweak("t4")
            for t in (t1, t3, t4):
                t.aplicar()
            backup.salvar_original("sumiu", "Programa desinstalado", {"x": 1})
            reg.valores[("HKCU", CAM, "t4")] = (DW, 9)
            mapa = {"t1": t1, "t3": t3, "t4": t4}
            futuro = datetime.now() - timedelta(minutes=5)          # boot antes da aplicação
            with mock.patch.object(historico, "_inicio_do_windows", return_value=futuro):
                v = historico.verificar(mapa)
            self.assertEqual(v["t1"]["estado"], historico.APLICADA)
            self.assertEqual(v["t3"]["estado"], historico.PENDENTE_REINICIO)
            self.assertEqual(v["t4"]["estado"], historico.EXTERNO)
            self.assertEqual(v["sumiu"]["estado"], historico.DESCONHECIDO)
            with mock.patch.object(historico, "_inicio_do_windows",
                                   return_value=datetime.now() + timedelta(minutes=1)):   # reiniciou depois
                self.assertEqual(historico.verificar(mapa)["t3"]["estado"], historico.APLICADA)

    def test_item_migrado_ganha_referencia_na_primeira_verificacao(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 0)}):
            t = tweak()
            backup.salvar_original("t1", "Teste", [{"chave": "k", "existe": True, "tipo": DW, "valor": 1}])
            self.assertIsNone(historico.item("t1")["esperado"])
            v = historico.verificar({"t1": t})
            self.assertEqual(v["t1"]["estado"], historico.APLICADA)
            self.assertIsNotNone(historico.item("t1")["esperado"])

    def test_aceitar_mudanca_externa(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1)}):
            tweak().aplicar()
        historico.aceitar_externo("t1")
        self.assertFalse(backup.tem("t1"))
        it = historico.item("t1")
        self.assertEqual((it["estado"], it["ativo"]), (historico.ACEITO, 0))
        self.assertEqual(it["original"][0]["valor"], 1)          # o original continua guardado


class TestRecuperacao(BaseHist):
    """Recuperação CONSERVADORA: preserva o original, resgata o legível, junta fontes,
    não escolhe sozinho em caso de divergência e relata tudo."""

    def _danificar_com_lixo(self):
        historico.fechar()
        with open(self.caminho("historico.db"), "wb") as f:
            f.write(b"isto nao e um banco sqlite" * 100)
        return sha(self.caminho("historico.db"))

    def _base_com_copia(self):
        """Banco migrado + cópia de rotina com os itens V1."""
        self.gravar_v1()
        self.reiniciar_app()
        self.reiniciar_app()

    def test_lixo_recupera_da_copia_e_do_espelho_e_preserva_original(self):
        self._base_com_copia()
        backup.salvar_original("novo_item", "Item novo", {"v": 1})   # depois da cópia: só banco e espelho
        h_danificado = self._danificar_com_lixo()
        st = historico.inicializar(forcar=True)
        self.assertEqual(st["modo"], "sqlite")
        rel = st["recuperacao"]
        # 1) o arquivo danificado foi preservado, idêntico
        preservado = os.path.join(rel["arquivo_danificado_preservado_em"], "historico.db")
        self.assertEqual(sha(preservado), h_danificado)
        # 2) relatório salvo e completo
        self.assertTrue(os.path.exists(os.path.join(rel["arquivo_danificado_preservado_em"],
                                                    "relatorio_recuperacao.json")))
        self.assertIn("*", rel["erros_no_resgate"])                      # nada legível no lixo
        self.assertTrue(rel["possiveis_perdas"])                          # e isso é informado
        self.assertEqual(rel["itens"]["conflitos"], [])
        # 3) todos os itens voltaram (o novo veio do espelho)
        self.assertEqual(set(backup.listar()), set(V1["itens"]) | {"novo_item"})
        self.assertEqual(backup.obter("novo_item"), {"v": 1})
        rec = {r["id"]: r["fontes_concordantes"] for r in rel["itens"]["recuperados"]}
        self.assertEqual(rec["novo_item"], ["backup.json (espelho)"])
        self.assertIn("recuperado", st["avisos"][0])

    def test_sem_copias_reconstroi_do_espelho_e_do_log(self):
        self.gravar_v1()
        self.reiniciar_app()
        import shutil
        historico.fechar()
        shutil.rmtree(self.caminho(historico.PASTA_COPIAS))
        self._danificar_com_lixo()
        st = historico.inicializar(forcar=True)
        self.assertEqual(st["modo"], "sqlite")
        self.assertIsNone(st["recuperacao"]["copia_usada"])
        self.assertEqual(set(backup.listar()), set(V1["itens"]))
        self.assertGreater(st["recuperacao"]["registros"]["eventos"]["do_log_txt"], 0)

    def _banco_legivel_mas_reprovado(self):
        """Simula um banco que ainda é legível mas falha na verificação de integridade."""
        integro = historico._integro
        principal = os.path.normcase(self.caminho("historico.db"))
        return mock.patch.object(historico, "_integro",
                                 side_effect=lambda c: False if os.path.normcase(c) == principal else integro(c))

    def test_divergencia_vira_conflito_e_nada_e_escolhido_sozinho(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1)}):
            self.reiniciar_app()
            t = tweak("t1")
            t.aplicar()
            self.reiniciar_app()                                  # cópia de rotina: t1 ATIVO
            self.assertTrue(t.desfazer().ok)                      # depois da cópia: t1 revertido
            # banco atual (t1 inativo) + espelho (t1 ausente) x cópia antiga (t1 ativo) → divergem
            historico.fechar()
            with self._banco_legivel_mas_reprovado():
                st = historico.inicializar(forcar=True)
            self.assertEqual(st["modo"], "sqlite")
            conf = historico.conflitos_pendentes()
            self.assertEqual([c["chave"] for c in conf], ["t1"])
            fontes = [v["fonte"] for v in conf[0]["versoes"]]
            self.assertEqual(len(fontes), 3)
            self.assertIn("banco danificado (resgate)", fontes)
            self.assertIn("backup.json (espelho)", fontes)
            self.assertEqual(historico.item("t1")["estado"], historico.CONFLITO_RECUPERACAO)
            self.assertIn("CONFLITO", st["recuperacao"]["resumo"])
            # Bloqueado até o usuário decidir (nem forçando)
            for r in (t.aplicar(), t.desfazer(), t.desfazer(forcar=True)):
                self.assertFalse(r.ok)
                self.assertTrue(r.conflito)
            # Usuário escolhe a versão do banco danificado (t1 inativo)
            i = fontes.index("banco danificado (resgate)")
            historico.resolver_conflito(conf[0]["id"], i)
            self.assertEqual(historico.conflitos_pendentes(), [])
            self.assertFalse(backup.tem("t1"))
            self.assertTrue(t.aplicar().ok)                       # desbloqueado

    def test_resolver_escolhendo_a_versao_ativa_restaura_o_original(self):
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1)}) as reg:
            self.reiniciar_app()
            t = tweak("t1")
            t.aplicar()
            self.reiniciar_app()
            t.desfazer()
            historico.fechar()
            with self._banco_legivel_mas_reprovado():
                historico.inicializar(forcar=True)
            conf = historico.conflitos_pendentes()[0]
            i = next(n for n, v in enumerate(conf["versoes"]) if v["ativo"])
            historico.resolver_conflito(conf["id"], i)
            self.assertTrue(backup.tem("t1"))
            self.assertEqual(backup.obter("t1")[0]["valor"], 1)
            self.assertEqual(reg.valores[("HKCU", CAM, "t1")], (DW, 1))   # Windows intocado

    def test_registros_posteriores_a_copia_sao_resgatados(self):
        with RegistroFalso({("HKCU", CAM, n): (DW, 1) for n in ("a", "b")}):
            self.reiniciar_app()
            tweak("a").aplicar()
            self.reiniciar_app()                                  # cópia: só a operação de "a"
            tweak("b").aplicar()                                  # depois da cópia
            ops_antes = {(o["tweak_id"], o["acao"]) for o in historico.operacoes()}
            historico.fechar()
            with self._banco_legivel_mas_reprovado():
                st = historico.inicializar(forcar=True)
            self.assertEqual({(o["tweak_id"], o["acao"]) for o in historico.operacoes()}, ops_antes)
            self.assertEqual(st["recuperacao"]["possiveis_perdas"], [])
            self.assertEqual(st["recuperacao"]["itens"]["conflitos"], [])
            self.assertTrue(backup.tem("a") and backup.tem("b"))

    def test_falha_durante_a_recuperacao_nao_troca_nada(self):
        for ponto in ("recuperacao_depois_da_copia", "recuperacao_antes_de_trocar", "recuperacao_na_troca"):
            with self.subTest(ponto):
                for n in os.listdir(self.pasta()):
                    p = self.caminho(n)
                    (os.remove(p) if os.path.isfile(p) else __import__("shutil").rmtree(p))
                self._base_com_copia()
                h = self._danificar_com_lixo()
                historico._FALHA_TESTE = ponto
                st = historico.inicializar(forcar=True)
                historico._FALHA_TESTE = None
                self.assertEqual(st["modo"], "legado")
                self.assertEqual(sha(self.caminho("historico.db")), h)      # danificado continua no lugar
                self.assertFalse(os.path.exists(self.caminho("historico.db.recuperando")))
                self.assertEqual(set(backup.listar()), set(V1["itens"]))   # app segue pelo espelho

    def test_banco_de_versao_mais_nova_nao_e_tocado(self):
        self.gravar_v1()
        self.reiniciar_app()
        historico.fechar()
        c = sqlite3.connect(self.caminho("historico.db"))
        c.execute("PRAGMA user_version = 99")
        c.commit()
        c.close()
        h = sha(self.caminho("historico.db"))
        st = historico.inicializar(forcar=True)
        self.assertEqual(st["modo"], "legado")
        self.assertEqual(sha(self.caminho("historico.db")), h)
        self.assertEqual(set(backup.listar()), set(V1["itens"]))

    def test_atualizacao_de_esquema_faz_copia_antes(self):
        self.reiniciar_app()
        backup.salvar_original("x", "X", 1)
        historico.fechar()
        futura = historico.VERSAO_ESQUEMA + 1
        novas = dict(historico.MIGRACOES)
        novas[futura] = "ALTER TABLE itens ADD COLUMN campo_futuro TEXT;"
        with mock.patch.object(historico, "MIGRACOES", novas), mock.patch.object(historico, "VERSAO_ESQUEMA", futura):
            st = historico.inicializar(forcar=True)
            self.assertEqual(st["modo"], "sqlite")
            c = sqlite3.connect(self.caminho("historico.db"))
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], futura)
            cols = [r[1] for r in c.execute("PRAGMA table_info(itens)")]
            c.close()
            self.assertIn("campo_futuro", cols)
        copias = os.listdir(self.caminho(historico.PASTA_COPIAS))
        self.assertTrue(any(f"esquema_v{futura - 1}_para_v{futura}" in n for n in copias))
        self.assertTrue(backup.tem("x"))

    def test_banco_v1_existente_e_atualizado_para_v2_com_copia(self):
        """O caso real: o historico.db do usuário está na versão 1."""
        self.gravar_v1()
        with mock.patch.object(historico, "VERSAO_ESQUEMA", 1):
            self.reiniciar_app()
        historico.fechar()
        c = sqlite3.connect(self.caminho("historico.db"))
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 1)
        c.close()
        st = historico.inicializar(forcar=True)
        self.assertEqual(st["modo"], "sqlite")
        c = sqlite3.connect(self.caminho("historico.db"))
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 2)
        tabelas = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        c.close()
        self.assertTrue({"conflitos_recuperacao", "recuperacoes"} <= tabelas)
        self.assertTrue(any("esquema_v1_para_v2" in n for n in os.listdir(self.caminho(historico.PASTA_COPIAS))))
        self.assertEqual(set(backup.listar()), set(V1["itens"]))

    def test_copias_de_rotina_sao_limitadas(self):
        for _ in range(historico.MAX_COPIAS_ROTINA + 3):
            self.reiniciar_app()
        rotina = [n for n in os.listdir(self.caminho(historico.PASTA_COPIAS)) if "_rotina" in n]
        self.assertLessEqual(len(rotina), historico.MAX_COPIAS_ROTINA)


# ==================================================================== sessões
class TestSessoes(BaseHist):
    def setUp(self):
        super().setUp()
        self.reiniciar_app()
        criado = mock.patch.object(aplicador, "criar_ponto", return_value=ResultadoPonto("criado", "ok"))
        criado.start()
        self.addCleanup(criado.stop)

    def test_sessao_registra_lote_e_desfaz_so_a_sua(self):
        with RegistroFalso({("HKCU", CAM, n): (DW, 1) for n in ("a", "b", "c")}) as reg:
            ta, tb, tc = tweak("a"), tweak("b"), tweak("c")
            aplicador.executar_lote([(ta, aplicador.APLICAR), (tb, aplicador.APLICAR)], origem="Otimização Segura")
            aplicador.executar_lote([(tc, aplicador.APLICAR)], origem="Otimização Agressiva")
            s2, s1 = historico.listar_sessoes()[:2]
            self.assertEqual((s1["origem"], s1["total"], s1["ok"], s1["status"]), ("Otimização Segura", 2, 2, "concluida"))
            self.assertEqual(s1["ponto_status"], "criado")
            self.assertEqual(sorted(historico.itens_ativos_da_sessao(s1["id"])), ["a", "b"])
            self.assertEqual(historico.itens_ativos_da_sessao(s2["id"]), ["c"])
            self.assertEqual({o["tweak_id"] for o in historico.operacoes(sessao_id=s1["id"])}, {"a", "b"})
            # Desfazer a sessão 1 não mexe no item da sessão 2
            mapa = {"a": ta, "b": tb, "c": tc}
            ids = historico.itens_ativos_da_sessao(s1["id"])
            aplicador.executar_lote([(mapa[i], aplicador.DESFAZER) for i in ids], origem="Histórico")
            self.assertEqual(reg.valores[("HKCU", CAM, "a")], (DW, 1))
            self.assertEqual(reg.valores[("HKCU", CAM, "c")], (DW, 0))
            self.assertEqual(historico.itens_ativos_da_sessao(s1["id"]), [])

    def test_sessao_cancelada(self):
        falhou = ResultadoPonto("falhou", "sem proteção")
        with mock.patch.object(aplicador, "criar_ponto", return_value=falhou):
            self.assertIsNone(aplicador.executar_lote([(tweak(), aplicador.APLICAR)], confirmar_sem_ponto=lambda m: False))
        self.assertEqual(historico.listar_sessoes()[0]["status"], "cancelada")


# ================================================================= exportação
class TestExportacao(BaseHist):
    def test_exporta_json_legivel_com_tudo(self):
        self.gravar_v1()
        self.reiniciar_app()
        with RegistroFalso({("HKCU", CAM, "t1"): (DW, 1)}):
            tweak().aplicar()
        caminho = historico.exportar_json()
        dados = json.load(open(caminho, encoding="utf-8"))
        for chave in ("meta", "itens", "sessoes", "operacoes", "eventos"):
            self.assertIn(chave, dados)
        itens = {i["tweak_id"]: i for i in dados["itens"]}
        self.assertEqual(itens["svc_maps"]["original"], V1["itens"]["svc_maps"]["original"])   # JSON decodificado
        self.assertEqual(itens["t1"]["esperado"][0]["valor"], 0)
        self.assertEqual(len(dados["eventos"]), 3)
        self.assertIn("migracao.itens", dados["meta"])
