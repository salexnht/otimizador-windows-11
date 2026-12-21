"""INTELIGÊNCIA (Etapa 4a) — motor de diagnóstico com PCs simulados. Não lê nem altera o sistema.

Cobre: PCs diferentes, sensores indisponíveis, dados contraditórios, troca de hardware,
recomendações ignoradas/adiadas/silenciadas, "não há evidência suficiente" como resultado válido.
(Banco danificado/migrações: test_inteligencia_registro.py.)
"""

import copy
import os

from tests import fabrica_pcs as F
from tests.base import TesteBase

from core.inteligencia import modelo as M
from core.inteligencia.motor import Motor
from core.inteligencia.registro import Registro


def avaliar(f, registro=None, abertura=1.0):
    m = Motor(registro or Registro(simular=True), abertura=abertura)
    return m, m.avaliar(f)


def achar(rel, regra, objeto=None):
    return [r for r in rel.todos() if r.regra == regra and (objeto is None or r.objeto == objeto)]


def um(rel, regra, objeto=None):
    rs = achar(rel, regra, objeto)
    assert len(rs) == 1, f"esperava 1 resultado de {regra}/{objeto}, vieram {[(r.objeto, r.situacao) for r in rs]}"
    return rs[0]


def duas_aberturas(f, registro=None):
    """Avalia em duas aberturas do app (regras de ESTADO só confirmam na segunda)."""
    reg = registro or Registro(simular=True)
    avaliar(f, reg, abertura=1.0)
    return avaliar(f, reg, abertura=2.0)


# =========================================================== PCs inteiros
class TestPCsDiferentes(TesteBase):
    def test_pc_saudavel_diz_que_esta_tudo_bem(self):
        _m, rel = duas_aberturas(F.pc_gamer_saudavel())
        self.assertTrue(rel.tudo_certo)
        self.assertEqual(rel.recomendacoes, [])
        self.assertTrue(rel.mensagem.startswith("Nenhum problema encontrado"), rel.mensagem)
        self.assertEqual(um(rel, "R1").situacao, M.NADA)
        self.assertEqual(um(rel, "R2a").situacao, M.NADA)
        self.assertTrue(all(a["estado"].startswith("Saudável") for a in rel.saude_armazenamento))
        self.assertEqual(set(rel.regras_avaliadas), {"R1", "R2a", "R2b", "R7", "R11", "R12", "R13", "R14", "R19", "R20"})

    def test_sem_nenhum_dado_e_resultado_valido_nao_falha(self):
        _m, rel = avaliar(F.pc_sem_dados())
        self.assertTrue(rel.tudo_certo)
        self.assertEqual(rel.recomendacoes, [])
        self.assertIn("Não há evidência suficiente", rel.mensagem)
        self.assertEqual({r.regra for r in rel.nao_avaliadas},
                         {"R1", "R2a", "R2b", "R7", "R11", "R12", "R13", "R14", "R19", "R20"})
        for r in rel.nao_avaliadas:
            self.assertTrue(r.motivo, f"{r.regra} sem motivo")
            self.assertNotIn("erro interno", r.motivo)

    def test_notebook_modesto(self):
        _m, rel = duas_aberturas(F.pc_modesto_notebook())
        self.assertTrue(rel.tudo_certo, [r.titulo for r in rel.recomendacoes])
        self.assertEqual(um(rel, "R20").situacao, M.NADA)            # bateria: energia é escolha pessoal

    def test_pc_antigo_com_hd_e_4gb(self):
        _m, rel = duas_aberturas(F.pc_antigo_hd())
        self.assertEqual(um(rel, "R1").situacao, M.NADA)            # DDR3 1600 = 1600
        self.assertEqual(um(rel, "R13").situacao, M.NADA)
        self.assertEqual(achar(rel, "R14", "retrim|C:"), [])         # HD: não há TRIM a verificar
        self.assertIn("2015", um(rel, "R11").evidencias[0].texto)
        self.assertIn(um(rel, "R11"), rel.informacoes)              # idade do driver: só informação

    def test_regra_com_defeito_nao_derruba_o_motor(self):
        from core.inteligencia import regras
        quebrada = regras.Regra("RX", "Regra quebrada", "estado", lambda f, m: 1 / 0)
        m = Motor(Registro(simular=True), lista_regras=regras.REGRAS + [quebrada])
        rel = m.avaliar(F.pc_gamer_saudavel())
        rx = um(rel, "RX")
        self.assertEqual(rx.situacao, M.NAO_AVALIADO)
        self.assertIn("erro interno", rx.motivo)
        self.assertEqual(um(rel, "R1").regra, "R1")                 # as outras seguiram

    def test_motor_nao_altera_nada(self):
        duas_aberturas(F.pc_antigo_hd())
        self.assertNadaBloqueado()


