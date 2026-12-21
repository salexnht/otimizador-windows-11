"""LEITURA (jogos) — consultas reais ao Windows, sem alterar nada.

• assinatura digital pelo próprio Windows: arquivo sem assinatura e arquivo assinado por outro emissor
  (um programa da Microsoft) são recusados;
• uso de GPU por processo (contadores do Gerenciador de Tarefas);
• teste real OPCIONAL: se a variável OTIMIZADOR_PRESENTMON apontar para o PresentMon de console e o
  teste rodar como administrador, captura o dwm.exe por 3 s (o data/ real nunca é usado).
"""

import os
import unittest

import psutil

from tests.base import TesteBase

from core import admin, contexto
from core.jogos import captura as C
from core.jogos import presentmon as PM


class TestJogosLeitura(TesteBase):
    simular = False

    def test_arquivo_sem_assinatura_recusado(self):
        p = os.path.join(contexto.pasta_dados(), "sem_assinatura.exe")
        with open(p, "wb") as f:
            f.write(b"MZ" + b"\0" * 1024)
        a = PM.verificar_assinatura(p)
        self.assertFalse(a.valida_intel)
        self.assertTrue(a.motivo)

    def test_assinatura_de_outro_emissor_recusada(self):
        p = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe")
        a = PM.verificar_assinatura(p)
        self.assertFalse(a.valida_intel)
        if a.status == "Valid":
            self.assertIn("outro emissor", a.motivo)
            self.assertIn("Microsoft", a.assinante)

    def test_uso_de_gpu_por_processo(self):
        try:
            uso = C.uso_gpu_por_processo(0.5)
        except OSError as e:
            self.skipTest(f"contador de GPU indisponível: {e}")
        for pid, v in uso.items():
            self.assertIsInstance(pid, int)
            self.assertGreaterEqual(v, 0.0)
            self.assertLessEqual(v, 100.0)
        lista = C.listar_processos(mostrar_todos=True, amostra_s=0.5)
        self.assertTrue(lista["processos"])
        self.assertNotIn(os.getpid(), [p["pid"] for p in lista["processos"]])

    @unittest.skipUnless(os.environ.get("OTIMIZADOR_PRESENTMON"), "OTIMIZADOR_PRESENTMON não definida")
    def test_captura_real_dwm_3s(self):
        if not admin.eh_admin():
            self.skipTest("precisa rodar como administrador")
        exe = os.environ["OTIMIZADOR_PRESENTMON"]
        sha = PM.sha256_arquivo(exe)
        v = PM.versao_por_sha(sha)
        if v is None and not PM.verificar_assinatura(exe).valida_intel:
            self.skipTest("o executável indicado não é um PresentMon validado nem assinado pela Intel")
        dwm = next((p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "dwm.exe"),
                   None)
        if dwm is None:
            self.skipTest("dwm.exe não encontrado")
        pronto = PM.Pronto([exe], v.versao if v else None, sha, v is not None, exe)
        r = C.capturar(dwm, 3, pronto=pronto)
        self.assertIn(r["situacao"], ("completa", "parcial", "inconclusiva"), r["motivo"])
        if r["resultado"]:
            self.assertGreater(r["resultado"]["quadros_apresentados"], 0)
            print(f"\n   dwm.exe por 3 s: {r['resultado']['fps_medio']} FPS, colunas OK; custo: {r['custo']}")
