"""Comparador ANTES × DEPOIS da otimização — só leitura, nada roda sozinho.

Fluxo (escolhido pelo usuário em 14/12/2026): mede o "antes" (60 s com o PC parado) → aplica →
reinicia → mede o "depois" → mostra os ganhos.

O que é medido (cada amostra a cada 1 s, só psutil e o contador de ociosidade — nada pesado):
  • RAM em uso (total − disponível; o cache do Windows não conta)   média e desvio
  • CPU em uso                                                       média e desvio
  • processos abertos                                                média e desvio
  • serviços rodando (lido uma vez)
  • tempo do último boot (registro "Diagnostics-Performance" do Windows, evento 100; precisa de
    administrador e o Windows só grava alguns minutos depois de ligar)
  • espaço livre no C: e o que a limpeza liberou (contado arquivo a arquivo)

Honestidade dos números:
  • uma diferença só vira "ganho" se passar do ruído: |Δ| > max(mínimo da métrica, 2 × erro padrão
    da diferença) (CPU, RAM e processos têm várias amostras de cada lado); boot: |Δ| > max(2 s, 10%)
    (uma medição de cada lado, varia de um boot para outro); senão: "sem diferença mensurável";
  • avisos quando o PC estava em uso durante a medição ou quando o "antes" foi medido com o PC ligado
    há muito tempo e o "depois" logo após o reinício (parte da RAM liberada é só efeito do reinício).
"""

import json
import math
import os
import statistics
import threading
import time
from datetime import datetime

import psutil

from core import contexto, logger

ARQ = "comparacao.json"
DURACAO_PADRAO_S = 10           # pedido de 14/12/2026: 1 min era demorado demais
ESPERA_RECOMENDADA_S = 120       # depois do reinício, esperar o Windows terminar de abrir tudo
OCIOSO_MIN_S = 5                 # amostra com teclado/mouse nos últimos 5 s = "PC em uso"
FRACAO_EM_USO_AVISO = 0.25
UPTIME_LONGO_S = 30 * 60

FASE_NENHUMA = "nenhuma"
FASE_APLICADA = "aplicada"        # antes medido + aplicado; esperando reinício / medir depois
FASE_CONCLUIDA = "concluida"

# id: (nome, unidade, menor_e_melhor, mínimo para contar como diferença)
METRICAS = {
    "ram_mb": ("RAM em uso com o PC parado", "MB", True, 50.0),
    "cpu_pct": ("CPU em uso com o PC parado", "%", True, 0.5),
    "processos": ("Processos abertos", "", True, 2.0),
}

_lock = threading.Lock()
_mem: dict | None = None          # modo simulação: nada vai para o disco


# ===================================================================== leituras (só leitura)
def amostra() -> dict:
    from core.nativo import segundos_sem_uso
    vm = psutil.virtual_memory()
    try:
        ocioso = segundos_sem_uso()
    except Exception:
        ocioso = None
    return {"cpu_pct": psutil.cpu_percent(None), "ram_mb": (vm.total - vm.available) / 2**20,
            "processos": float(len(psutil.pids())), "ocioso_s": ocioso}


def servicos_rodando() -> int | None:
    try:
        n = 0
        for s in psutil.win_service_iter():
            try:
                if s.status() == "running":
                    n += 1
            except (psutil.Error, OSError):
                pass
        return n
    except (psutil.Error, OSError, AttributeError):
        return None


def ultimo_boot() -> dict | None:
    """{"t": iso, "boot_ms": ...} do registro de desempenho do Windows (evento 100). None se indisponível."""
    from core import sistema
    script = ("$e = Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Diagnostics-Performance/Operational';"
              " Id=100} -MaxEvents 1; $d=@{}; ([xml]$e.ToXml()).Event.EventData.Data | ForEach-Object "
              "{ $d[$_.Name] = $_.'#text' }; [pscustomobject]@{t=$e.TimeCreated.ToUniversalTime().ToString('o');"
              " boot_ms=[int64]$d['BootTime']; principal_ms=[int64]$d['MainPathBootTime']} | ConvertTo-Json -Compress")
    s = sistema.powershell(script, timeout=30)
    if not s.ok:
        return None
    try:
        d = json.loads(s.out.strip().splitlines()[-1])
        ts = datetime.fromisoformat(d["t"].replace("Z", "+00:00")).timestamp()
        return {"t": ts, "boot_ms": int(d["boot_ms"]), "principal_ms": int(d.get("principal_ms") or 0)}
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def espaco_livre() -> int | None:
    try:
        from core import limpeza
        return limpeza.espaco_livre()
    except Exception:
        return None