# ===================================================================== R1
class TestR1VelocidadeRAM(TesteBase):
    def fatos(self, confs, modelos=None, nominais=None, bateria=False):
        f = F.pc_gamer_saudavel()
        n = len(confs)
        f.inventario.ram_modulos = [F.ModuloRAM(16 * F.GB, (nominais or [None] * n)[i], confs[i], "X",
                                                (modelos or ["KF3200C16D4/16GX"] * n)[i], f"S{i}") for i in range(n)]
        f.tem_bateria = bateria
        return f

    def test_abaixo_da_velocidade_e_hipotese_nunca_garantia(self):
        _m, rel = duas_aberturas(self.fatos([2133, 2133]))
        r = um(rel, "R1")
        self.assertEqual((r.situacao, r.nivel, r.tipo), (M.ACHADO, M.HIPOTESE, M.PROBLEMA))
        self.assertIn("NÃO garante", r.resumo)
        self.assertIn("fabricante da MEMÓRIA", r.alternativa)
        self.assertIn("velocidade OFICIAL", r.acao)
        self.assertIn("Médio", r.risco)

    def test_primeira_abertura_so_observa(self):
        _m, rel = avaliar(self.fatos([2133, 2133]))
        self.assertEqual(um(rel, "R1").situacao, M.OBSERVANDO)

    def test_quatro_modulos_ou_notebook_viram_informacao(self):
        for f in (self.fatos([2133] * 4), self.fatos([2133, 2133], bateria=True)):
            _m, rel = duas_aberturas(f)
            self.assertEqual(um(rel, "R1").tipo, M.INFORMATIVO)
            self.assertEqual(rel.recomendacoes, [])

    def test_kit_misto_usa_o_modulo_mais_lento(self):
        _m, rel = duas_aberturas(self.fatos([3200, 3200], ["CMK16GX4M1D3600C18", "KF3200C16D4/16GX"]))
        self.assertEqual(um(rel, "R1").situacao, M.NADA)

    def test_unidade_ambigua_e_dados_contraditorios_nao_concluem(self):
        _m, rel = avaliar(self.fatos([1600, 1600]))
        self.assertIn("ambígua", um(rel, "R1").motivo)
        _m, rel = avaliar(self.fatos([3200, 2133]))
        self.assertIn("contraditórios", um(rel, "R1").motivo)
        _m, rel = avaliar(self.fatos([2133, 2133], modelos=["SEMVELOC", "SEMVELOC"]))
        self.assertEqual(um(rel, "R1").situacao, M.NAO_AVALIADO)


