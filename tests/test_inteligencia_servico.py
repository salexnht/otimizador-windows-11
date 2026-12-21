"""INTELIGÊNCIA (Etapa 4b) — serviço assíncrono, aplicação/reversão pelo fluxo normal e acompanhamento.

O teste pedido pelo usuário está em TestAplicarDesfazer: aplicar uma otimização a partir de uma
recomendação, conferir o registro (diagnóstico + Histórico V2), desfazer pelo mecanismo do Histórico
e confirmar que o diagnóstico reconhece o novo estado sem perder o registro anterior.
Tudo em modo simulação com a trava ligada: nada é alterado no Windows.
"""

import copy
import time
from collections import Counter
from unittest import mock

from tests import fabrica_pcs as F
from tests.base import TesteBase

from core import aplicador, catalogo, historico
from core.inteligencia import fatos as FT
from core.inteligencia import resultados as RS
from core.inteligencia.motor import Motor
from core.inteligencia.registro import Registro
from core.inteligencia.servico import PARTES_APOS_LOTE, Servico

EQUILIBRADO = "381b4222-f694-41f0-9685-ff5bb260df2e"


class SistemaFalso:
    """Coletor falso: conta quais partes foram 'consultadas' e lê a energia do ajuste simulado."""

    def __init__(self, base, atraso=0.0, falhar=False):
        self.base, self.atraso, self.falhar = base, atraso, falhar
        self.consultas = Counter()
        self.chamadas = 0

    def __call__(self, agora=None, partes=None, base=None):
        self.chamadas += 1
        if self.atraso:
            time.sleep(self.atraso)
        if self.falhar:
            raise OSError("coleta falhou (simulado)")
        pedidas = FT.PARTES if (partes is None or base is None) else partes
        f = copy.deepcopy(base if base is not None else self.base)
        for p in pedidas:
            self.consultas[p] += 1
        if "energia" in pedidas:
            t = catalogo.todos()["plano_equilibrado"]
            f.energia = {"plano": EQUILIBRADO if t._sim_aplicado else FT.PLANO_ECONOMIA,
                         "plano_nome": "Equilibrado" if t._sim_aplicado else "Economia de energia", "modo_ac": None}
        f.agora = time.time()
        return f


def pc_em_economia():
    f = F.pc_gamer_saudavel()
    f.energia = {"plano": FT.PLANO_ECONOMIA, "plano_nome": "Economia de energia", "modo_ac": None}
    return f