# ===================================================================== medição
def _resumo(valores: list[float]) -> dict:
    if not valores:
        return {"media": None, "desvio": None, "n": 0}
    return {"media": round(statistics.fmean(valores), 2),
            "desvio": round(statistics.stdev(valores), 3) if len(valores) > 1 else 0.0, "n": len(valores)}


def medir(duracao_s: float = DURACAO_PADRAO_S, progresso=None, cancelar: threading.Event | None = None,
          ler_amostra=amostra, intervalo_s: float = 1.0, ler_boot=ultimo_boot, ler_servicos=servicos_rodando,
          ler_espaco=espaco_livre) -> dict | None:
    """Mede o "retrato" do PC. Devolve None se cancelado."""
    psutil.cpu_percent(None)                       # a 1ª leitura de CPU só serve de referência
    inicio = time.monotonic()
    amostras = []
    n_total = max(1, int(round(duracao_s / intervalo_s)))
    for i in range(n_total):
        alvo = inicio + (i + 1) * intervalo_s
        while True:
            if cancelar is not None and cancelar.is_set():
                return None
            falta = alvo - time.monotonic()
            if falta <= 0:
                break
            time.sleep(min(falta, 0.25))
        amostras.append(ler_amostra())
        if progresso:
            try:
                progresso(i + 1, n_total)
            except Exception:
                pass
    em_uso = [a for a in amostras if a.get("ocioso_s") is not None and a["ocioso_s"] < OCIOSO_MIN_S]
    try:
        boot_time = psutil.boot_time()
    except Exception:
        boot_time = None
    r = {"t": time.time(), "duracao_s": duracao_s, "boot_time": boot_time,
         "uptime_s": round(time.time() - boot_time) if boot_time else None,
         "em_uso_frac": round(len(em_uso) / len(amostras), 3) if amostras else 0.0,
         "servicos": ler_servicos(), "espaco_livre": ler_espaco(), "boot": ler_boot()}
    for k in METRICAS:
        r[k] = _resumo([float(a[k]) for a in amostras if a.get(k) is not None])
    return r


# ===================================================================== comparação
def _veredito(d: float, menor_melhor: bool) -> str:
    return "melhor" if (d < 0) == menor_melhor else "pior"


def comparar(antes: dict, depois: dict, aplicacao: dict | None = None) -> dict:
    linhas, avisos = [], []
    for k, (nome, un, menor_melhor, minimo) in METRICAS.items():
        a, b = antes.get(k) or {}, depois.get(k) or {}
        if a.get("media") is None or b.get("media") is None:
            linhas.append({"id": k, "nome": nome, "unidade": un, "antes": None, "depois": None,
                           "veredito": "indisponivel"})
            continue
        d = b["media"] - a["media"]
        ruido = 2 * math.sqrt((a.get("desvio") or 0) ** 2 / max(1, a.get("n") or 1) +
                              (b.get("desvio") or 0) ** 2 / max(1, b.get("n") or 1))
        limite = max(minimo, ruido)
        v = _veredito(d, menor_melhor) if abs(d) > limite else "igual"
        linhas.append({"id": k, "nome": nome, "unidade": un, "antes": a["media"], "depois": b["media"],
                       "diferenca": round(d, 2), "diferenca_pct": round(d / a["media"] * 100, 1) if a["media"] else None,
                       "limite_ruido": round(limite, 2), "veredito": v})
    sa, sb = antes.get("servicos"), depois.get("servicos")
    if sa is not None and sb is not None:
        d = sb - sa
        linhas.append({"id": "servicos", "nome": "Serviços rodando", "unidade": "", "antes": sa, "depois": sb,
                       "diferenca": d, "diferenca_pct": round(d / sa * 100, 1) if sa else None,
                       "veredito": "igual" if d == 0 else _veredito(d, True)})
    else:
        linhas.append({"id": "servicos", "nome": "Serviços rodando", "unidade": "", "antes": sa, "depois": sb,
                       "veredito": "indisponivel"})
    linhas.append(_linha_boot(antes, depois, aplicacao, avisos))
    if aplicacao and aplicacao.get("limpeza_bytes") is not None:
        lb = int(aplicacao["limpeza_bytes"])
        linhas.append({"id": "limpeza", "nome": "Espaço liberado pela limpeza", "unidade": "bytes", "antes": None,
                       "depois": lb, "diferenca": lb, "veredito": "melhor" if lb > 0 else "igual",
                       "nota": f"{aplicacao.get('limpeza_arquivos', 0)} arquivo(s) temporário(s) apagados"})
    for nome, r in (("antes", antes), ("depois", depois)):
        if (r.get("em_uso_frac") or 0) > FRACAO_EM_USO_AVISO:
            avisos.append(f"o PC estava em uso durante a medição do {nome} ({r['em_uso_frac']:.0%} do tempo): "
                          "CPU e RAM podem ter variado por isso")
    if (antes.get("uptime_s") or 0) > UPTIME_LONGO_S and (depois.get("uptime_s") or 0) < UPTIME_LONGO_S:
        avisos.append("o \"antes\" foi medido com o PC ligado há "
                      f"{_duracao(antes['uptime_s'])} e o \"depois\" logo após o reinício: parte da RAM e dos "
                      "processos a menos pode ser só efeito do reinício. Para a comparação mais justa, reinicie o PC "
                      "antes de clicar em Otimizar")
    ganhos = [l for l in linhas if l["veredito"] == "melhor"]
    return {"linhas": linhas, "avisos": avisos, "resumo": resumo(ganhos)}


