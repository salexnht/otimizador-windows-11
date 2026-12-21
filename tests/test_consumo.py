"""CONSUMO — mede quanto o PRÓPRIO otimizador usa de CPU, RAM e disco, em 4 situações:

  A) monitor aberto (Hardware > Visão geral; até 14/12/2026 ficava no Dashboard) — pior caso
  B) janela MINIMIZADA depois do Dashboard                    — o monitor deve parar
  C) aberto DIRETO em outra aba (monitor nunca carregado)     — o app "sem monitor"
  D) Dashboard aberto e DEPOIS outra aba (monitor pausado)    — o caso realista de "outra aba"

Por que C e D são diferentes (medido): abrir o Dashboard carrega as fontes do monitor (GPU: NVML e
contadores/D3DKMT ~28 MB; demais ~5 MB) e, COMO ADMINISTRADOR, o .NET da temperatura (~33 MB).
Pausar o monitor zera a CPU, mas não descarrega essas bibliotecas (o .NET nem pode ser descarregado
de um processo). Por isso C tem ~60 MB a menos que A/B/D. Este teste roda SEM administrador
(--sem-elevar): no uso real (exe como administrador) some ~33 MB do .NET a A, B e D.

O app roda de verdade, em modo simulação, com dados isolados. Antes de medir, espera a 1ª
verificação do diagnóstico terminar (condição comparável entre execuções).

RELATÓRIO (nada escondido): média, mediana, percentil 95 e pico de CPU (% de 1 núcleo), RAM e
disco, e a CPU do PC inteiro durante a medição (para saber se as condições eram comparáveis).

CRITÉRIOS — definidos ANTES da execução (constantes abaixo), nunca ajustados ao resultado:
  0. Condições comparáveis: se o PC inteiro estiver ocupado (> 25% de CPU em média em qualquer
     situação, ex.: outro programa pesado aberto), a execução é INCONCLUSIVA — o teste é pulado (não
     aprova nem reprova), o relatório é salvo e a referência não é criada.
  1. Absolutos: A) média < 3% de 1 núcleo e RAM < 2× a meta de 150 MB.
  2. Minimizar/ocultar reduz o consumo: mediana (em janelas de 5 s) de B, C e D ≤ a de A (a mediana não deixa um
     pico isolado do Windows inverter o resultado; média, p95 e pico continuam no relatório).
  3. REGRESSÃO contra uma referência fixa (tests/consumo_referencia.json): para A, B, C e D,
     média ≤ ref × 1,5 + 0,5 ponto; p95 ≤ ref × 1,5 + 2 pontos; RAM ≤ ref + 20 MB.
  A referência só muda de propósito: apague o arquivo e rode de novo (ela é recriada e avisada).
Resultado em tests/ultimo_consumo.json.
"""

import ctypes
import json
import os
import subprocess
import sys
import time
import unittest
from ctypes import wintypes

import psutil

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META_RAM_MB = 150
LIMITE_CPU_MEDIA_NUCLEO = 3.0
REGRESSAO_FATOR, REGRESSAO_MEDIA_PTS, REGRESSAO_P95_PTS, REGRESSAO_RAM_MB = 1.5, 0.5, 2.0, 20.0
SISTEMA_OCUPADO_PCT = 25.0
JANELA_MEDIANA_S = 5
ARQ_REFERENCIA = os.path.join(RAIZ, "tests", "consumo_referencia.json")
AQUECIMENTO_S = 20
OBSERVACAO_S = 45


def _arvore(pid):
    try:
        p = psutil.Process(pid)
        return [p] + p.children(recursive=True)
    except psutil.NoSuchProcess:
        return []


def _janelas_do_processo(pids):
    achadas = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _l):
        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and ctypes.windll.user32.IsWindowVisible(hwnd):
            achadas.append(hwnd)
        return True
    ctypes.windll.user32.EnumWindows(EnumWindowsProc(cb), 0)
    return achadas


def _p95(v):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]