class TestAplicarDesfazer(TesteBase):
    def test_aplicar_registrar_desfazer_pelo_historico_e_reconhecer(self):
        tweak = catalogo.todos()["plano_equilibrado"]
        tweak._sim_aplicado = False                       # PC (simulado) em "Economia de energia"
        reg = Registro(simular=True)
        sistema = SistemaFalso(pc_em_economia())
        Servico(Motor(reg, abertura=1.0), coletor=sistema)._executar(None)      # 1ª abertura: confirmando
        s = Servico(Motor(reg, abertura=2.0), coletor=sistema)
        s.iniciar(atraso=3600)                            # só para ouvir os lotes; a avaliação é manual
        try:
            s._executar(None)
            r20 = [r for r in s.relatorio.preferencias if r.regra == "R20"][0]
            self.assertEqual(r20.ajuste, "plano_equilibrado")
            motivo_titulo = r20.titulo

            # ---------- aplicar pelo fluxo normal (sessão no Histórico V2, backup do original)
            s.preparar_acao(r20)
            res = aplicador.executar_lote([(tweak, aplicador.APLICAR)], confirmar_sem_ponto=lambda m: True,
                                          origem=f"Recomendação: {r20.titulo}")
            self.assertTrue(res[0].resultado.ok)
            self.assertTrue(s.aguardar(30))
            sessao = historico.listar_sessoes()[0]
            self.assertTrue(sessao["origem"].startswith("Recomendação"))
            self.assertEqual(historico.item("plano_equilibrado")["estado"], historico.APLICADA)
            acoes = reg.acoes()
            self.assertEqual(len(acoes), 1)
            self.assertEqual(acoes[0]["sessao"], sessao["id"])
            self.assertEqual(acoes[0]["motivo_original"]["titulo"], motivo_titulo)
            self.assertTrue(acoes[0]["motivo_original"]["evidencias"])
            # ---------- o diagnóstico reconhece o novo estado
            self.assertEqual([r.situacao for r in s.relatorio.todos() if r.regra == "R20"], ["nada"])
            acomp = s.acompanhamento()[0]
            self.assertEqual(acomp["estado"]["veredito"], RS.CORRIGIDO)
            self.assertEqual(acomp["desempenho"]["veredito"], RS.NAO_APLICAVEL)   # sem métrica: não inventa ganho
            eventos = [e["tipo"] for e in reg.eventos(r20.chave)]
            self.assertIn("acao_aplicada", eventos)
            self.assertIn("resolvido", eventos)

            # ---------- desfazer pelo Histórico V2 (o mesmo mecanismo que a aba Histórico usa)
            res = aplicador.executar_lote([(tweak, aplicador.DESFAZER)], confirmar_sem_ponto=lambda m: True,
                                          origem="Histórico")
            self.assertTrue(res[0].resultado.ok)
            self.assertTrue(s.aguardar(30))
            self.assertEqual(historico.item("plano_equilibrado")["estado"], historico.REVERTIDA)
            self.assertEqual(s.acompanhamento()[0]["estado"]["veredito"], RS.DESFEITO)
            # o diagnóstico vê o problema de novo (confirma na próxima abertura) ...
            self.assertIn([r.situacao for r in s.relatorio.todos() if r.regra == "R20"], (["observando"], ["achado"]))
            # ... SEM perder o registro anterior
            acoes = reg.acoes()
            self.assertEqual(len(acoes), 1)
            self.assertEqual(acoes[0]["motivo_original"]["titulo"], motivo_titulo)
            vereditos = [x["veredito"] for x in reg.resultados(acoes[0]["id"]) if x["tipo"] == "estado"]
            self.assertEqual(vereditos[-2:], [RS.CORRIGIDO, RS.DESFEITO])
            eventos = [e["tipo"] for e in reg.eventos(r20.chave)]
            self.assertEqual(eventos.count("apareceu"), 2)              # 1ª vez e de novo após desfazer
            self.assertEqual(eventos.index("resolvido") < len(eventos) - 1, True)
        finally:
            s.parar()
            tweak._sim_aplicado = None
        self.assertNadaBloqueado()

    def test_desistir_na_confirmacao_nao_registra_acao(self):
        reg = Registro(simular=True)
        s = Servico(Motor(reg, abertura=2.0), coletor=SistemaFalso(pc_em_economia()))
        s._executar(None)
        r = [x for x in s.relatorio.todos() if x.regra == "R20"][0]
        s.preparar_acao(r)
        s.cancelar_acao(r.ajuste)
        s._ao_terminar_lote({"sessao": 1, "origem": "x", "itens": [("plano_equilibrado", aplicador.APLICAR, True)]})
        s.aguardar(10)
        self.assertEqual(reg.acoes(), [])

    def test_ajuste_aplicado_por_outra_aba_nao_vira_acao_da_recomendacao(self):
        reg = Registro(simular=True)
        s = Servico(Motor(reg, abertura=2.0), coletor=SistemaFalso(pc_em_economia()))
        s._executar(None)
        s._ao_terminar_lote({"sessao": 7, "origem": "Otimização Segura",
                             "itens": [("plano_equilibrado", aplicador.APLICAR, True)]})
        s.aguardar(10)
        self.assertEqual(reg.acoes(), [])


