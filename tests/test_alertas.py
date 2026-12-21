"""UNIDADE — avisos do Dashboard com dados sintéticos (sem conclusões precipitadas)."""

from tests.base import TesteBase
from tests.test_monitor import FonteFalsa, Relogio

from core import alertas
from core.monitor import Monitor


class TestAlertas(TesteBase):
    def setUp(self):
        super().setUp()
        self.r = Relogio()
        self.m = Monitor(relogio=self.r)
        self.f = FonteFalsa("x", self.r, intervalo=1.0, valores={
            "cpu.uso": 5.0, "sistema.ocioso": 0.0, "ram.disponivel": 30.0, "ram.total": 64.0,
            "ram.commit": 40.0, "ram.cache": 25.0, "disco.0.ativo": 0.0, "gpu.nv0.uso": 0.0,
            "cpu.temp": 50.0, "cpu.tjmax": 90.0})
        # grupos certos para as regras por prefixo
        self.f.preparar = self._preparar
        self.m.registrar(self.f)
        self.top = [("SearchIndexer.exe", 30.0)]
        self.av = alertas.Avaliador(self.m, relogio=self.r, top=lambda: self.top)

    def _preparar(self):
        from core.monitor import DefMetrica
        return [DefMetrica(i, i, i.rsplit(".", 1)[0], grafico=True) for i in self.f.valores]

    def correr(self, segundos, **valores):
        self.f.valores.update(valores)
        for _ in range(int(segundos)):
            self.r.t += 1.0
            self.m.passo()

    def ids(self):
        return {a.id for a in self.av.avaliar()}

    def test_cpu_alta_durante_uso_nao_e_problema(self):
        self.correr(90, **{"cpu.uso": 90.0, "sistema.ocioso": 5.0})
        self.assertNotIn("cpu_repouso", self.ids())

    def test_cpu_alta_em_repouso_gera_aviso_com_evidencias(self):
        self.correr(90, **{"cpu.uso": 60.0, "sistema.ocioso": 600.0})
        alertas_ = {a.id: a for a in self.av.avaliar()}
        self.assertIn("cpu_repouso", alertas_)
        a = alertas_["cpu_repouso"]
        self.assertEqual(a.nivel, "aviso")
        self.assertIn("SearchIndexer.exe", a.detalhe)
        self.assertIn("indexação", a.detalhe)                 # contexto do processo conhecido
        self.assertIn("legítima", a.detalhe)                   # não conclui que é problema
        self.assertEqual(a.evidencias["ocioso_s"], 600)

    def test_sem_dados_suficientes_nao_conclui(self):
        self.correr(20, **{"cpu.uso": 99.0, "sistema.ocioso": 600.0})   # só 20 s de dados
        self.assertNotIn("cpu_repouso", self.ids())

    def test_cache_alto_nao_e_pressao_de_memoria(self):
        self.correr(60, **{"ram.cache": 50.0, "ram.disponivel": 40.0})
        self.assertNotIn("ram_pressao", self.ids())

    def test_pouca_ram_disponivel_e_commit_alto(self):
        self.correr(40, **{"ram.disponivel": 3.0, "ram.commit": 95.0})
        ids = self.ids()
        self.assertIn("ram_pressao", ids)
        self.assertIn("commit_alto", ids)

    def test_disco_ocupado_informativo_em_uso_e_aviso_em_repouso(self):
        self.correr(70, **{"disco.0.ativo": 97.0, "sistema.ocioso": 10.0})
        a = {x.id: x for x in self.av.avaliar()}["disco:disco.0"]
        self.assertEqual(a.nivel, "info")
        self.correr(70, **{"sistema.ocioso": 600.0})
        a = {x.id: x for x in self.av.avaliar()}["disco:disco.0"]
        self.assertEqual(a.nivel, "aviso")

    def test_temperatura_so_alerta_com_limite_conhecido(self):
        self.correr(15, **{"cpu.temp": 89.0, "cpu.tjmax": 90.0})
        self.assertIn("cpu_temp", self.ids())
        self.av = alertas.Avaliador(self.m, relogio=self.r, top=lambda: [])
        self.correr(15, **{"cpu.temp": 99.0, "cpu.tjmax": None})          # limite desconhecido
        self.assertNotIn("cpu_temp", self.ids())

    def test_aviso_so_some_depois_de_30s_normal(self):
        self.correr(90, **{"cpu.uso": 60.0, "sistema.ocioso": 600.0})
        self.assertIn("cpu_repouso", self.ids())
        self.correr(70, **{"cpu.uso": 2.0})          # média de 60 s volta ao normal
        self.assertIn("cpu_repouso", self.ids())     # ainda não: precisa de 30 s normais
        self.correr(31)
        self.assertNotIn("cpu_repouso", self.ids())

    def test_gpu_ocupada_em_repouso(self):
        self.correr(90, **{"gpu.nv0.uso": 80.0, "sistema.ocioso": 600.0})
        self.assertTrue(any(i.startswith("gpu_repouso") for i in self.ids()))