# ===================================================================== R2
class TestR2Memoria(TesteBase):
    def com(self, ram_gb=8, uso=None, commit=None, pag=None):
        f = F.pc_gamer_saudavel()
        f.ram_total = ram_gb * F.GB
        f.metricas = {"ram.uso": uso or F.sessoes_de_uso(valor=40.0),
                      "ram.commit": commit or F.sessoes_de_uso(valor=40.0)}
        if pag is not None:
            f.metricas["ram.paginas_entrada"] = pag
        return f

    def episodios_em(self, dias, base, pico, duracao=8):
        def valor(i):
            return pico if 30 <= i < 30 + duracao else base
        linhas = []
        for d in dias:
            ini = F.AGORA - d * 86400 - 3 * 3600
            linhas += F.minutos(ini, 120, valor)
        return sorted(linhas)

    def test_pressao_recorrente_confirmada(self):
        _m, rel = avaliar(self.com(commit=self.episodios_em((0, 1, 2), 50.0, 95.0)))
        r = um(rel, "R2a")
        self.assertEqual((r.situacao, r.nivel), (M.ACHADO, M.CONFIRMADO))
        self.assertTrue(any(e.origem == M.DOCUMENTADO and "1/8 do disco" in e.texto for e in r.evidencias))

    def test_um_dia_so_fica_observando(self):
        linhas = self.episodios_em((0,), 50.0, 95.0) + F.sessoes_de_uso(dias=(3, 4), valor=50.0)
        _m, rel = avaliar(self.com(commit=sorted(linhas)))
        self.assertEqual(um(rel, "R2a").situacao, M.OBSERVANDO)

    def test_pico_curto_nao_conta(self):
        _m, rel = avaliar(self.com(commit=self.episodios_em((0, 1, 2), 50.0, 99.0, duracao=3)))
        self.assertEqual(um(rel, "R2a").situacao, M.NADA)

    def test_pouco_historico_e_dados_insuficientes(self):
        _m, rel = avaliar(self.com(commit=F.minutos(F.AGORA - 3600, 60, 40.0), uso=F.minutos(F.AGORA - 3600, 60, 40.0)))
        self.assertIn("histórico insuficiente", um(rel, "R2a").motivo)

    def test_seis_minutos_nao_concluem_nada_mesmo_com_memoria_critica(self):
        """Caso real do usuário: poucos minutos de histórico. Mesmo com memória a 99% e quase sem RAM livre,
        o motor diz que o histórico é insuficiente e quanto falta — sem antecipar conclusão alguma."""
        critico = F.minutos(F.AGORA - 600, 6, 99.0)
        _m, rel = avaliar(self.com(uso=critico, commit=critico))
        for regra in ("R2a", "R2b"):
            r = um(rel, regra)
            self.assertEqual(r.situacao, M.NAO_AVALIADO)
            self.assertIn("0,1 h de 3 h necessárias", r.motivo)
            self.assertIn("faltam 2,9 h", r.motivo)
            self.assertIn("Nenhuma conclusão", r.motivo)
        self.assertEqual(rel.recomendacoes + rel.observando, [])
    def test_minutos_incoerentes_sao_descartados(self):
        ruins = [(int(F.AGORA - 600), 50.0, 90.0, 10.0)] * 1 + [(int(F.AGORA - 540), 150.0, 150.0, 150.0)]
        _m, rel = avaliar(self.com(commit=F.sessoes_de_uso(valor=40.0) + ruins))
        r = um(rel, "R2a")
        self.assertEqual(r.situacao, M.NADA)
        self.assertTrue(any("incoerentes" in e.texto for e in r.evidencias))

    def test_64gb_com_10_porcento_livre_nao_e_falta(self):
        _m, rel = avaliar(self.com(ram_gb=64, uso=self.episodios_em((0, 1, 2), 50.0, 92.0)))   # 8% = 5 GB livres
        self.assertEqual(um(rel, "R2b").situacao, M.NADA)

    def test_8gb_falta_confirmada_so_com_paginacao_acima_do_normal(self):
        uso = self.episodios_em((0, 1, 2), 50.0, 96.0)                                          # 4% = 0,3 GB
        alta = self.episodios_em((0, 1, 2), 5.0, 400.0)
        _m, rel = avaliar(self.com(uso=uso, pag=alta))
        self.assertEqual((um(rel, "R2b").nivel, um(rel, "R2b").tipo), (M.CONFIRMADO, M.PROBLEMA))
        _m, rel = avaliar(self.com(uso=uso, pag=self.episodios_em((0, 1, 2), 5.0, 6.0)))
        r = um(rel, "R2b")
        self.assertEqual((r.nivel, r.tipo), (M.OBSERVACAO, M.INFORMATIVO))
        self.assertIn("sem sinal de prejuízo", r.titulo)
        _m, rel = avaliar(self.com(uso=uso))                                                    # sem o contador
        self.assertEqual(um(rel, "R2b").nivel, M.HIPOTESE)

    def test_paginacao_alta_sozinha_nunca_dispara(self):
        _m, rel = avaliar(self.com(pag=self.episodios_em((0, 1, 2), 5.0, 900.0)))
        self.assertEqual(um(rel, "R2b").situacao, M.NADA)


