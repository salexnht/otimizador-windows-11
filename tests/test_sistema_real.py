"""SISTEMA — escrita REAL no registro, mas SOMENTE na chave de teste
HKCU\\Software\\OtimizadorTeste (criada e apagada pelo próprio teste).
Nenhuma configuração do Windows é tocada: a trava continua ativa e bloqueia
qualquer outro caminho.

Não roda por padrão. Para executar:  rodar_testes.bat sistema
"""

import os
import unittest
import winreg

from tests.base import CHAVE_TESTE, TesteBase

from core import backup, registro
from core.tweaks import ABA_SEGURA, RegistryTweak, RegValor

ATIVO = os.environ.get("OTIMIZADOR_TESTE_SISTEMA") == "1"


@unittest.skipUnless(ATIVO, "categoria 'sistema' desligada (use: rodar_testes.bat sistema)")
class TestRegistroReal(TesteBase):
    simular = False

    def tearDown(self):
        try:
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, CHAVE_TESTE, winreg.KEY_WOW64_64KEY, 0)
        except OSError:
            pass
        super().tearDown()

    def test_ler_escrever_apagar(self):
        for tipo, valor in ((winreg.REG_DWORD, 7), (winreg.REG_SZ, "texto"),
                            (winreg.REG_BINARY, "03000000aabbcc")):
            registro.escrever("HKCU", CHAVE_TESTE, "V", tipo, valor)
            self.assertEqual(registro.ler("HKCU", CHAVE_TESTE, "V"), {"existe": True, "tipo": tipo, "valor": valor})
        registro.apagar_valor("HKCU", CHAVE_TESTE, "V")
        self.assertFalse(registro.ler("HKCU", CHAVE_TESTE, "V")["existe"])
        registro.apagar_valor("HKCU", CHAVE_TESTE, "NaoExiste")   # não deve dar erro

    def test_tweak_real_aplica_e_desfaz(self):
        registro.escrever("HKCU", CHAVE_TESTE, "A", winreg.REG_DWORD, 1)
        t = RegistryTweak([RegValor("HKCU", CHAVE_TESTE, "A", otimizado=0, padrao=1),
                           RegValor("HKCU", CHAVE_TESTE, "B", otimizado=5)],
                          id="teste_real", nome="Teste real", aba=ABA_SEGURA)
        self.assertTrue(t.aplicar().ok)
        self.assertEqual(registro.ler("HKCU", CHAVE_TESTE, "A")["valor"], 0)
        self.assertEqual(registro.ler("HKCU", CHAVE_TESTE, "B")["valor"], 5)
        self.assertTrue(backup.tem("teste_real"))
        self.assertTrue(t.desfazer().ok)
        self.assertEqual(registro.ler("HKCU", CHAVE_TESTE, "A")["valor"], 1)
        self.assertFalse(registro.ler("HKCU", CHAVE_TESTE, "B")["existe"])
        self.assertNadaBloqueado()
