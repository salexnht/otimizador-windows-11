"""Os 8 ajustes seguros trazidos do autounattend (Schneegans): aplicar → conferir → desfazer
volta ao original, sem tocar no sistema de verdade (registro e chamadas simulados em memória)."""

import unittest
from unittest import mock

from core import catalogo, registro
from tests.base import TesteBase

IDS_NOVOS = ["atraso_inicializacao_off", "edge_segundo_plano_off", "entrega_p2p_off",
             "teclas_aderencia_off", "finalizar_tarefa_barra", "iniciar_recomendacoes_off",
             "terminar_configurar_off", "ultimo_acesso_off"]


def _tweak(tid):
    return next(t for _g, t in catalogo.tweaks_seguros() if t.id == tid)


class _RegistroFalso:
    """Registro em memória: {(hive, caminho, nome): (tipo, valor)}."""

    def __init__(self, inicial=None):
        self.d = dict(inicial or {})

    def ler(self, hive, caminho, nome):
        if (hive, caminho, nome) in self.d:
            tipo, valor = self.d[(hive, caminho, nome)]
            return {"existe": True, "tipo": tipo, "valor": valor}
        return {"existe": False, "tipo": None, "valor": None}

    def escrever(self, hive, caminho, nome, tipo, valor):
        self.d[(hive, caminho, nome)] = (tipo, valor)

    def apagar_valor(self, hive, caminho, nome):
        self.d.pop((hive, caminho, nome), None)

    def patches(self):
        return [mock.patch.object(registro, "ler", side_effect=self.ler),
                mock.patch.object(registro, "escrever", side_effect=self.escrever),
                mock.patch.object(registro, "apagar_valor", side_effect=self.apagar_valor)]


class TestCatalogo(TesteBase):
    def test_todos_estao_na_aba_segura(self):
        grupos = {t.id: g for g, t in catalogo.tweaks_seguros()}
        for tid in IDS_NOVOS:
            self.assertIn(tid, grupos, tid)
            self.assertEqual(_tweak(tid).aba, catalogo.ABA_SEGURA)
            self.assertEqual(_tweak(tid).risco, catalogo.RISCO_BAIXO)
        self.assertEqual(grupos["teclas_aderencia_off"], "Conforto")
        self.assertEqual(grupos["finalizar_tarefa_barra"], "Conforto")

    def test_ids_unicos(self):
        ids = [t.id for _g, t in catalogo.tweaks_seguros()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_entram_no_otimizar_agora(self):
        from core import otimizacao_maxima
        plano = otimizacao_maxima.planejar(admin=True)
        ids = {t.id for t in plano.pendentes + plano.ja_aplicados} | {t.id for t, _ in plano.indisponiveis}
        for tid in IDS_NOVOS:
            self.assertIn(tid, ids, tid)
        self.assertNadaBloqueado()

    def test_textos_preenchidos(self):
        for tid in IDS_NOVOS:
            t = _tweak(tid)
            self.assertTrue(t.nome.strip() and t.descricao.strip(), tid)
            for campo in ("ganho", "efeito_colateral", "como_desfazer"):
                self.assertTrue(t.o_que_acontece[campo].strip(), f"{tid}.{campo}")


class TestRegistro(TesteBase):
    simular = False

    def _ciclo(self, tid, inicial=None):
        reg = _RegistroFalso(inicial)
        antes = dict(reg.d)
        ps = reg.patches()
        for p in ps:
            p.start()
        try:
            t = _tweak(tid)
            self.assertFalse(t.get_estado().aplicado, tid)
            r = t.aplicar()
            self.assertTrue(r.ok, f"{tid}: {r.mensagem}")
            self.assertTrue(t.get_estado().aplicado, tid)
            r = t.desfazer()
            self.assertTrue(r.ok, f"{tid}: {r.mensagem}")
            self.assertEqual(reg.d, antes, tid)
        finally:
            for p in ps:
                p.stop()
        self.assertNadaBloqueado()

    def test_valores_ausentes(self):
        for tid in ("atraso_inicializacao_off", "edge_segundo_plano_off", "entrega_p2p_off",
                    "finalizar_tarefa_barra", "iniciar_recomendacoes_off", "terminar_configurar_off"):
            with self.subTest(tid=tid):
                self._ciclo(tid)

    def test_valor_existente_volta_igual(self):
        adv = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
        self._ciclo("iniciar_recomendacoes_off",
                    {("HKCU", adv, "Start_TrackDocs"): (catalogo.DW, 1),
                     ("HKCU", adv, "Start_IrisRecommendations"): (catalogo.DW, 1)})


class TestAderencia(TesteBase):
    simular = False

    def test_aplicar_tira_so_o_atalho_e_desfazer_volta(self):
        estado = {"f": 510}
        chamadas = []

        def definir(f):
            chamadas.append(f)
            estado["f"] = f
        with mock.patch.object(catalogo, "_aderencia_ler", side_effect=lambda: estado["f"]), \
                mock.patch.object(catalogo, "_aderencia_definir", side_effect=definir):
            t = _tweak("teclas_aderencia_off")
            self.assertFalse(t.get_estado().aplicado)
            self.assertTrue(t.aplicar().ok)
            self.assertEqual(chamadas[-1], 510 & ~catalogo.SKF_HOTKEYACTIVE)
            self.assertTrue(t.get_estado().aplicado)
            self.assertTrue(t.desfazer().ok)
            self.assertEqual(chamadas[-1], 510)
        self.assertNadaBloqueado()

    def test_leitura_real_nao_altera(self):
        flags = catalogo._aderencia_ler()
        self.assertIsInstance(flags, int)


class TestUltimoAcesso(TesteBase):
    simular = False

    def _rodar(self, inicial):
        reg = _RegistroFalso(inicial)
        antes = dict(reg.d)
        chave = ("HKLM", catalogo._FS, catalogo._ULTIMO_ACESSO)

        def fsutil(cmd, *a, **k):
            self.assertEqual(cmd[:4], ["fsutil", "behavior", "set", "disableLastAccess"])
            reg.d[chave] = (catalogo.DW, 0x80000001)
            return mock.Mock(ok=True, texto=lambda: "")
        ps = reg.patches() + [mock.patch.object(catalogo, "executar", side_effect=fsutil)]
        for p in ps:
            p.start()
        try:
            t = _tweak("ultimo_acesso_off")
            self.assertFalse(t.get_estado().aplicado)
            self.assertTrue(t.aplicar().ok)
            self.assertTrue(t.get_estado().aplicado)
            self.assertTrue(t.desfazer().ok)
            self.assertEqual(reg.d, antes)
        finally:
            for p in ps:
                p.stop()
        self.assertNadaBloqueado()

    def test_padrao_do_sistema_volta(self):
        self._rodar({("HKLM", catalogo._FS, catalogo._ULTIMO_ACESSO): (catalogo.DW, 0x80000002)})

    def test_valor_ausente_volta_ausente(self):
        self._rodar({})

    def test_ja_desligado_pelo_sistema_conta_como_aplicado(self):
        for v in (1, 0x80000001, 0x80000003):
            self.assertTrue(catalogo._ultimo_acesso_aplicado({"existe": True, "tipo": 4, "valor": v}))
        for v in (0, 0x80000000, 0x80000002):
            self.assertFalse(catalogo._ultimo_acesso_aplicado({"existe": True, "tipo": 4, "valor": v}))


if __name__ == "__main__":
    unittest.main()
