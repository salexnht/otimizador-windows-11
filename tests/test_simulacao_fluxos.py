"""SIMULAÇÃO — executa os fluxos completos (aplicar, desfazer, lote, limpeza) em modo
simulação e confere, lendo o Windows antes e depois, que NADA mudou."""

import os

from tests.base import TesteBase
from tests.test_leitura_sistema import todos_os_tweaks

from core import aplicador, backup, contexto, limpeza


def foto(tweaks):
    return {t.id: t.capturar() for t in tweaks}


class TestSimulacao(TesteBase):
    simular = True

    def test_aplicar_e_desfazer_tudo_sem_mudar_o_windows(self):
        tweaks = [t for t in todos_os_tweaks() if t.get_estado().disponivel]
        antes = foto(tweaks)
        for t in tweaks:
            with self.subTest(t.id):
                r = t.aplicar()
                self.assertTrue(r.ok, r.mensagem)
                self.assertTrue(t.get_estado().aplicado)
                r = t.desfazer()
                self.assertTrue(r.ok, r.mensagem)
                self.assertFalse(t.get_estado().aplicado)
        self.assertEqual(foto(tweaks), antes, "o estado real mudou durante a simulação")
        self.assertFalse(os.path.exists(backup.caminho_backup()), "simulação gravou backup.json")
        self.assertNadaBloqueado()

    def test_lote_simulado_completo(self):
        tweaks = [t for t in todos_os_tweaks() if t.get_estado().disponivel]
        antes = foto(tweaks)
        res = aplicador.executar_lote([(t, aplicador.APLICAR) for t in tweaks])
        self.assertTrue(all(r.resultado.ok for r in res))
        res = aplicador.executar_lote([(t, aplicador.DESFAZER) for t in tweaks])
        self.assertTrue(all(r.resultado.ok for r in res))
        self.assertEqual(foto(tweaks), antes)
        self.assertNadaBloqueado()

    def test_limpeza_simulada_nao_apaga(self):
        for a in limpeza.ALVOS:
            with self.subTest(a.id):
                m = limpeza.medir(a)
                r = limpeza.limpar(a, m)
                self.assertEqual((r.apagados, r.bytes_liberados), (0, 0))
        ok, msg = limpeza.limpar_dism()
        self.assertTrue(ok)
        self.assertIn("Simulado", msg)
        self.assertNadaBloqueado()

    def test_log_marca_simulacao(self):
        t = todos_os_tweaks()[0]
        t.aplicar()
        from core import logger
        self.assertTrue(all("SIMULAÇÃO" in l for l in logger.ler_linhas()))
        self.assertTrue(contexto.simular())
