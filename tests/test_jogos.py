"""JOGOS (Etapa 5a) — sem jogo real, sem PresentMon real, sem internet e sem alterar o Windows.

• CSV e estatísticas: valores conferidos contra contas feitas à mão (comentadas em cada teste);
• jogos.db: as mesmas provas de integridade, migração e recuperação do diagnostico.db;
• retenção dos CSVs brutos: limite de 20, limite de espaço, preservadas intactas;
• PresentMon: download contra um servidor LOCAL (127.0.0.1), SHA, assinatura (verificador falso),
  seleção manual, remoção só do que o manifesto lista, SHA conferido antes de cada captura;
• captura: PresentMon FALSO (tests/presentmon_falso.py) — erro, travamento (vigia), sem CSV, truncado,
  colunas diferentes, eventos perdidos, jogo fechando, sem administrador, uma captura por vez;
• Job Object: fechar o handle mata o processo filho.
"""

import glob
import hashlib
import http.server
import json
import os
import socketserver
import sqlite3
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest import mock

from tests.base import TesteBase

from core import contexto
from core.jogos import captura as C
from core.jogos import csv_pm, estatisticas as E, presentmon as PM
from core.jogos import registro as RJ

FALSO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "presentmon_falso.py")
CAB = ("Application,ProcessID,SwapChainAddress,PresentRuntime,PresentMode,CPUStartTime,MsCPUBusy,MsGPUBusy,"
       "DisplayedTime,MsBetweenPresents,MsBetweenDisplayChange")


def csv_texto(quadros, pid=10, sc="0x1"):
    """quadros = [(ms, exibido)] → texto CSV no formato da 2.6.0 (colunas mínimas)."""
    linhas, t = [CAB], 0.0
    for ms, exib in quadros:
        d = f"{ms}" if exib else "NA"
        linhas.append(f"jogo.exe,{pid},{sc},DXGI,Hardware: Independent Flip,{t},{ms * 0.4},{ms * 0.95},{d},{ms},{d}")
        t += ms
    return "\n".join(linhas) + "\n"


def q(ms, exibido=True, cpu=None, gpu=None):
    return csv_pm.Quadro(None, ms, exibido, None, cpu, gpu)


# ======================================================================= estatísticas
class TestEstatisticas(TesteBase):
    def test_percentil_linear(self):
        # [10, 20, 30, 40]: p50 → posição 1,5 → 20 + 0,5·10 = 25; p99 → posição 2,97 → 30 + 0,97·10 = 39,7
        self.assertAlmostEqual(E.percentil([10, 20, 30, 40], 0.5), 25.0)
        self.assertAlmostEqual(E.percentil([10, 20, 30, 40], 0.99), 39.7)
        self.assertEqual(E.percentil([7.0], 0.99), 7.0)
        self.assertIsNone(E.percentil([], 0.5))

    def test_fps_e_lows_conferidos_a_mao(self):
        # 990 quadros de 10 ms + 10 de 20 ms = 10.100 ms para 1000 quadros → FPS médio 1000 / 10,1 s = 99,01
        # p99: posição 999·0,99 = 989,01 → entre 10 (idx 989) e 20 (idx 990): 10 + 0,01·10 = 10,1 → 1% low 99,01
        # p99,9: posição 998,001 → entre 20 e 20 = 20 → 0,1% low = 50
        quadros = [q(10.0)] * 990 + [q(20.0)] * 10
        r = E.calcular(quadros)
        self.assertEqual(r["quadros_apresentados"], 1000)
        self.assertAlmostEqual(r["fps_medio"], 99.01, places=2)
        self.assertAlmostEqual(r["quadro_ms"]["p99"], 10.1, places=3)
        self.assertAlmostEqual(r["low_1"], 99.01, places=2)
        self.assertAlmostEqual(r["low_01"], 50.0, places=2)
        self.assertEqual(r["quadro_ms"]["p50"], 10.0)
        self.assertEqual(r["quadros_exibidos"], 1000)
        self.assertEqual(r["quadros_descartados"], 0)

    def test_lows_exigem_quadros_suficientes(self):
        r = E.calcular([q(10.0)] * 50)
        self.assertIsNone(r["low_1"])
        self.assertIsNone(r["low_01"])
        self.assertTrue(any("1% low" in a for a in r["avisos"]))
        r = E.calcular([q(10.0)] * 500)
        self.assertIsNotNone(r["low_1"])
        self.assertIsNone(r["low_01"])

    def test_exibidos_e_descartados(self):
        r = E.calcular([q(10.0, exibido=(i % 4 != 0)) for i in range(400)])
        self.assertEqual(r["quadros_exibidos"], 300)
        self.assertEqual(r["quadros_descartados"], 100)
        self.assertAlmostEqual(r["fps_exibido"], 75.0)          # 300 quadros em 4 s
        r = E.calcular([q(10.0, exibido=None)] * 200)
        self.assertIsNone(r["quadros_exibidos"])

    def test_travadas_definicao(self):
        ms = [10.0] * 100
        ms[50] = 30.0     # 30 > 2·10 e 30 > 10 + 8 → travada
        ms[70] = 19.0     # 19 < 20 → não
        ms[5] = 50.0      # menos de 10 quadros antes → ainda não avalia
        tr = E.travadas(ms)
        self.assertEqual([t["indice"] for t in tr], [50])
        self.assertEqual(tr[0]["mediana_ms"], 10.0)
        # 2× a mediana, mas sem passar de mediana + 8 ms → não é travada (FPS muito alto)
        ms = [3.0] * 50
        ms[30] = 7.0      # 7 > 6, mas 7 < 3 + 8
        self.assertEqual(E.travadas(ms), [])

    def test_travadas_tempo_quando(self):
        tr = E.travadas([10.0] * 20 + [40.0])
        self.assertEqual(tr[0]["t_s"], 0.2)                    # soma dos 20 quadros anteriores

    def test_limitante_e_sempre_hipotese(self):
        n = 200
        gpu = E.limitante([10.0] * n, [4.0] * n, [9.5] * n)
        self.assertEqual(gpu["hipotese"], "gpu")
        self.assertEqual(gpu["nivel"], "hipótese")
        self.assertTrue(gpu["alternativas"])
        self.assertEqual(E.limitante([10.0] * n, [9.0] * n, [5.0] * n)["hipotese"], "cpu")
        self.assertEqual(E.limitante([16.6] * n, [4.0] * n, [6.0] * n)["hipotese"], "espera")
        self.assertIsNone(E.limitante([10.0] * n, [], [])["hipotese"])

    def test_nenhum_quadro(self):
        self.assertEqual(E.calcular([])["motivo"], "nenhum quadro capturado")