class TestServicoAssincrono(TesteBase):
    def test_inicia_sem_bloquear_e_avalia_em_segundo_plano(self):
        sistema = SistemaFalso(F.pc_gamer_saudavel(), atraso=0.8)
        s = Servico(Motor(Registro(simular=True)), coletor=sistema)
        t = time.perf_counter()
        s.iniciar(atraso=0.05)
        self.assertLess(time.perf_counter() - t, 0.1, "iniciar() não pode esperar a coleta")
        try:
            time.sleep(0.3)
            self.assertEqual(s.estado, "avaliando")
            self.assertTrue(s.aguardar(10))
            self.assertEqual(s.estado, "pronto")
            self.assertTrue(s.relatorio.tudo_certo)
        finally:
            s.parar()

    def test_pedidos_durante_uma_avaliacao_sao_juntados(self):
        sistema = SistemaFalso(F.pc_gamer_saudavel(), atraso=0.5)
        s = Servico(Motor(Registro(simular=True)), coletor=sistema)
        s.solicitar(None)
        time.sleep(0.1)
        for _ in range(4):
            s.solicitar(["energia"])
        self.assertTrue(s.aguardar(10))
        self.assertEqual(sistema.chamadas, 2, "4 pedidos durante a avaliação devem virar 1 só")

    def test_decisao_so_reclassifica_sem_consultar_o_windows(self):
        f = F.pc_gamer_saudavel()
        f.discos[1].saude = "Warning"
        sistema = SistemaFalso(f)
        s = Servico(Motor(Registro(simular=True)), coletor=sistema)
        s._executar(None)
        chave = [r.chave for r in s.relatorio.recomendacoes if r.regra == "R13"][0]
        antes = Counter(sistema.consultas)
        s.decidir("ignorar", chave, "teste")
        self.assertTrue(s.aguardar(10))
        self.assertEqual(sistema.consultas, antes, "ignorar não pode consultar o Windows de novo")
        self.assertEqual([r.chave for r in s.relatorio.ignoradas], [chave])
        self.assertEqual(s.custo["so_reclassificar"], 1)

    def test_depois_de_um_lote_recoleta_so_o_que_pode_ter_mudado(self):
        sistema = SistemaFalso(F.pc_gamer_saudavel())
        s = Servico(Motor(Registro(simular=True)), coletor=sistema)
        s._executar(None)
        antes = Counter(sistema.consultas)
        s._ao_terminar_lote({"sessao": 1, "origem": "Otimização Segura", "itens": [("x", aplicador.APLICAR, True)]})
        self.assertTrue(s.aguardar(10))
        novas = sistema.consultas - antes
        self.assertEqual(set(novas), set(PARTES_APOS_LOTE))
        self.assertNotIn("discos", novas)
        self.assertNotIn("otimizacao", novas)

    def test_falha_na_coleta_nao_derruba_e_a_proxima_funciona(self):
        sistema = SistemaFalso(F.pc_gamer_saudavel(), falhar=True)
        s = Servico(Motor(Registro(simular=True)), coletor=sistema)
        s._executar(None)
        self.assertEqual(s.estado, "erro")
        self.assertIn("coleta falhou", s.erro)
        sistema.falhar = False
        s._executar(None)
        self.assertEqual(s.estado, "pronto")

    def test_consultas_caras_ficam_em_cache_e_sao_compartilhadas(self):
        from core import detalhes
        detalhes.limpar_cache()
        saida = mock.Mock(ok=True, out='[{"numero":0,"nome":"SSD","saude":"Healthy","op":["OK"]}]', rc=0)
        with mock.patch.object(detalhes, "powershell", return_value=saida) as ps:
            detalhes.estado_discos()                     # motor
            detalhes.saude_discos()                      # aba Armazenamento
            detalhes.estado_discos()
            self.assertEqual(ps.call_count, 1)
            detalhes.estado_discos(forcar=True)          # "Verificar agora"
            self.assertEqual(ps.call_count, 2)
        detalhes.limpar_cache()

    def test_erro_de_leitura_nao_fica_em_cache(self):
        from core import detalhes
        detalhes.limpar_cache()
        ruim = mock.Mock(ok=False, out="", rc=1, texto=lambda: "falhou")
        with mock.patch.object(detalhes, "powershell", return_value=ruim) as ps:
            detalhes.estado_discos()
            detalhes.estado_discos()
            self.assertEqual(ps.call_count, 2)
        detalhes.limpar_cache()