# ===================================================================== R7 / R11
class TestR7R11Video(TesteBase):
    def com_basico(self, pendente=False):
        f = F.pc_gamer_saudavel()
        f.inventario.gpus = [F.GPU("Adaptador de Vídeo Básico da Microsoft", "NVIDIA", True, None,
                                   "PCI\\VEN_10DE&DEV_2F04", "10.0.26100.1", "2006-06-21")]
        if pendente:
            f.reinicio_windows = {"wu": True, "cbs": False, "desde": F.AGORA - 600}
        return f

    def test_placa_real_com_driver_generico(self):
        _m, rel = duas_aberturas(self.com_basico())
        r = um(rel, "R7")
        self.assertEqual((r.situacao, r.nivel), (M.ACHADO, M.CONFIRMADO))
        self.assertIn("NVIDIA", r.titulo)

    def test_logo_apos_instalar_driver_aguarda_reinicio(self):
        _m, rel = duas_aberturas(self.com_basico(pendente=True))
        self.assertEqual(um(rel, "R7").situacao, M.OBSERVANDO)

    def test_idade_do_driver_nunca_vira_recomendacao(self):
        f = F.pc_gamer_saudavel()
        f.inventario.gpus[0].driver_data = "2019-01-01"
        _m, rel = duas_aberturas(f)
        r = um(rel, "R11")
        self.assertIn(r, rel.informacoes)
        self.assertEqual(r.acao, "")
        self.assertIn("escolha legítima", r.nao_sabemos)


# ===================================================================== R12
class TestR12Espaco(TesteBase):
    simular = False          # leituras com data persistem entre avaliações (pasta de testes)

    def com_livre(self, gb, agora, total=500):
        f = F.pc_gamer_saudavel()
        f.agora = agora
        f.volumes = [F.VolumeInfo("C:", "\\\\?\\Volume{c}\\", total * F.GB, int(gb * F.GB), "NTFS")]
        return f

    def test_confirma_so_depois_de_um_dia(self):
        reg = Registro()
        _m, rel = avaliar(self.com_livre(15, F.AGORA), reg)
        self.assertEqual(um(rel, "R12").situacao, M.OBSERVANDO)
        _m, rel = avaliar(self.com_livre(14, F.AGORA + 86400 + 60), reg)
        r = um(rel, "R12")
        self.assertEqual((r.situacao, r.tipo), (M.ACHADO, M.MANUTENCAO))

    def test_problema_confirma_em_uma_hora_e_folga_de_saida(self):
        reg = Registro()
        avaliar(self.com_livre(8, F.AGORA), reg)
        _m, rel = avaliar(self.com_livre(8, F.AGORA + 3700), reg)
        self.assertEqual(um(rel, "R12").tipo, M.PROBLEMA)
        _m, rel = avaliar(self.com_livre(12, F.AGORA + 7400), reg)          # 12 GB: ainda < 10 + 5 de folga
        self.assertEqual(um(rel, "R12").retrato["nivel"], "problema")
        _m, rel = avaliar(self.com_livre(40, F.AGORA + 9000), reg)
        self.assertEqual(um(rel, "R12").situacao, M.NADA)

    def test_porcentagem_nao_dispara(self):
        _m, rel = avaliar(self.com_livre(190, F.AGORA, total=2000), Registro())     # 9,5% de 2 TB
        self.assertEqual(um(rel, "R12").situacao, M.NADA)