# ======================================================================= CSV
class TestCSV(TesteBase):
    def test_formato_260_e_na(self):
        r = csv_pm.ler_texto(csv_texto([(10.0, True), (12.0, False), (11.0, True)]))
        sc = r.principal()
        self.assertEqual(len(sc.quadros), 3)
        self.assertEqual([x.exibido for x in sc.quadros], [True, False, True])
        self.assertIsNone(sc.quadros[1].ms_exibicao)
        self.assertEqual(sc.quadros[0].cpu_ms, 4.0)
        self.assertEqual(r.usadas["quadro"], "MsBetweenPresents")
        self.assertEqual(sc.modos, {"Hardware: Independent Flip": 3})

    def test_nomes_antigos_aceitos(self):
        v23 = "Application,ProcessID,SwapChainAddress,CPUStartTime,FrameTime,CPUBusy,GPUBusy,DisplayedTime\n" \
              "a.exe,1,0x1,0.0,16.6,5.0,15.0,16.6\n"
        r = csv_pm.ler_texto(v23)
        self.assertEqual(r.usadas["quadro"], "FrameTime")
        self.assertEqual(r.principal().quadros[0].gpu_ms, 15.0)
        v1 = "Application,ProcessID,SwapChainAddress,TimeInSeconds,msBetweenPresents,Dropped\n" \
             "a.exe,1,0x1,1.5,16.6,1\na.exe,1,0x1,1.52,16.6,0\n"
        r = csv_pm.ler_texto(v1)
        self.assertEqual(r.principal().quadros[0].t_ms, 1500.0)              # segundos → ms
        self.assertEqual([x.exibido for x in r.principal().quadros], [False, True])

    def test_colunas_desconhecidas_sao_versao_incompativel(self):
        with self.assertRaises(csv_pm.FormatoIncompativel) as cm:
            csv_pm.ler_texto("Programa,Id,Quadro\nx,1,10\n")
        self.assertIn("versão incompatível", str(cm.exception))

    def test_varias_swapchains(self):
        texto = csv_texto([(10.0, True)] * 30) + "\n".join(csv_texto([(40.0, True)] * 5, sc="0x2").splitlines()[1:])
        r = csv_pm.ler_texto(texto)
        self.assertEqual(len(r.swapchains), 2)
        self.assertEqual(r.principal().endereco, "0x1")
        self.assertEqual([s.endereco for s in r.outras()], ["0x2"])

    def test_truncado_e_linhas_invalidas(self):
        texto = csv_texto([(10.0, True)] * 5)
        cortado = texto.rstrip("\n")
        cortado = cortado[: cortado.rfind(",") - 3]
        r = csv_pm.ler_texto(cortado, termina_em_linha=False)
        self.assertTrue(r.truncado)
        self.assertEqual(len(r.principal().quadros), 4)
        com_na = csv_texto([(10.0, True)] * 3).replace(",10.0,10.0\n", ",NA,NA\n", 1)
        r = csv_pm.ler_texto(com_na)
        self.assertEqual(r.linhas_invalidas, 1)
        self.assertEqual(len(r.principal().quadros), 2)

    def test_arquivo_vazio_e_so_cabecalho(self):
        p = os.path.join(contexto.pasta_dados(), "vazio.csv")
        open(p, "w").close()
        with self.assertRaises(ValueError):
            csv_pm.ler(p)
        with open(p, "w") as f:
            f.write(CAB + "\n")
        self.assertEqual(csv_pm.ler(p).total_quadros, 0)