class TestResultadosAntesDepois(TesteBase):
    def minutos(self, inicio, horas, valor):
        return F.minutos(inicio, int(horas * 60), valor)

    def test_dados_insuficientes_sao_inconclusivos(self):
        c = RS.comparar(self.minutos(0, 1, 50.0), self.minutos(10**6, 5, 20.0), [])
        self.assertEqual(c["veredito"], RS.INCONCLUSIVO)
        self.assertIn("insuficientes", c["texto"])

    def test_mudanca_externa_deixa_inconclusivo(self):
        c = RS.comparar(self.minutos(0, 5, 50.0), self.minutos(10**6, 5, 20.0), ["sessão #9 (Otimização Segura)"])
        self.assertEqual(c["veredito"], RS.INCONCLUSIVO)
        self.assertIn("outras mudanças", c["texto"])

    def test_mesma_distribuicao_e_sem_diferenca(self):
        c = RS.comparar(self.minutos(0, 5, lambda i: 40 + (i % 7)), self.minutos(10**6, 5, lambda i: 41 + (i % 7)), [])
        self.assertEqual(c["veredito"], RS.SEM_DIFERENCA)

    def test_diferenca_nunca_e_atribuida_automaticamente(self):
        c = RS.comparar(self.minutos(0, 5, 60.0), self.minutos(10**6, 5, 20.0), [], "%")
        self.assertEqual(c["veredito"], RS.DIFERENCA_OBSERVADA)
        self.assertIn("não prova que foi causado", c["texto"])

    def test_detecta_mudancas_externas(self):
        from datetime import datetime
        acao = {"t": 10**9, "sessao": 5, "condicoes": {"cpu": "A", "windows": "1"}}
        sessoes = [{"id": 5, "inicio": datetime.fromtimestamp(10**9).isoformat(), "origem": "Recomendação"},
                   {"id": 6, "inicio": datetime.fromtimestamp(10**9 + 3600).isoformat(), "origem": "Otimização Segura"}]
        ext = RS.mudancas_externas(sessoes, acao, {"cpu": "B", "windows": "1"}, 10**9 + 7200)
        self.assertEqual(ext, ["sessão #6 (Otimização Segura)", "processador mudou"])

    def test_sem_efeito_com_dados_suficientes_alimenta_o_aprendizado(self):
        from core import metricas
        reg = Registro(simular=True)
        s = Servico(Motor(reg), coletor=SistemaFalso(F.pc_gamer_saudavel()))
        t_acao = time.time() - 6 * 3600
        metricas.gravar([(int((t_acao - 60 * (i + 1)) // 60 * 60), "cpu.uso", 30.0 + i % 3, 20.0, 40.0, 60)
                         for i in range(240)])
        metricas.gravar([(int((t_acao + 60 * (i + 1)) // 60 * 60), "cpu.uso", 30.5 + i % 3, 20.0, 40.0, 60)
                         for i in range(240)])
        reg.abrir()
        from core.inteligencia.motor import condicoes_do_pc
        cond = condicoes_do_pc(F.pc_gamer_saudavel())      # mesmas condições (com "cpu": "A" seria inconclusivo)
        reg.registrar_acao("RX|teste", "RX", None, "ajuste_x", {"titulo": "teste"}, ["cpu.uso"], cond,
                           t=t_acao)
        s._executar(None)
        acomp = s.acompanhamento()[0]
        self.assertEqual(acomp["desempenho"]["veredito"], RS.SEM_DIFERENCA)
        self.assertEqual(reg.memoria(time.time()).aprendizado[0]["veredito"], "sem_efeito")