def _observar(app, segundos):
    app.cpu_percent(None)
    psutil.cpu_percent(None)
    io0 = app.io_counters()
    cpu, ram, sistema = [], [], []
    for _ in range(segundos):
        time.sleep(1)
        cpu.append(app.cpu_percent(None))          # % de 1 núcleo
        ram.append(app.memory_info().rss / 2**20)
        sistema.append(psutil.cpu_percent(None))   # PC inteiro (condições da medição)
    io1 = app.io_counters()
    import statistics
    # O Windows contabiliza a CPU de um processo em passos de ~15,6 ms: uma amostra de 1 s só pode valer
    # 0%, 1,6%, 3,1%... e num app leve a MEDIANA de amostras de 1 s tende a 0 (não detectaria regressão).
    # A mediana usa janelas de 5 s (resolução ~0,3%); média, p95 e pico continuam por segundo.
    janelas = [sum(cpu[i:i + JANELA_MEDIANA_S]) / JANELA_MEDIANA_S
               for i in range(0, len(cpu) - JANELA_MEDIANA_S + 1, JANELA_MEDIANA_S)]
    return {"cpu_nucleo_media_pct": round(sum(cpu) / len(cpu), 3), "cpu_nucleo_pico_pct": round(max(cpu), 2),
            "cpu_nucleo_mediana_pct": round(statistics.median(janelas), 3), "cpu_nucleo_p95_pct": round(_p95(cpu), 2),
            "cpu_sistema_media_pct": round(sum(sistema) / len(sistema), 1),
            "ram_media_mb": round(sum(ram) / len(ram), 1), "ram_pico_mb": round(max(ram), 1),
            "disco_lido_kb": round((io1.read_bytes - io0.read_bytes) / 1024, 1),
            "disco_gravado_kb": round((io1.write_bytes - io0.write_bytes) / 1024, 1),
            "threads": app.num_threads()}