# ===================================================================== R13
class TestR13SaudeDisco(TesteBase):
    def com(self, *discos):
        f = F.pc_gamer_saudavel()
        f.discos = list(discos)
        return f

    def test_alerta_do_dispositivo_aparece_na_primeira_abertura(self):
        for d in (F.disco(0, "SSD A", saude="Unhealthy"), F.disco(0, "SSD A", op=("Predictive Failure",))):
            _m, rel = avaliar(self.com(d))
            r = um(rel, "R13")
            self.assertEqual((r.situacao, r.nivel), (M.ACHADO, M.CONFIRMADO))
            self.assertIn("O Windows informa", r.titulo)
            self.assertIn(r, rel.recomendacoes)
            self.assertTrue(any(e.origem == M.DISPOSITIVO for e in r.evidencias))
            self.assertIn("não quer dizer que ele vai falhar hoje", r.resumo)   # sem alarmismo

    def test_contadores_sao_indicio_separado_do_alerta_do_dispositivo(self):
        _m, rel = avaliar(self.com(F.disco(0, "SSD A", desgaste_pct=100)))
        r = um(rel, "R13")
        self.assertIn("Indício nos contadores", r.titulo)
        self.assertEqual(r.evidencias[0].origem, M.CONTADORES)
        area = rel.saude_armazenamento[0]
        self.assertEqual(area["estado"], "Saudável (informado pelo Windows)")   # dado contraditório: os dois aparecem
        self.assertEqual(area["origem"], "indício por contadores")
        _m, rel = avaliar(self.com(F.disco(0, "SSD A", desgaste_pct=92)))
        self.assertEqual(um(rel, "R13").nivel, M.HIPOTESE)

    def test_erros_nao_corrigidos_aumentando(self):
        reg = Registro(simular=True)
        d = F.disco(0, "HD A", midia="HDD", bus="SATA", erros_nc_leitura=2, erros_nc_escrita=0)
        avaliar(self.com(d), reg)
        f = self.com(F.disco(0, "HD A", midia="HDD", bus="SATA", erros_nc_leitura=5, erros_nc_escrita=0))
        f.agora += 21 * 3600
        _m, rel = avaliar(f, reg, abertura=2.0)
        r = um(rel, "R13")
        self.assertEqual(r.nivel, M.HIPOTESE)
        self.assertIn("aumentaram de 2 para 5", r.evidencias[0].texto)

    def test_saude_desconhecida_nunca_aparece_como_saudavel(self):
        _m, rel = avaliar(self.com(F.disco(5, "Pendrive", midia="Unspecified", bus="USB", saude="Unknown")))
        r = um(rel, "R13")
        self.assertEqual(r.situacao, M.NAO_AVALIADO)
        self.assertIn("USB", r.motivo)
        self.assertTrue(rel.saude_armazenamento[0]["estado"].startswith("Desconhecida"))