def comparar_rapido(antes: dict, depois: dict, limpeza_bytes: int | None = None) -> dict:
    """Comparação do botão "Otimizar agora" (antes e depois na mesma sessão, sem reinício): RAM, CPU,
    processos, serviços e espaço liberado. Sem tempo de inicialização (só muda com reinício) e sem o aviso
    de "PC em uso" (o clique no botão sempre cai dentro dos primeiros segundos da medição)."""
    apl = {"limpeza_bytes": limpeza_bytes, "limpeza_arquivos": 0} if limpeza_bytes else None
    r = comparar(antes, depois, apl)
    r["linhas"] = [l for l in r["linhas"] if l["id"] != "boot"]
    for l in r["linhas"]:
        if l["id"] == "limpeza":
            l.pop("nota", None)
        l["nome"] = NOMES_CURTOS.get(l["id"], l["nome"])
    r["avisos"] = [a for a in r["avisos"] if "inicialização" not in a and "em uso" not in a and "reinício" not in a]
    r["resumo"] = resumo([l for l in r["linhas"] if l["veredito"] == "melhor"])
    return r


NOMES_CURTOS = {"ram_mb": "RAM em uso", "cpu_pct": "CPU em uso", "processos": "Processos", "servicos": "Serviços",
                "limpeza": "Espaço liberado"}


def _linha_boot(antes, depois, aplicacao, avisos) -> dict:
    base = {"id": "boot", "nome": "Tempo de inicialização do Windows", "unidade": "s"}
    ba, bb = antes.get("boot"), depois.get("boot")
    t_apl = (aplicacao or {}).get("t")
    if bb and t_apl and bb["t"] < t_apl:
        bb = None                                  # registro é de um boot anterior à otimização
    if not ba or not bb:
        falta = "o \"antes\"" if not ba else "o \"depois\""
        avisos.append(f"tempo de inicialização indisponível para {falta} (o Windows grava esse registro alguns "
                      "minutos depois de ligar e só é lido como administrador)")
        return {**base, "antes": ba["boot_ms"] / 1000 if ba else None,
                "depois": bb["boot_ms"] / 1000 if bb else None, "veredito": "indisponivel"}
    a, b = ba["boot_ms"] / 1000, bb["boot_ms"] / 1000
    d = b - a
    limite = max(2.0, 0.10 * a)
    return {**base, "antes": round(a, 1), "depois": round(b, 1), "diferenca": round(d, 1),
            "diferenca_pct": round(d / a * 100, 1) if a else None, "limite_ruido": round(limite, 1),
            "veredito": _veredito(d, True) if abs(d) > limite else "igual",
            "nota": "uma medição de cada lado; o tempo de boot varia de um boot para outro"}


def _duracao(s: float) -> str:
    s = int(s)
    if s >= 3600:
        return f"{s // 3600} h {s % 3600 // 60} min"
    return f"{s // 60} min"


def formatar_valor(v, unidade: str) -> str:
    if v is None:
        return "—"
    if unidade == "bytes":
        from core.formato import formatar_bytes
        return formatar_bytes(v)
    if unidade == "MB":
        return f"{v / 1024:.2f} GB".replace(".", ",") if abs(v) >= 1024 else f"{v:.0f} MB"
    if unidade == "%":
        return f"{v:.1f}%".replace(".", ",")
    if unidade == "s":
        return f"{v:.1f} s".replace(".", ",")
    return f"{v:.0f}" if isinstance(v, float) else str(v)


