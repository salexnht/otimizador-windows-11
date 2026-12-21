"""UNIDADE — monitor adaptativo com fontes falsas e relógio falso (não lê o Windows)."""

import time

from tests.base import TesteBase

from core.monitor import (CUSTO_ABSOLUTO_MAX_MS, ERROS_PARA_SUSPENDER, SUSPENSAO_INICIAL_S, DefMetrica,
                          Fonte, FonteIndisponivel, Monitor)


class Relogio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FonteFalsa(Fonte):
    def __init__(self, id_, relogio, custo_s=0.0, valores=None, grupo="g", intervalo=1.0, maximo=16.0):
        self.id, self.nome = id_, f"Fonte {id_}"
        self.intervalo_base, self.intervalo_max = intervalo, maximo
        self.r, self.custo_s, self.chamadas, self.falhar = relogio, custo_s, 0, False
        self.valores = valores if valores is not None else {f"{id_}.x": 42.0}
        self.grupo = grupo
        self.titulos_grupo = {grupo: f"Grupo {grupo}"}

    def preparar(self):
        return [DefMetrica(i, i, self.grupo, "%", principal=(n == 0), grafico=True, estatistica=True)
                for n, i in enumerate(self.valores)]

    def ler(self):
        self.chamadas += 1
        self.r.t += self.custo_s
        if self.falhar:
            raise OSError("sensor travou")
        return dict(self.valores)


def rodar(m, r, segundos, passo=0.25):
    fim = r.t + segundos
    while r.t < fim:
        m.passo()
        r.t += passo