# ======================================================================= jogos.db
def sha(caminho):
    with open(caminho, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class TestJogosDB(TesteBase):
    simular = False

    def setUp(self):
        super().setUp()
        RJ._FALHA_TESTE = None

    def tearDown(self):
        RJ._FALHA_TESTE = None
        super().tearDown()

    def novo(self):
        db = RJ.JogosDB()
        db.abrir()
        return db

    def cap(self, t, **k):
        return {"t": t, "jogo": "jogo.exe", "executavel": r"C:\Jogos\jogo.exe", "situacao": "completa",
                "resultado": {"fps_medio": 100.0}, **k}

    def test_cria_salva_le_e_marca_preservada(self):
        db = self.novo()
        self.assertEqual(db.status["modo"], "ok")
        i = db.salvar_captura(self.cap(1.0, avisos=["x"]))
        c = db.captura(i)
        self.assertEqual(c["resultado"], {"fps_medio": 100.0})
        self.assertEqual(c["avisos"], ["x"])
        self.assertFalse(c["preservada"])
        self.assertTrue(db.marcar_preservada(i))
        self.assertTrue(db.captura(i)["preservada"])
        self.assertEqual(len(db.capturas("C:\\JOGOS\\JOGO.EXE")), 1)
        with self.assertRaises(ValueError):
            db.salvar_captura(self.cap(2.0, situacao="talvez"))
        db.definir_ajuste(RJ.AJUSTE_LIMITE_MB, 200)
        self.assertEqual(RJ.limite_brutos_mb(db), 200.0)
        self.assertTrue(db.integro(db.caminho))

    def test_falha_ao_salvar_nao_deixa_meia_linha(self):
        db = self.novo()
        RJ._FALHA_TESTE = "salvar"
        with self.assertRaises(Exception):
            db.salvar_captura(self.cap(1.0))
        RJ._FALHA_TESTE = None
        self.assertEqual(db.capturas(), [])

    def test_versao_mais_nova_nao_e_alterada(self):
        db = self.novo()
        db.fechar()
        c = sqlite3.connect(db.caminho)
        c.execute("PRAGMA user_version = 99")
        c.commit()
        c.close()
        antes = sha(db.caminho)
        db2 = RJ.JogosDB()
        st = db2.abrir()
        self.assertEqual(st["modo"], "indisponivel")
        self.assertIn("mais nova", " ".join(st["avisos"]))
        self.assertEqual(sha(db.caminho), antes)

    def test_falha_na_migracao_desfaz_tudo(self):
        RJ._FALHA_TESTE = "migracao_1"
        db = RJ.JogosDB()
        self.assertEqual(db.abrir()["modo"], "indisponivel")
        c = sqlite3.connect(db.caminho)
        self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='capturas'").fetchone())
        c.close()

    def test_recuperacao_conservadora_preserva_e_soma(self):
        db = self.novo()
        i1 = db.salvar_captura(self.cap(1.0))
        db.fechar()
        db = self.novo()                                    # 2ª abertura: faz a cópia de rotina (com i1)
        db.marcar_preservada(i1)                            # depois da cópia: a marca só está no arquivo
        db.salvar_captura(self.cap(2.0))
        db.fechar()
        # danifica o fim do arquivo (o cabeçalho continua legível → parte das linhas pode ser lida)
        with open(db.caminho, "r+b") as f:
            f.seek(0, 2)
            tam = f.tell()
            f.seek(tam - 600)
            f.write(b"\xff" * 600)
        sha_dan = sha(db.caminho)
        if RJ.JogosDB().integro(db.caminho):
            self.skipTest("o dano não atingiu uma página verificada pelo quick_check")
        db2 = RJ.JogosDB()
        st = db2.abrir()
        self.assertEqual(st["modo"], "ok")
        self.assertIn("recuperado", " ".join(st["avisos"]))
        rel = db2.recuperacao
        self.assertEqual(sha(rel["arquivo_preservado"]), sha_dan)
        self.assertTrue(rel["copia_usada"])
        self.assertTrue(os.path.exists(os.path.join(contexto.pasta_dados(), db2.ARQ_RELATORIO)))
        ts = {c["t"]: c for c in db2.capturas()}
        self.assertIn(1.0, ts)                              # veio da cópia de rotina

    def test_arquivo_ilegivel_volta_da_copia(self):
        db = self.novo()
        db.salvar_captura(self.cap(1.0))
        db.fechar()
        self.novo().fechar()                                # cópia de rotina
        with open(db.caminho, "wb") as f:
            f.write(b"isto nao e sqlite" * 300)
        db2 = RJ.JogosDB()
        self.assertEqual(db2.abrir()["modo"], "ok")
        self.assertEqual([c["t"] for c in db2.capturas()], [1.0])
        self.assertTrue(db2.recuperacao["possiveis_perdas"])

    def test_preservada_nunca_se_perde_na_recuperacao(self):
        db = RJ.JogosDB()
        c = sqlite3.connect(":memory:")
        db._migrar(c, existente=False)
        c.execute("INSERT INTO capturas (t, situacao, preservada) VALUES (1.0, 'completa', 0)")
        n = db._somar(c, "capturas", [{"t": 1.0, "situacao": "completa", "preservada": 1},
                                      {"t": 2.0, "situacao": "parcial", "preservada": 0}])
        self.assertEqual(n, 1)
        self.assertEqual(c.execute("SELECT preservada FROM capturas WHERE t = 1.0").fetchone()[0], 1)
        c.close()

    def test_simulacao_fica_em_memoria(self):
        contexto.definir_simulacao(True)
        db = RJ.JogosDB()
        self.assertEqual(db.abrir()["modo"], "memoria")
        db.salvar_captura(self.cap(1.0))
        self.assertFalse(os.path.exists(os.path.join(contexto.pasta_dados(), RJ.ARQ)))


# ======================================================================= retenção
class TestRetencao(TesteBase):
    simular = False

    def criar(self, n, tam=1000):
        pasta = RJ.pasta_brutos()
        caminhos = []
        for i in range(n):
            p = os.path.join(pasta, f"cap_{i:02d}.csv")
            with open(p, "wb") as f:
                f.write(b"x" * tam)
            os.utime(p, (1_000_000 + i, 1_000_000 + i))       # i maior = mais novo
            caminhos.append(p)
        return caminhos

    def test_limite_de_20_e_preservadas_intactas(self):
        cs = self.criar(25)
        db = RJ.JogosDB()
        db.abrir()
        for i in (0, 1):                                       # as duas MAIS ANTIGAS estão preservadas
            db.salvar_captura({"t": float(i + 1), "situacao": "completa", "arquivo_bruto": cs[i],
                               "preservada": True})
        db.salvar_captura({"t": 10.0, "situacao": "completa", "arquivo_bruto": cs[2]})
        rel = RJ.aplicar_retencao(db, limite_mb=500)
        restantes = sorted(os.path.basename(p) for p in glob.glob(os.path.join(RJ.pasta_brutos(), "*.csv")))
        self.assertIn("cap_00.csv", restantes)
        self.assertIn("cap_01.csv", restantes)
        self.assertEqual(rel["mantidos"], 20)
        self.assertEqual(len(rel["apagados"]), 3)                # 23 não preservadas → ficam 20
        self.assertEqual(len(restantes), 22)
        self.assertIsNone(db.capturas()[2]["arquivo_bruto"])    # a linha fica, sem o arquivo
        self.assertEqual(rel["bytes_preservados"], 2000)
        self.assertEqual(rel["bytes"], 22000)

    def test_limite_de_espaco(self):
        self.criar(10, tam=300 * 1024)
        db = RJ.JogosDB()
        db.abrir()
        rel = RJ.aplicar_retencao(db, limite_mb=1)                 # 1 MB cabe 3 arquivos de 300 KB
        self.assertEqual(rel["mantidos"], 3)
        restantes = sorted(os.path.basename(p) for p in glob.glob(os.path.join(RJ.pasta_brutos(), "*.csv")))
        self.assertEqual(restantes, ["cap_07.csv", "cap_08.csv", "cap_09.csv"])

    def test_mais_recente_fica_mesmo_acima_do_limite(self):
        self.criar(2, tam=2 * 1024 * 1024)
        db = RJ.JogosDB()
        db.abrir()
        rel = RJ.aplicar_retencao(db, limite_mb=1)
        self.assertEqual(rel["mantidos"], 1)
        self.assertTrue(os.path.exists(os.path.join(RJ.pasta_brutos(), "cap_01.csv")))

    def test_banco_indisponivel_nao_apaga_nada(self):
        self.criar(25)
        rel = RJ.aplicar_retencao(None)
        self.assertEqual(rel["apagados"], [])
        self.assertIn("indisponível", rel["motivo"])
        self.assertEqual(len(glob.glob(os.path.join(RJ.pasta_brutos(), "*.csv"))), 25)


# ======================================================================= PresentMon (download etc.)
class _Servidor:
    """Servidor HTTP local (127.0.0.1) que serve bytes definidos pelo teste."""

    def __init__(self):
        self.rotas = {}            # caminho -> dict(corpo, declarado, atraso_por_bloco)
        dono = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                r = dono.rotas.get(self.path)
                if r is None:
                    self.send_error(404)
                    return
                corpo = r["corpo"]
                self.send_response(200)
                self.send_header("Content-Length", str(r.get("declarado", len(corpo))))
                self.end_headers()
                try:
                    for i in range(0, len(corpo), 64 * 1024):
                        if r.get("atraso"):
                            time.sleep(r["atraso"])
                        self.wfile.write(corpo[i:i + 64 * 1024])
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        self.srv = S(("127.0.0.1", 0), H)
        self.porta = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, caminho):
        return f"http://127.0.0.1:{self.porta}{caminho}"

    def fechar(self):
        self.srv.shutdown()
        self.srv.server_close()