def resumo(ganhos: list[dict]) -> str:
    partes = []
    for l in ganhos:
        d = abs(l.get("diferenca") or 0)
        if l["id"] == "ram_mb":
            partes.append(f"{formatar_valor(d, 'MB')} de RAM a menos")
        elif l["id"] == "cpu_pct":
            partes.append(f"CPU {formatar_valor(d, '%')} mais baixa")
        elif l["id"] == "processos":
            partes.append(f"{d:.0f} processos a menos")
        elif l["id"] == "servicos":
            partes.append(f"{d:.0f} serviços a menos")
        elif l["id"] == "boot":
            partes.append(f"Windows inicia {formatar_valor(d, 's')} mais rápido")
        elif l["id"] == "limpeza":
            partes.append(f"{formatar_valor(d, 'bytes')} liberados")
    return " · ".join(partes) if partes else "nenhum ganho acima da variação normal da medição"


# ===================================================================== estado (arquivo pequeno)
def _caminho() -> str:
    return os.path.join(contexto.pasta_dados(), ARQ)


def ler() -> dict | None:
    with _lock:
        if contexto.simular():
            return json.loads(json.dumps(_mem)) if _mem else None
        try:
            with open(_caminho(), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None


def _gravar(d: dict | None):
    global _mem
    with _lock:
        if contexto.simular():
            _mem = json.loads(json.dumps(d)) if d else None
            return
        if d is None:
            if os.path.exists(_caminho()):
                os.remove(_caminho())
            return
        tmp = _caminho() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _caminho())


def esquecer_memoria():
    """Testes: zera o estado da simulação."""
    global _mem
    with _lock:
        _mem = None


def registrar_aplicacao(antes: dict | None, ajustes: list[dict], limpeza_bytes: int | None,
                        limpeza_arquivos: int = 0) -> dict:
    try:
        boot_time = psutil.boot_time()
    except Exception:
        boot_time = None
    d = {"versao": 1, "fase": FASE_APLICADA, "antes": antes, "depois": None, "comparacao": None,
         "aplicacao": {"t": time.time(), "boot_time": boot_time, "ajustes": ajustes,
                       "limpeza_bytes": limpeza_bytes, "limpeza_arquivos": limpeza_arquivos,
                       "requer_reinicio": any(a.get("ok") and a.get("requer_reinicio") for a in ajustes)}}
    _gravar(d)
    ok = sum(1 for a in ajustes if a.get("ok"))
    logger.info("Otimizar ao máximo", f"{ok}/{len(ajustes)} ajustes aplicados; limpeza {limpeza_bytes} bytes; "
                                      f"antes medido: {antes is not None}")
    return d


def registrar_depois(depois: dict) -> dict:
    d = ler() or {}
    if d.get("fase") != FASE_APLICADA or not d.get("antes"):
        raise ValueError("não há uma otimização aguardando a medição do depois")
    d["depois"] = depois
    d["comparacao"] = comparar(d["antes"], depois, d.get("aplicacao"))
    d["fase"] = FASE_CONCLUIDA
    _gravar(d)
    logger.info("Comparação antes × depois", d["comparacao"]["resumo"])
    return d


def descartar():
    _gravar(None)


def situacao(boot_time_atual: float | None = None) -> dict:
    """O que a tela deve mostrar agora."""
    d = ler()
    if not d:
        return {"fase": FASE_NENHUMA, "dados": None}
    if d.get("fase") == FASE_CONCLUIDA:
        return {"fase": FASE_CONCLUIDA, "dados": d}
    apl = d.get("aplicacao") or {}
    if boot_time_atual is None:
        try:
            boot_time_atual = psutil.boot_time()
        except Exception:
            boot_time_atual = None
    reiniciou = bool(boot_time_atual and apl.get("boot_time") and abs(boot_time_atual - apl["boot_time"]) > 5)
    uptime = time.time() - boot_time_atual if boot_time_atual else None
    return {"fase": FASE_APLICADA, "dados": d, "reiniciou": reiniciou, "sem_antes": not d.get("antes"),
            "precisa_reiniciar": bool(apl.get("requer_reinicio")) and not reiniciou,
            "pode_medir": bool(d.get("antes")) and (reiniciou or not apl.get("requer_reinicio")),
            "uptime_s": uptime,
            "esperar_s": max(0, ESPERA_RECOMENDADA_S - uptime) if (reiniciou and uptime is not None) else 0}