class TestMonitor(TesteBase):
    def setUp(self):
        super().setUp()
        self.r = Relogio()
        self.m = Monitor(relogio=self.r)

    def estado(self, id_):
        return next(e for e in self.m.estados() if e.id == id_)

    def test_leitura_cara_aumenta_o_intervalo_so_daquela_fonte(self):
        cara = FonteFalsa("cara", self.r, custo_s=CUSTO_ABSOLUTO_MAX_MS / 1000 * 2)   # 300 ms por leitura
        barata = FonteFalsa("barata", self.r)
        self.m.registrar(cara)
        self.m.registrar(barata)
        rodar(self.m, self.r, 120)
        ec, eb = self.estado("cara"), self.estado("barata")
        self.assertEqual(ec.status, "lenta")
        self.assertEqual(ec.intervalo, cara.intervalo_max)          # dobrou até o teto
        self.assertIn("intervalo aumentado", ec.motivo)
        self.assertEqual((eb.status, eb.intervalo), ("ativa", 1.0))  # a outra não foi afetada

    def test_volta_ao_intervalo_base_quando_fica_barata(self):
        f = FonteFalsa("f", self.r, custo_s=0.5)
        self.m.registrar(f)
        rodar(self.m, self.r, 60)
        self.assertGreater(self.estado("f").intervalo, 1.0)
        f.custo_s = 0.0
        rodar(self.m, self.r, 2000, passo=1.0)
        e = self.estado("f")
        self.assertEqual((e.status, e.intervalo), ("ativa", 1.0))

    def test_erros_seguidos_suspendem_sem_afetar_as_outras(self):
        ruim, boa = FonteFalsa("ruim", self.r), FonteFalsa("boa", self.r)
        self.m.registrar(ruim)
        self.m.registrar(boa)
        rodar(self.m, self.r, 2)
        ruim.falhar = True
        rodar(self.m, self.r, ERROS_PARA_SUSPENDER + 1)
        e = self.estado("ruim")
        self.assertEqual(e.status, "suspensa")
        self.assertIn("erros seguidos", e.motivo)
        v = self.m.valores()
        self.assertFalse(v["ruim.x"].disponivel)                    # não repete valor antigo como atual
        self.assertTrue(v["boa.x"].disponivel)
        chamadas = ruim.chamadas
        rodar(self.m, self.r, SUSPENSAO_INICIAL_S - 5)
        self.assertEqual(ruim.chamadas, chamadas)                   # suspensa = não é chamada
        boa_antes = boa.chamadas
        ruim.falhar = False          # o sensor "volta" enquanto a fonte ainda está suspensa
        rodar(self.m, self.r, 10)    # passa o fim da suspensão: tenta de novo e dá certo
        self.assertGreater(boa.chamadas, boa_antes)
        self.assertEqual(self.estado("ruim").status, "ativa")
        self.assertTrue(self.m.valores()["ruim.x"].disponivel)

    def test_suspensoes_repetidas_aumentam_o_tempo(self):
        f = FonteFalsa("f", self.r)
        f.falhar = True
        self.m.registrar(f)
        rodar(self.m, self.r, 5)
        primeira = self.estado("f").suspensa_ate - self.r.t
        rodar(self.m, self.r, SUSPENSAO_INICIAL_S + 5)
        segunda = self.estado("f").suspensa_ate - self.r.t
        self.assertGreater(segunda, primeira)

    def test_fonte_indisponivel_nao_e_mais_chamada(self):
        class Sem(FonteFalsa):
            def preparar(self):
                raise FonteIndisponivel("sem placa NVIDIA")
        s, ok = Sem("sem", self.r), FonteFalsa("ok", self.r)
        self.m.registrar(s)
        self.m.registrar(ok)
        rodar(self.m, self.r, 10)
        e = self.estado("sem")
        self.assertEqual((e.status, e.motivo), ("indisponivel", "sem placa NVIDIA"))
        self.assertEqual(s.chamadas, 0)
        self.assertTrue(self.m.valores()["ok.x"].disponivel)

    def test_erro_ao_preparar_fica_registrado(self):
        class Quebra(FonteFalsa):
            def preparar(self):
                raise ValueError("biblioteca corrompida")
        self.m.registrar(Quebra("q", self.r))
        rodar(self.m, self.r, 3)
        e = self.estado("q")
        self.assertEqual(e.status, "erro_preparo")
        self.assertIn("biblioteca corrompida", e.motivo)

    def test_valor_ausente_vira_indisponivel_com_motivo(self):
        f = FonteFalsa("f", self.r, valores={"f.a": None, "f.b": (None, "esta placa não informa consumo"), "f.c": 7.0})
        self.m.registrar(f)
        rodar(self.m, self.r, 2)
        v = self.m.valores()
        self.assertFalse(v["f.a"].disponivel)
        self.assertEqual(v["f.b"].motivo, "esta placa não informa consumo")
        self.assertEqual((v["f.c"].valor, v["f.c"].disponivel), (7.0, True))

    def test_fonte_nova_aparece_sem_mudar_nada(self):
        self.m.registrar(FonteFalsa("a", self.r))
        rodar(self.m, self.r, 2)
        versao = self.m.versao_defs
        self.m.registrar(FonteFalsa("nova", self.r, grupo="sensor_futuro", valores={"nova.temp": 30.0}))
        rodar(self.m, self.r, 2)
        self.assertGreater(self.m.versao_defs, versao)
        self.assertIn("nova.temp", [d.id for d in self.m.definicoes()])
        self.assertEqual(self.m.titulo_grupo("sensor_futuro"), "Grupo sensor_futuro")

    def test_estatistica_media_e_pico(self):
        f = FonteFalsa("app", self.r, valores={"app.cpu": 1.0})
        self.m.registrar(f)
        for v in (1.0, 3.0, 2.0, 10.0, 4.0):
            f.valores["app.cpu"] = v
            self.r.t += 1.0
            self.m.passo()
        e = self.m.estatistica("app.cpu")
        self.assertEqual(e["pico"], 10.0)
        self.assertAlmostEqual(e["media"], 4.0)

    def test_sem_assinante_a_thread_nao_le(self):
        m = Monitor()   # relógio real, thread real
        f = FonteFalsa("f", relogio=lambda: 0)
        f.r = type("R", (), {"t": 0})()
        m.registrar(f)
        m.assinar("teste")
        time.sleep(0.6)
        m.cancelar("teste")
        time.sleep(0.2)
        n = f.chamadas
        self.assertGreater(n, 0)
        time.sleep(1.5)
        self.assertEqual(f.chamadas, n)          # pausado: nenhuma leitura
        self.assertFalse(m.ativo)
        m.encerrar()

    def test_tres_situacoes_distintas(self):
        from core.monitor import ERRO, INDISPONIVEL, SUSPENSO, categoria

        class Sem(FonteFalsa):
            def preparar(self):
                raise FonteIndisponivel("sem o recurso")
        sem, falha = Sem("sem", self.r), FonteFalsa("falha", self.r)
        self.m.registrar(sem)
        self.m.registrar(falha)
        rodar(self.m, self.r, 2)
        falha.falhar = True
        self.m.passo()
        self.r.t += 1.0
        self.m.passo()
        e = self.estado("falha")
        self.assertEqual((e.status, categoria(e.status)), ("erro", ERRO))           # 1 erro: ERRO
        self.assertEqual(self.m.valores()["falha.x"].situacao, ERRO)
        self.assertIn("erro na última leitura", self.m.valores()["falha.x"].motivo)
        rodar(self.m, self.r, ERROS_PARA_SUSPENDER + 1)
        e = self.estado("falha")
        self.assertEqual((e.status, categoria(e.status)), ("suspensa", SUSPENSO))   # vários: SUSPENSO
        self.assertEqual(self.m.valores()["falha.x"].situacao, SUSPENSO)
        self.assertEqual(categoria(self.estado("sem").status), INDISPONIVEL)       # não existe: INDISPONÍVEL
        falha.falhar = False
        rodar(self.m, self.r, SUSPENSAO_INICIAL_S * 3)
        self.assertEqual(self.estado("falha").status, "ativa")                    # recuperou
        self.assertEqual(self.m.valores()["falha.x"].situacao, "ok")

class TestCicloDeVida(TesteBase):
    def test_encerrar_esquece_assinantes(self):
        """Uma janela fechada não pode deixar o monitor 'ativo' para a próxima."""
        m = Monitor()
        m.assinar("cpu")
        self.assertTrue(m.ativo)
        m.encerrar()
        self.assertFalse(m.ativo)

class TestFonteTemperaturaSemAdmin(TesteBase):
    def test_sem_admin_nao_carrega_o_dotnet(self):
        """Sem administrador a leitura de temperatura não funciona: não pode carregar o .NET (~33 MB) à toa."""
        from unittest import mock
        from core import fontes, temperatura
        with mock.patch.object(fontes, "_eh_admin", return_value=False), \
                mock.patch.object(temperatura, "ler", side_effect=AssertionError("carregou o .NET sem admin")) as ler:
            with self.assertRaises(FonteIndisponivel) as e:
                fontes.FonteSensoresCPU().preparar()
            ler.assert_not_called()
        self.assertIn("administrador", str(e.exception))