# ===================================================================== R14
class TestR14Trim(TesteBase):
    def test_trim_desligado_com_ssd(self):
        f = F.pc_gamer_saudavel()
        f.trim = {"NTFS": False, "ReFS": True}
        _m, rel = duas_aberturas(f)
        r = um(rel, "R14", "windows")
        self.assertEqual((r.situacao, r.nivel, r.tipo), (M.ACHADO, M.CONFIRMADO, M.MANUTENCAO))

    def test_trim_desligado_sem_ssd_nao_importa(self):
        f = F.pc_antigo_hd()
        f.trim = {"NTFS": False, "ReFS": False}
        _m, rel = duas_aberturas(f)
        self.assertEqual(um(rel, "R14", "windows").situacao, M.NADA)

    def test_sem_confirmacao_e_desconhecido_nunca_desativado(self):
        for evs in ([], F.eventos_retrim(["C:", "E:"], idioma="desconhecido"), F.eventos_retrim(["C:"], dias_atras=60)):
            f = F.pc_gamer_saudavel()
            f.otimizacao = {"eventos": evs, "tarefa": "Ready"}
            _m, rel = duas_aberturas(f)
            r = um(rel, "R14", "retrim|E:")
            self.assertEqual(r.situacao, M.NAO_AVALIADO)
            self.assertIn("desconhecido", r.motivo)
            self.assertEqual(rel.recomendacoes, [])

    def test_retrim_reconhecido_em_ingles_e_portugues(self):
        for idioma in ("pt", "en"):
            f = F.pc_gamer_saudavel()
            f.otimizacao = {"eventos": F.eventos_retrim(["C:", "E:"], idioma=idioma), "tarefa": "Ready"}
            _m, rel = avaliar(f)
            self.assertEqual(um(rel, "R14", "retrim|C:").situacao, M.NADA)

    def test_cancelado_nao_e_nao_suportado(self):
        from core.inteligencia.fatos import classificar_otimizacao
        cancel = classificar_otimizacao({"id": 264, "op": "otimizar novamente", "vol": "SSD 2 (F:)",
                                         "cod": "O usuário cancelou a operação. (0x89000006)"})
        nsup = classificar_otimizacao({"id": 264, "op": "retrim", "vol": "(G:)", "cod": "(0x8900002A)"})
        self.assertEqual((cancel["letra"], cancel["cancelado"], cancel["nao_suportado"]), ("F:", True, False))
        self.assertTrue(nsup["nao_suportado"])

    def test_ssd_nao_reconhecido_e_tarefa_desligada_sao_hipoteses(self):
        f = F.pc_gamer_saudavel()
        f.discos[0].midia = "Unspecified"
        f.otimizacao["tarefa"] = "Disabled"
        _m, rel = duas_aberturas(f)
        self.assertEqual(um(rel, "R14", f"midia|{f.discos[0].id_unico}").nivel, M.HIPOTESE)
        self.assertEqual(um(rel, "R14", "tarefa").nivel, M.HIPOTESE)


# ===================================================================== R19 / R20
class TestR19R20(TesteBase):
    def test_reinicio_pendente_e_aviso_preso(self):
        f = F.pc_gamer_saudavel()
        f.pendentes_app = ["Agendamento de GPU acelerado por hardware"]
        _m, rel = avaliar(f)
        r = um(rel, "R19")
        self.assertEqual((r.nivel, r.tipo), (M.CONFIRMADO, M.INFORMATIVO))
        f = F.pc_gamer_saudavel()
        f.reinicio_windows = {"wu": True, "cbs": False, "desde": F.AGORA - 3 * 86400}   # antes do último boot
        _m, rel = avaliar(f)
        self.assertEqual(um(rel, "R19").nivel, M.HIPOTESE)

    def test_economia_de_energia_e_preferencia_nao_problema(self):
        from core.inteligencia.fatos import MODO_MELHOR_EFICIENCIA, PLANO_ECONOMIA
        for energia in ({"plano": PLANO_ECONOMIA, "plano_nome": "Economia de energia", "modo_ac": None},
                        {"plano": "381b4222-f694-41f0-9685-ff5bb260df2e", "plano_nome": "Equilibrado",
                         "modo_ac": MODO_MELHOR_EFICIENCIA}):
            f = F.pc_gamer_saudavel()
            f.energia = energia
            _m, rel = duas_aberturas(f)
            r = um(rel, "R20")
            self.assertIn(r, rel.preferencias)
            self.assertEqual(r.nivel, M.OBSERVACAO)
            self.assertTrue(rel.tudo_certo)                         # preferência não é problema
            self.assertIn("Se foi intencional, está tudo certo", r.resumo)

    def test_com_bateria_ou_no_break_nao_opina(self):
        from core.inteligencia.fatos import PLANO_ECONOMIA
        f = F.pc_gamer_saudavel()
        f.energia = {"plano": PLANO_ECONOMIA, "plano_nome": "Economia", "modo_ac": None}
        f.tem_bateria = True
        _m, rel = duas_aberturas(f)
        self.assertEqual(um(rel, "R20").situacao, M.NADA)


