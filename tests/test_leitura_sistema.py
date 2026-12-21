"""LEITURA — consulta o estado REAL do Windows (registro, serviços, powercfg, discos,
sensores), mas não altera nada. A trava bloqueia qualquer tentativa de escrita."""

from tests.base import TesteBase

from core import apps, catalogo, catalogo_agressivo, diagnostico, inicializacao, limpeza, \
    restore_point, temperatura
from core.tweaks import Estado


def todos_os_tweaks():
    fixos = [t for _g, t in catalogo.tweaks_seguros() + catalogo_agressivo.tweaks_agressivos()]
    return fixos + inicializacao.tweaks_inicializacao() + apps.tweaks_apps()


class TestLeituraEstados(TesteBase):
    simular = False

    def test_todo_tweak_le_o_estado_sem_erro(self):
        for t in todos_os_tweaks():
            with self.subTest(t.id):
                e = t.get_estado()
                self.assertIsInstance(e, Estado)
                self.assertIsInstance(e.detalhe, str)
                self.assertFalse(e.detalhe.startswith("Erro ao ler"), e.detalhe)
                if e.disponivel:
                    self.assertIn(e.aplicado, (True, False))
        self.assertNadaBloqueado()

    def test_ids_unicos(self):
        ids = [t.id for t in todos_os_tweaks()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_todo_tweak_tem_textos_de_ajuda(self):
        for t in todos_os_tweaks():
            with self.subTest(t.id):
                for campo in ("ganho", "efeito_colateral", "como_desfazer"):
                    self.assertTrue(t.o_que_acontece[campo].strip(), campo)
                self.assertTrue(t.passos_aplicar())


class TestLeituraDiagnostico(TesteBase):
    simular = False

    def test_coletar(self):
        d = diagnostico.coletar()
        chaves = {i.chave for i in d.sistema}
        for c in ("uptime", "plano", "fast_startup", "hibernacao", "ram", "windows"):
            self.assertIn(c, chaves)
        self.assertTrue(d.discos, "nenhum disco detectado")
        for i in d.sistema + d.discos:
            self.assertTrue(i.valor)
            if i.progresso is not None:
                self.assertTrue(0 <= i.progresso <= 1, i.chave)
        self.assertNadaBloqueado()

    def test_temperatura_nunca_inventa_valor(self):
        l = temperatura.ler()
        if l.cpu is None:
            self.assertTrue(l.erro, "sem leitura e sem explicação")
        else:
            self.assertTrue(1 < l.cpu < 125)


class TestLeituraLimpezaEPonto(TesteBase):
    simular = False

    def test_medir_alvos(self):
        for a in limpeza.ALVOS:
            with self.subTest(a.id):
                m = limpeza.medir(a)
                self.assertGreaterEqual(m.bytes_total, 0)
                if a.tipo == "pastas":          # a Lixeira é contada pelo Windows, sem lista de arquivos
                    self.assertEqual(m.bytes_total, sum(t for _p, t in m.arquivos))

    def test_ultimo_ponto(self):
        p = restore_point.ultimo_ponto()   # None sem admin, Ponto com admin
        self.assertTrue(p is None or p.seq > 0)

class TestLeituraHardwareEMonitor(TesteBase):
    simular = False

    def test_inventario_real(self):
        from core import hardware
        inv = hardware.inventario(recarregar=True)
        self.assertIn(inv.cpu.fabricante, ("AMD", "Intel"))
        self.assertTrue(inv.cpu.nome)
        self.assertGreaterEqual(inv.cpu.threads, inv.cpu.nucleos)
        self.assertTrue(inv.gpus_reais, "nenhuma GPU física reconhecida")
        for g in inv.gpus:
            if "parsec" in g.nome.lower() or "basic display" in g.nome.lower():
                self.assertTrue(g.virtual, g.nome)
        self.assertTrue(inv.discos)
        self.assertGreater(inv.ram_total, 0)

    def test_todas_as_fontes_padrao_rodam_sem_erro(self):
        import time
        from core import fontes
        from core.monitor import Monitor
        m = Monitor()
        for f in fontes.fontes_padrao():
            m.registrar(f)
        fim = time.monotonic() + 5
        while time.monotonic() < fim:
            time.sleep(max(0.05, min(m.passo(), 0.5)))
        for e in m.estados():
            with self.subTest(e.nome):
                self.assertNotIn(e.status, ("erro_preparo", "suspensa"), e.motivo)
                if e.status == "indisponivel":
                    self.assertTrue(e.motivo, "indisponível sem explicar o motivo")
        v = m.valores()
        self.assertTrue(v["cpu.uso"].disponivel)
        self.assertTrue(v["ram.uso"].disponivel)
        self.assertTrue(v["app.ram"].disponivel)
        for d in m.definicoes():               # nenhum número fora do possível
            x = v[d.id]
            if x.disponivel and d.unidade == "%" and isinstance(x.valor, (int, float)):
                self.assertTrue(0 <= x.valor <= 100.5, f"{d.id}={x.valor}")
        m.encerrar()
        self.assertNadaBloqueado()


class TestMotorDiagnosticoNestePC(TesteBase):
    """Etapa 4a: coleta REAL (só leitura) + motor, com o diagnostico.db na pasta de testes."""
    simular = False

    def test_coleta_e_avaliacao_reais(self):
        import time
        from core.inteligencia.fatos import coletar
        from core.inteligencia.motor import Motor
        from core.inteligencia.registro import Registro
        t = time.perf_counter()
        f = coletar()
        dur = time.perf_counter() - t
        print(f"\n  coleta real: {dur:.1f} s · por parte (ms): {f.custo_ms}")
        print(f"  indisponível: {f.indisponivel or 'nada'}")
        rel = Motor(Registro()).avaliar(f)
        print(f"  motor: {rel.custo_ms} ms · {rel.mensagem}")
        for r in rel.todos():
            print(f"    {r.regra:4} {r.situacao:12} {r.nivel or '':11} {r.titulo} {('— ' + r.motivo) if r.motivo else ''}")
        self.assertEqual(set(rel.regras_avaliadas), {"R1", "R2a", "R2b", "R7", "R11", "R12", "R13", "R14", "R19", "R20"})
        self.assertFalse([r for r in rel.todos() if "erro interno" in (r.motivo or "")])
        self.assertLess(dur, 30)
        self.assertNadaBloqueado()