class TestConsumo(unittest.TestCase):
    def _abrir(self, *extra):
        from tests.base import garantir_trava
        garantir_trava()   # define a variável de ambiente de isolamento antes de abrir o app
        proc = subprocess.Popen([sys.executable, os.path.join(RAIZ, "main.py"), "--simular", "--sem-elevar", "--classico", *extra],
                                cwd=RAIZ, creationflags=0x08000000)
        time.sleep(AQUECIMENTO_S)
        # A 1ª verificação do diagnóstico (Etapa 4b) roda ~8 s após abrir e usa PowerShell: espera ela
        # acabar (até 30 s) para medir o app em regime, e nunca confundir o PowerShell com o app.
        fim = time.time() + 30
        while time.time() < fim and any(p.name().lower() == "powershell.exe" for p in _arvore(proc.pid)):
            time.sleep(1)
        arvore = [p for p in _arvore(proc.pid) if p.name().lower().startswith("python")]
        self.assertTrue(arvore, "o app não abriu")
        return proc, max(arvore, key=lambda x: x.memory_info().rss)   # o Python real (o da .venv é um lançador)

    def _fechar(self, proc):
        for p in _arvore(proc.pid)[::-1]:
            try:
                p.terminate()
            except psutil.NoSuchProcess:
                pass
        proc.wait(timeout=10)

    def test_consumo_nas_tres_situacoes(self):
        ncpu = psutil.cpu_count() or 1
        r = {"data": time.strftime("%Y-%m-%d %H:%M:%S"), "observacao_s": OBSERVACAO_S,
             "aquecimento_s": AQUECIMENTO_S, "meta_ram_mb": META_RAM_MB, "nucleos_logicos": ncpu}

        # O monitor ao vivo saiu do Painel (14/12/2026) e foi para Hardware > Visão geral: A, B e D medem
        # o MESMO cenário de antes (monitor aberto) abrindo nessa aba. Nomes e limites não mudaram.
        proc, app = self._abrir("--aba-inicial", "visao")
        try:
            r["A_dashboard_aberto"] = _observar(app, OBSERVACAO_S)
            janelas = _janelas_do_processo({p.pid for p in _arvore(proc.pid)})
            self.assertTrue(janelas, "janela do app não encontrada")
            for h in janelas:
                ctypes.windll.user32.ShowWindow(h, 6)      # SW_MINIMIZE (igual ao botão de minimizar)
            time.sleep(3)
            r["B_minimizado"] = _observar(app, OBSERVACAO_S)
        finally:
            self._fechar(proc)

        proc, app = self._abrir("--aba-inicial", "segura")
        try:
            r["C_direto_outra_aba"] = _observar(app, OBSERVACAO_S)
        finally:
            self._fechar(proc)

        proc, app = self._abrir("--aba-inicial", "visao", "--trocar-aba", f"segura@{AQUECIMENTO_S - 8}")  # monitor ~12 s, depois Segura
        try:
            r["D_dashboard_depois_outra_aba"] = _observar(app, OBSERVACAO_S)
        finally:
            self._fechar(proc)
        r["admin"] = False

        from tests.base import garantir_trava
        self.assertTrue(os.path.exists(os.path.join(garantir_trava().pasta_temp, "data", "log.txt")),
                        "o app não usou a pasta isolada")
        for k in ("A_dashboard_aberto", "B_minimizado", "C_direto_outra_aba", "D_dashboard_depois_outra_aba"):
            r[k]["cpu_total_media_pct"] = round(r[k]["cpu_nucleo_media_pct"] / ncpu, 4)
        with open(os.path.join(RAIZ, "tests", "ultimo_consumo.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, ensure_ascii=False, indent=2)

        print("\n----- CONSUMO DO OTIMIZADOR -----")
        for k, nome in (("A_dashboard_aberto", "A) Dashboard aberto"), ("B_minimizado", "B) Minimizado"),
                        ("C_direto_outra_aba", "C) Direto em outra aba"),
                        ("D_dashboard_depois_outra_aba", "D) Dashboard → outra")):
            x = r[k]
            print(f"{nome:24} CPU média {x['cpu_nucleo_media_pct']:.2f}% · mediana {x['cpu_nucleo_mediana_pct']:.2f}% · "
                  f"p95 {x['cpu_nucleo_p95_pct']:.2f}% · pico {x['cpu_nucleo_pico_pct']}% (de 1 núcleo) · RAM média "
                  f"{x['ram_media_mb']} MB · disco {x['disco_lido_kb']}/{x['disco_gravado_kb']} KB · threads "
                  f"{x['threads']} · PC inteiro {x['cpu_sistema_media_pct']}%")
        a, b, c, d = (r["A_dashboard_aberto"], r["B_minimizado"], r["C_direto_outra_aba"],
                      r["D_dashboard_depois_outra_aba"])
        # 0. condições comparáveis? Com o PC inteiro ocupado (outros programas) a medição não vale para
        #    aprovar NEM reprovar: o teste é marcado como inconclusivo (pulado), o relatório fica salvo.
        ocupados = {k: x["cpu_sistema_media_pct"] for k, x in r.items()
                    if isinstance(x, dict) and x["cpu_sistema_media_pct"] > SISTEMA_OCUPADO_PCT}
        if ocupados:
            self.skipTest(f"INCONCLUSIVO — condições não comparáveis: PC inteiro acima de {SISTEMA_OCUPADO_PCT:.0f}% "
                          f"de CPU em {ocupados}. Rode de novo com o PC em repouso.")
        # 1. absolutos
        self.assertLess(a["cpu_nucleo_media_pct"], LIMITE_CPU_MEDIA_NUCLEO)
        self.assertLess(a["ram_media_mb"], META_RAM_MB * 2)
        # 2. minimizar / outra aba reduzem (mediana; ver docstring)
        self.assertLessEqual(b["cpu_nucleo_mediana_pct"], a["cpu_nucleo_mediana_pct"], "minimizar não reduziu a CPU")
        self.assertLessEqual(c["cpu_nucleo_mediana_pct"], a["cpu_nucleo_mediana_pct"], "outra aba não reduziu a CPU")
        self.assertLessEqual(d["cpu_nucleo_mediana_pct"], a["cpu_nucleo_mediana_pct"],
                             "sair do Dashboard não reduziu a CPU")
        # 3. regressão contra a referência fixa
        if not os.path.exists(ARQ_REFERENCIA):
            ocupados = [k for k in r if isinstance(r[k], dict) and r[k]["cpu_sistema_media_pct"] > SISTEMA_OCUPADO_PCT]
            if ocupados:            # referência criada com o PC ocupado seria uma régua errada
                print(f"REFERÊNCIA NÃO CRIADA: PC ocupado durante {ocupados} (> {SISTEMA_OCUPADO_PCT:.0f}%). Rode de novo.")
                return
            with open(ARQ_REFERENCIA, "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False, indent=2)
            print("REFERÊNCIA CRIADA nesta execução (não havia): as próximas serão comparadas com ela.")
            return
        with open(ARQ_REFERENCIA, encoding="utf-8") as f:
            ref = json.load(f)
        problemas, nao_comparaveis = [], []
        for k in ("A_dashboard_aberto", "B_minimizado", "C_direto_outra_aba", "D_dashboard_depois_outra_aba"):
            x, rf = r[k], ref.get(k) or {}
            if not rf:
                continue
            ocupado = x["cpu_sistema_media_pct"] > SISTEMA_OCUPADO_PCT
            for campo, folga in (("cpu_nucleo_media_pct", REGRESSAO_MEDIA_PTS), ("cpu_nucleo_p95_pct", REGRESSAO_P95_PTS)):
                if campo not in rf:
                    continue
                limite = rf[campo] * REGRESSAO_FATOR + folga
                print(f"   {k:20} {campo:22} {x[campo]:6.2f} (referência {rf[campo]:.2f}, limite {limite:.2f})")
                if x[campo] > limite:
                    (nao_comparaveis if ocupado else problemas).append(f"{k} {campo} {x[campo]} > {limite:.2f}")
            if x["ram_media_mb"] > rf.get("ram_media_mb", 1e9) + REGRESSAO_RAM_MB:
                problemas.append(f"{k} RAM {x['ram_media_mb']} MB > referência + {REGRESSAO_RAM_MB:.0f}")
        if nao_comparaveis:
            print("CONDIÇÕES NÃO COMPARÁVEIS (PC ocupado) — não reprova, mas confira:", nao_comparaveis)
        self.assertEqual(problemas, [], "possível regressão de consumo")