# ===================================================== decisões e hardware
class TestDecisoes(TesteBase):
    simular = False          # decisões precisam sobreviver entre aberturas (arquivo na pasta de testes)

    def espaco(self, gb, agora):
        f = F.pc_gamer_saudavel()
        f.agora = agora
        f.volumes = [F.VolumeInfo("C:", "\\\\?\\Volume{c}\\", 500 * F.GB, int(gb * F.GB), "NTFS")]
        return f

    def confirmado_r12(self):
        reg = Registro()
        avaliar(self.espaco(16, F.AGORA), reg, 1.0)
        m, rel = avaliar(self.espaco(16, F.AGORA + 90000), reg, 2.0)
        chave = um(rel, "R12").chave
        self.assertIn(um(rel, "R12"), rel.recomendacoes)
        return m, chave

    def test_ignorada_some_e_continua_consultavel_entre_aberturas(self):
        m, chave = self.confirmado_r12()
        m.ignorar(chave, "vou limpar depois")
        m2 = Motor(Registro(), abertura=3.0)                          # nova abertura do app, outro objeto
        rel = m2.avaliar(self.espaco(16, F.AGORA + 95000))
        self.assertEqual(rel.recomendacoes, [])
        self.assertEqual([r.chave for r in rel.ignoradas], [chave])
        self.assertEqual(m2.registro.decisoes(chave)[-1]["motivo"], "vou limpar depois")

    def test_volta_uma_vez_com_mudanca_relevante(self):
        m, chave = self.confirmado_r12()
        m.ignorar(chave)
        _m, rel = avaliar(self.espaco(7, F.AGORA + 100000), m.registro, 3.0)      # 16 GB → 7 GB: confirmando
        self.assertEqual(rel.recomendacoes, [])
        _m, rel = avaliar(self.espaco(7, F.AGORA + 104000), m.registro, 3.5)      # confirmado (1 h)
        self.assertIn(chave, rel.voltaram)
        self.assertIn("caiu de 16", rel.voltaram[chave])
        self.assertIn(chave, [r.chave for r in rel.recomendacoes])
        _m, rel = avaliar(self.espaco(7, F.AGORA + 105000), m.registro, 4.0)
        self.assertNotIn(chave, rel.voltaram)                     # "voltou" só uma vez...
        self.assertIn(chave, [r.chave for r in rel.recomendacoes])  # ...e continua visível até nova decisão
        m.ignorar(chave)
        _m, rel = avaliar(self.espaco(6.5, F.AGORA + 106000), m.registro, 5.0)
        self.assertEqual(rel.recomendacoes, [])                   # ignorar de novo vale para a nova situação

    def test_sem_mudanca_relevante_nao_insiste(self):
        m, chave = self.confirmado_r12()
        m.ignorar(chave)
        for i, gb in enumerate((15.5, 15, 14.8)):
            _m, rel = avaliar(self.espaco(gb, F.AGORA + 100000 + i * 1000), m.registro, 3.0 + i)
            self.assertEqual(rel.recomendacoes, [], f"insistiu com {gb} GB")

    def test_adiar_e_reativar(self):
        m, chave = self.confirmado_r12()
        agora = F.AGORA + 100000
        m.adiar(chave, dias=7, agora=agora)
        _m, rel = avaliar(self.espaco(16, agora + 3600), m.registro, 3.0)
        self.assertEqual([r.chave for r in rel.adiadas], [chave])
        _m, rel = avaliar(self.espaco(16, agora + 8 * 86400), m.registro, 4.0)
        self.assertIn(chave, [r.chave for r in rel.recomendacoes])
        m.ignorar(chave)
        m.reativar(chave)
        _m, rel = avaliar(self.espaco(16, agora + 9 * 86400), m.registro, 5.0)
        self.assertIn(chave, [r.chave for r in rel.recomendacoes])

    def test_resolvido_e_depois_de_volta_e_situacao_nova(self):
        m, chave = self.confirmado_r12()
        m.ignorar(chave)
        avaliar(self.espaco(80, F.AGORA + 100000), m.registro, 3.0)           # liberou espaço: resolvido
        self.assertEqual(m.registro.decisoes(chave)[-1]["decisao"], "expirou")
        avaliar(self.espaco(15, F.AGORA + 200000), m.registro, 4.0)
        _m, rel = avaliar(self.espaco(15, F.AGORA + 300000), m.registro, 5.0)
        self.assertIn(chave, [r.chave for r in rel.recomendacoes])

    def test_falha_de_sensor_nao_apaga_a_decisao(self):
        m, chave = self.confirmado_r12()
        m.ignorar(chave)
        f = self.espaco(16, F.AGORA + 100000)
        f.volumes, f.indisponivel["volumes"] = None, "WMI falhou"
        avaliar(f, m.registro, 3.0)
        self.assertEqual(m.registro.decisoes(chave)[-1]["decisao"], "ignorar")
        _m, rel = avaliar(self.espaco(16, F.AGORA + 101000), m.registro, 4.0)
        self.assertEqual(rel.recomendacoes, [])

    def test_silenciar_saude_do_disco_continua_visivel_na_area(self):
        reg = Registro()
        f = F.pc_gamer_saudavel()
        f.discos[1].saude = "Warning"
        m, rel = avaliar(f, reg, 1.0)
        chave = [r.chave for r in rel.recomendacoes if r.regra == "R13"][0]
        m.silenciar(chave)
        _m, rel = avaliar(f, reg, 2.0)
        self.assertNotIn(chave, [r.chave for r in rel.recomendacoes])
        linha = [a for a in rel.saude_armazenamento if a["chave"] == chave][0]
        self.assertTrue(linha["silenciado"])
        self.assertTrue(linha["estado"].startswith("Aviso"))
        f2 = copy.deepcopy(f)
        f2.discos[1].saude = "Unhealthy"                                      # piorou: avisa de novo
        _m, rel = avaliar(f2, reg, 3.0)
        self.assertIn(chave, rel.voltaram)
        self.assertIn(chave, [r.chave for r in rel.recomendacoes])
        with self.assertRaises(ValueError):
            m.silenciar("R12|qualquer")

    def test_disco_trocado_nao_herda_decisao(self):
        reg = Registro()
        f = F.pc_gamer_saudavel()
        f.discos[1].saude = "Warning"
        m, rel = avaliar(f, reg, 1.0)
        chave = [r.chave for r in rel.recomendacoes if r.regra == "R13"][0]
        m.ignorar(chave)
        f.discos[1] = F.disco(1, "Novo SSD", saude="Warning", uid="uid-novo")
        _m, rel = avaliar(f, reg, 2.0)
        self.assertEqual([r.objeto for r in rel.recomendacoes if r.regra == "R13"], ["uid-novo"])

    def test_modulos_trocados_sao_outro_objeto(self):
        f = F.pc_gamer_saudavel()
        _m, rel = avaliar(f, Registro())
        antes = um(rel, "R1").objeto
        f.inventario.ram_modulos = [F.ModuloRAM(32 * F.GB, 3600, 3600, "G.Skill", "F4-3600C16D-32GTZN", "A2")]
        _m, rel = avaliar(f, Registro())
        self.assertNotEqual(um(rel, "R1").objeto, antes)

    def test_aprendizado_bloqueia_nas_mesmas_condicoes(self):
        from core.inteligencia.motor import condicoes_do_pc
        f = F.pc_gamer_saudavel()
        f.trim = {"NTFS": False, "ReFS": True}
        reg = Registro()
        avaliar(f, reg, 1.0)
        reg.registrar_aprendizado("R14", condicoes_do_pc(f), "sem_efeito")
        _m, rel = avaliar(f, reg, 2.0)
        self.assertEqual([r.regra for r in rel.bloqueadas], ["R14"])
        self.assertIn("não teve efeito", rel.bloqueadas[0].motivo)
        g = copy.deepcopy(f)
        g.inventario.cpu.nome = "Outro processador"                           # outras condições: volta a valer
        _m, rel = avaliar(g, reg, 3.0)
        self.assertEqual(rel.bloqueadas, [])

    def test_arquivo_fica_na_pasta_isolada(self):
        from core import contexto
        reg = Registro()
        avaliar(F.pc_gamer_saudavel(), reg)
        self.assertTrue(os.path.normcase(reg.caminho).startswith(os.path.normcase(contexto.pasta_dados())))
        self.assertTrue(os.path.exists(reg.caminho))