def assinatura_ok(_caminho):
    return PM.avaliar_assinatura("Valid", "CN=Intel Corporation, O=Intel Corporation, S=California, C=US")


def assinatura_outro(_caminho):
    return PM.avaliar_assinatura("Valid", "CN=Outra Empresa, O=Outra Empresa")


def assinatura_nenhuma(_caminho):
    return PM.avaliar_assinatura("NotSigned", "")


class TestPresentMon(TesteBase):
    simular = False
    CONTEUDO = b"MZ" + bytes(range(256)) * 900          # ~230 KB "executável" de teste

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.srv = _Servidor()

    @classmethod
    def tearDownClass(cls):
        cls.srv.fechar()

    def setUp(self):
        super().setUp()
        PM._PERMITIR_HTTP_LOCAL = True
        self.sha = hashlib.sha256(self.CONTEUDO).hexdigest()
        self.srv.rotas = {"/pm.exe": {"corpo": self.CONTEUDO}, "/LICENSE.txt": {"corpo": b"MIT License\nIntel"}}
        self.versao = PM.VersaoValidada("9.9.9", self.srv.url("/pm.exe"), "PresentMon-9.9.9-x64.exe",
                                        len(self.CONTEUDO), self.sha, self.srv.url("/LICENSE.txt"))
        self._p = mock.patch.dict(PM.VERSOES_VALIDADAS, {"9.9.9": self.versao})
        self._p.start()

    def tearDown(self):
        self._p.stop()
        PM._PERMITIR_HTTP_LOCAL = False
        super().tearDown()

    def instalar(self, verificar=assinatura_ok, **k):
        return PM.instalar(True, "9.9.9", verificar=verificar, **k)

    def arquivos_pasta(self):
        return sorted(os.listdir(PM.pasta())) if os.path.isdir(PM.pasta()) else []

    def test_sem_presentmon(self):
        e = PM.localizar()
        self.assertFalse(e.disponivel)
        self.assertIn("captura de FPS", e.depende)
        with self.assertRaises(PM.PresentMonIndisponivel):
            PM.preparar_para_captura()

    def test_instalar_exige_confirmacao(self):
        with self.assertRaises(ValueError):
            PM.instalar(False, "9.9.9", verificar=assinatura_ok)
        self.assertEqual(self.arquivos_pasta(), [])

    def test_info_antes_de_instalar(self):
        i = PM.info_instalacao()
        self.assertEqual(i["tamanho_bytes"], 980_320)
        self.assertTrue(i["origem"].startswith("https://github.com/GameTechDev/PresentMon/"))
        self.assertTrue(i["finalidade"])

    def test_instalacao_correta(self):
        r = self.instalar()
        self.assertTrue(r.ok, r.motivo)
        self.assertTrue(r.estado.disponivel)
        self.assertTrue(r.estado.validado)
        self.assertEqual(self.arquivos_pasta(), sorted([PM.ARQ_LICENCA, PM.MANIFESTO, "PresentMon-9.9.9-x64.exe"]))
        m = PM.ler_manifesto()
        self.assertTrue(m["gerenciado_pelo_otimizador"])
        self.assertEqual(m["sha256"], self.sha)
        self.assertEqual(m["url"], self.versao.url)
        self.assertEqual(PM.preparar_para_captura().sha256, self.sha)
        self.assertTrue(self.instalar().ok)                       # de novo: "já instalado", sem baixar

    def test_truncado_maior_sha_errado_e_assinatura_recusados(self):
        casos = {
            "truncado": {"corpo": self.CONTEUDO[:1000], "declarado": len(self.CONTEUDO)},
            "maior": {"corpo": self.CONTEUDO + b"x" * 70000},
            "sha": {"corpo": self.CONTEUDO[:-1] + b"Z"},
        }
        for nome, rota in casos.items():
            with self.subTest(nome):
                self.srv.rotas["/pm.exe"] = rota
                r = self.instalar()
                self.assertFalse(r.ok)
                self.assertFalse(r.estado.disponivel)
                self.assertEqual(self.arquivos_pasta(), [], f"{nome}: ficou arquivo para trás")
        self.srv.rotas["/pm.exe"] = {"corpo": self.CONTEUDO}
        for verif, trecho in ((assinatura_outro, "outro emissor"), (assinatura_nenhuma, "não tem assinatura")):
            r = self.instalar(verificar=verif)
            self.assertFalse(r.ok)
            self.assertIn(trecho, r.motivo)
            self.assertIn("nada foi executado", r.motivo)
            self.assertEqual(self.arquivos_pasta(), [])

    def test_lento_tempo_esgotado(self):
        self.srv.rotas["/pm.exe"] = {"corpo": self.CONTEUDO, "atraso": 0.4}
        r = self.instalar(tempo_total=0.5)
        self.assertFalse(r.ok)
        self.assertIn("tempo esgotado", r.motivo)
        self.assertEqual(self.arquivos_pasta(), [])

    def test_servidor_fora_do_ar(self):
        self.srv.rotas.pop("/pm.exe")
        r = self.instalar()
        self.assertFalse(r.ok)
        self.assertIn("selecione o arquivo manualmente", r.motivo)

    def test_so_https(self):
        PM._PERMITIR_HTTP_LOCAL = False
        r = self.instalar()
        self.assertFalse(r.ok)
        self.assertIn("só HTTPS", r.motivo)
        PM._PERMITIR_HTTP_LOCAL = True
        with self.assertRaises(PM._ErroDownload):
            PM._conferir_url("http://exemplo.invalid/pm.exe")       # http só para 127.0.0.1

    def test_licenca_indisponivel_nao_impede(self):
        self.srv.rotas.pop("/LICENSE.txt")
        r = self.instalar()
        self.assertTrue(r.ok)
        with open(os.path.join(PM.pasta(), PM.ARQ_LICENCA), encoding="utf-8") as f:
            self.assertIn("MIT", f.read())

    def test_arquivo_trocado_ou_removido_depois_nao_roda(self):
        self.assertTrue(self.instalar().ok)
        exe = PM.ler_manifesto()["executavel"]
        with open(exe, "ab") as f:
            f.write(b"!")
        with self.assertRaises(PM.PresentMonIndisponivel) as cm:
            PM.preparar_para_captura()
        self.assertIn("SHA-256 diferente", str(cm.exception))
        os.remove(exe)
        with self.assertRaises(PM.PresentMonIndisponivel) as cm:
            PM.preparar_para_captura()
        self.assertIn("antivírus", str(cm.exception))

    def test_remover_so_o_que_o_manifesto_lista(self):
        self.assertTrue(self.instalar().ok)
        alheio = os.path.join(PM.pasta(), "meu_arquivo.txt")
        with open(alheio, "w") as f:
            f.write("não é do app")
        r = PM.remover()
        self.assertTrue(r.ok)
        self.assertEqual(self.arquivos_pasta(), ["meu_arquivo.txt"])
        self.assertFalse(PM.localizar().disponivel)

    def test_selecao_manual(self):
        pasta = os.path.join(contexto.pasta_dados(), "meus_programas")
        os.makedirs(pasta)
        listado = os.path.join(pasta, "pm.exe")
        with open(listado, "wb") as f:
            f.write(self.CONTEUDO)
        r = PM.selecionar_manual(listado, verificar=assinatura_nenhuma)    # SHA da lista basta
        self.assertTrue(r.ok, r.motivo)
        self.assertTrue(r.estado.validado)
        self.assertEqual(r.estado.versao, "9.9.9")
        # fora da lista: só com assinatura da Intel, e com aviso
        outro = os.path.join(pasta, "pm_outro.exe")
        with open(outro, "wb") as f:
            f.write(b"MZ outro")
        self.assertFalse(PM.selecionar_manual(outro, verificar=assinatura_nenhuma).ok)
        self.assertFalse(PM.selecionar_manual(outro, verificar=assinatura_outro).ok)
        r = PM.selecionar_manual(outro, verificar=assinatura_ok)
        self.assertTrue(r.ok)
        self.assertFalse(r.estado.validado)
        self.assertIsNone(r.estado.versao)
        self.assertTrue(any("não validada" in a for a in r.estado.avisos))
        self.assertTrue(PM.preparar_para_captura().avisos)
        # remover NUNCA apaga o arquivo escolhido manualmente
        self.assertTrue(PM.remover().ok)
        self.assertTrue(os.path.exists(outro))
        self.assertFalse(PM.selecionar_manual(os.path.join(pasta, "nao_existe.exe")).ok)

    def test_avaliar_assinatura(self):
        self.assertTrue(assinatura_ok("").valida_intel)
        self.assertFalse(assinatura_outro("").valida_intel)
        self.assertIn("não tem assinatura", assinatura_nenhuma("").motivo)
        self.assertFalse(PM.avaliar_assinatura("HashMismatch", "CN=Intel Corporation, O=Intel Corporation").valida_intel)
        # "Intel Corporation" no CN mas outra organização → recusa
        self.assertFalse(PM.avaliar_assinatura("Valid", "CN=Intel Corporation, O=Outra").valida_intel)
        self.assertTrue(PM.avaliar_assinatura("Valid", 'CN="Intel Corporation", O="Intel Corporation"').valida_intel)

    def test_simulacao_nao_baixa(self):
        contexto.definir_simulacao(True)
        r = self.instalar()
        self.assertFalse(r.ok)
        self.assertIn("simulação", r.motivo)
        self.assertEqual(self.arquivos_pasta(), [])


# ======================================================================= captura (PresentMon falso)
class MonitorFalso:
    """Imita o necessário do Monitor: assinar/cancelar, definições e séries (relógio monotônico)."""

    def __init__(self):
        self.assinantes, self.historico = set(), []
        self.defs = [SimpleNamespace(id=i) for i in ("cpu.uso", "ram.uso", "gpu.0.uso", "disco.0.ativo", "rede.0.up")]
        self.t0 = None

    def assinar(self, quem):
        self.assinantes.add(quem)
        self.historico.append(("assinar", quem))
        self.t0 = time.monotonic()

    def cancelar(self, quem):
        self.assinantes.discard(quem)
        self.historico.append(("cancelar", quem))

    def definicoes(self):
        return self.defs

    def serie(self, i):
        if self.t0 is None:
            return []
        return [(self.t0 + s / 10, 50.0) for s in range(-10, 50)]      # um ponto a cada 0,1 s


class TestCaptura(TesteBase):
    simular = False

    def setUp(self):
        super().setUp()
        self._p = mock.patch.object(C, "_driver_gpu", return_value="31.0.15.0000")
        self._p.start()
        self.alvo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                     creationflags=C.CREATE_NO_WINDOW)

    def tearDown(self):
        self._p.stop()
        if self.alvo.poll() is None:
            self.alvo.kill()
        self.alvo.wait()
        super().tearDown()

    def pronto(self, modo, *extra, validado=True):
        return PM.Pronto([sys.executable, FALSO, "--modo", modo, *extra], "9.9.9", "abc", validado)

    def cap(self, modo, *extra, duracao=2, **k):
        k.setdefault("admin", True)
        return C.capturar(self.alvo.pid, duracao, pronto=self.pronto(modo, *extra), **k)

    def test_completa_com_numeros_custo_e_monitor(self):
        mon = MonitorFalso()
        r = self.cap("travadas", "--fps", "1000", "--travadas", "2", monitor=mon)
        self.assertEqual(r["situacao"], "completa", r["motivo"])
        num = r["resultado"]
        self.assertEqual(num["quadros_apresentados"], 2000)
        self.assertEqual(num["travadas"]["quantidade"], 2)               # quadros 500 e 1000
        self.assertEqual([t["indice"] for t in num["travadas"]["lista"]], [500, 1000])
        self.assertEqual(len(num["travadas"]["observacoes"]), 2)
        self.assertEqual(num["travadas"]["observacoes"][0]["nivel"], "observação")
        self.assertIn("cpu.uso", num["travadas"]["observacoes"][0]["monitor"])
        self.assertNotIn("rede.0.up", r["monitor"]["series"])
        self.assertEqual(num["limitante"]["hipotese"], "gpu")
        self.assertEqual(mon.historico, [("assinar", C.CHAVE_MONITOR), ("cancelar", C.CHAVE_MONITOR)])
        self.assertIn("presentmon", r["custo"])
        self.assertIn("otimizador", r["custo"])
        self.assertTrue(r["guardada"])
        self.assertEqual(r["driver_gpu"], "31.0.15.0000")
        self.assertTrue(os.path.isfile(r["arquivo_bruto"]))
        self.assertTrue(os.path.normcase(r["arquivo_bruto"]).startswith(os.path.normcase(RJ.pasta_brutos())))
        db = RJ.JogosDB()
        db.abrir()
        salvo = db.captura(r["id"])
        self.assertEqual(salvo["situacao"], "completa")
        self.assertEqual(salvo["pm_versao"], "9.9.9")
        self.assertEqual(salvo["resultado"]["quadros_apresentados"], 2000)
        # nada sobrou da execução (saídas do console)
        self.assertEqual(os.listdir(os.path.join(contexto.pasta_dados(), C.PASTA_EXECUCAO)), [])

    def test_argumentos_do_presentmon(self):
        capturado = {}
        orig = C.subprocess.Popen

        def espiao(cmd, *a, **k):
            capturado["cmd"] = cmd
            return orig(cmd, *a, **k)
        with mock.patch.object(C.subprocess, "Popen", side_effect=espiao):
            self.cap("normal")
        cmd = capturado["cmd"]
        for esperado in ("--process_id", str(self.alvo.pid), "--timed", "2", "--terminate_after_timed",
                         "--terminate_on_proc_exit", "--session_name", C.SESSAO, "--stop_existing_session",
                         "--no_console_stats"):
            self.assertIn(esperado, cmd)
        self.assertNotIn("--restart_as_admin", cmd)
        self.assertNotIn("--terminate_existing_session", cmd)

    def test_falhas_sem_numeros_inventados(self):
        casos = {"erro": ("falhou", "código 3"), "sem_csv": ("falhou", "sem gravar o CSV"),
                 "colunas": ("falhou", "versão incompatível"), "vazio": ("inconclusiva", "nenhum quadro")}
        for modo, (sit, trecho) in casos.items():
            with self.subTest(modo):
                r = self.cap(modo)
                self.assertEqual(r["situacao"], sit)
                self.assertIn(trecho, r["motivo"])
                self.assertIsNone(r["resultado"])

    def test_parciais(self):
        r = self.cap("truncado")
        self.assertEqual(r["situacao"], "parcial")
        self.assertIn("truncado", r["motivo"])
        r = self.cap("perdidos")
        self.assertEqual(r["situacao"], "parcial")
        self.assertTrue(r["resultado"]["dados_incompletos"])
        r = self.cap("metade", duracao=4)
        self.assertEqual(r["situacao"], "parcial")
        self.assertIn("durou 2 s de 4 s", r["motivo"])

    def test_swapchains_e_nao_exibidos(self):
        r = self.cap("swapchains")
        self.assertEqual(r["resultado"]["swapchain"]["endereco"], "0x1")
        self.assertEqual(len(r["resultado"]["outras_swapchains"]), 1)
        self.assertTrue(any("swapchains" in a for a in r["avisos"]))
        r = self.cap("nao_exibidos")
        self.assertEqual(r["resultado"]["quadros_descartados"], 20)        # 1 em 10 de 200

    def test_formato_antigo_funciona(self):
        r = self.cap("v23")
        self.assertEqual(r["situacao"], "completa", r["motivo"])
        self.assertEqual(r["resultado"]["quadros_apresentados"], 200)

    def test_vigia_encerra_presentmon_travado(self):
        t = time.monotonic()
        r = self.cap("trava", duracao=1, tolerancia_vigia=1)
        self.assertLess(time.monotonic() - t, 10)
        self.assertEqual(r["situacao"], "falhou")
        self.assertIn("vigia", r["motivo"])

    def test_jogo_fecha_durante_a_captura(self):
        self.alvo.kill()                     # o "jogo" some; o PresentMon falso ainda escreve e sai
        self.alvo.wait()
        curto = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"],
                                 creationflags=C.CREATE_NO_WINDOW)
        r = C.capturar(curto.pid, 2, pronto=self.pronto("lento", "--demora", "2"), admin=True)
        curto.wait()
        self.assertEqual(r["situacao"], "parcial")
        self.assertIn("o jogo fechou", r["motivo"])

    def test_sem_admin_nada_roda(self):
        with mock.patch.object(C.subprocess, "Popen") as popen:
            r = self.cap("normal", admin=False)
        popen.assert_not_called()
        self.assertEqual(r["situacao"], "falhou")
        self.assertIn("administrador", r["motivo"])

    def test_sem_presentmon(self):
        r = C.capturar(self.alvo.pid, 2, admin=True)
        self.assertEqual(r["situacao"], "falhou")
        self.assertIn("PresentMon indisponível", r["motivo"])

    def test_processo_inexistente(self):
        r = C.capturar(999_999_999, 2, pronto=self.pronto("normal"), admin=True)
        self.assertEqual(r["situacao"], "falhou")
        self.assertIn("não está mais rodando", r["motivo"])

    def test_uma_captura_por_vez(self):
        self.assertTrue(C._lock_captura.acquire(blocking=False))
        try:
            with self.assertRaises(C.CapturaEmAndamento):
                self.cap("normal")
        finally:
            C._lock_captura.release()

    def test_cancelar(self):
        ev = threading.Event()
        threading.Timer(0.5, ev.set).start()
        r = self.cap("trava", duracao=30, cancelar=ev)
        self.assertEqual(r["situacao"], "falhou")
        self.assertIn("cancelada", r["motivo"])

    def test_banco_com_problema_resultado_aparece(self):
        with mock.patch.object(RJ.JogosDB, "salvar_captura", side_effect=sqlite3.OperationalError("disco cheio")):
            r = self.cap("normal")
        self.assertEqual(r["situacao"], "completa")
        self.assertFalse(r["guardada"])
        self.assertTrue(any("não foi guardado" in a for a in r["avisos"]))
        self.assertIsNotNone(r["resultado"])
        self.assertTrue(os.path.exists(r["arquivo_bruto"]))          # sem banco: a retenção não apaga nada

    def test_simulacao_nao_deixa_arquivos(self):
        contexto.definir_simulacao(True)
        r = self.cap("normal")
        self.assertEqual(r["situacao"], "completa")
        self.assertIsNone(r["arquivo_bruto"])
        self.assertFalse(os.path.exists(os.path.join(contexto.pasta_dados(), RJ.ARQ)))
        self.assertEqual(glob.glob(os.path.join(contexto.pasta_dados(), "jogos", "**", "*.csv"), recursive=True), [])

    def test_correlacionar_e_observacao(self):
        obs = C.correlacionar([{"t_s": 2.0, "ms": 50.0}, {"t_s": 9.0, "ms": 40.0}],
                              {"cpu.uso": [(1.0, 10.0), (2.2, 90.0), (5.0, 20.0)]})
        self.assertEqual(obs[0]["monitor"], {"cpu.uso": 90.0})
        self.assertEqual(obs[1]["monitor"], {})                     # nada perto: não inventa
        self.assertTrue(all(o["nivel"] == "observação" for o in obs))


class TestJobObject(TesteBase):
    def test_fechar_o_job_mata_o_processo(self):
        p = subprocess.Popen([sys.executable, FALSO, "--modo", "trava"], creationflags=C.CREATE_NO_WINDOW)
        try:
            job = C.Job()
            job.incluir(p)
            self.assertIsNone(p.poll())
            job.fechar()
            p.wait(timeout=5)
            self.assertIsNotNone(p.returncode)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
