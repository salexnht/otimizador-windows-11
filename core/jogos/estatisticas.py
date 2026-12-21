"""Números de uma captura — definições FIXAS (cada ferramenta usa uma diferente; estas são as nossas):

• FPS médio         = quadros apresentados ÷ soma dos tempos de quadro (s).
• percentil p       = interpolação linear entre vizinhos ordenados, posição (n − 1)·p
                      (o mesmo método "linear" do numpy/Excel PERCENTIL.INC).
• 1% low / 0,1% low = 1000 ÷ percentil 99 / 99,9 do tempo de quadro (ms) — o FPS equivalente ao
                      quadro mais lento entre os 99% / 99,9% mais rápidos. Só calculado com quadros
                      suficientes (≥ 100 para 1%, ≥ 1000 para 0,1%); senão fica None com o motivo.
• exibidos          = quadros que chegaram à tela (DisplayedTime ≠ NA); descartados = apresentados − exibidos.
• travada (🧪 heurística ajustável) = quadro com tempo > FATOR × mediana móvel dos JANELA quadros
                      anteriores **e** > mediana + MARGEM_MS. Precisa de MIN_ANTERIORES quadros antes.
• limitante         = no máximo uma HIPÓTESE (MsCPUBusy × MsGPUBusy × tempo de quadro), sempre com as
                      explicações alternativas.
"""

import statistics
from collections import deque

JANELA_MEDIANA = 30
MIN_ANTERIORES = 10
FATOR_TRAVADA = 2.0
MARGEM_TRAVADA_MS = 8.0
MIN_QUADROS_1 = 100
MIN_QUADROS_01 = 1000
OCUPADO_LIMITE = 0.85        # CPU/GPU ocupada ≥ 85% do tempo de quadro → candidata a limite
OCIOSO_LIMITE = 0.70         # as duas < 70% → ninguém parece ser o limite

ALTERNATIVAS = ["um limite de FPS (no jogo, no driver ou em outro programa)",
                "V-Sync / sincronização com a taxa do monitor",
                "cena de menu, carregamento ou pausa durante a captura"]


def percentil(valores_ordenados: list[float], p: float) -> float | None:
    """p em 0..1; lista JÁ ordenada. Interpolação linear, posição (n − 1)·p."""
    n = len(valores_ordenados)
    if n == 0:
        return None
    if n == 1:
        return valores_ordenados[0]
    pos = (n - 1) * p
    i = int(pos)
    frac = pos - i
    if i + 1 >= n:
        return valores_ordenados[-1]
    return valores_ordenados[i] + (valores_ordenados[i + 1] - valores_ordenados[i]) * frac


def travadas(quadros_ms: list[float], tempos_ms: list[float | None] | None = None,
             janela: int = JANELA_MEDIANA, fator: float = FATOR_TRAVADA,
             margem_ms: float = MARGEM_TRAVADA_MS, min_anteriores: int = MIN_ANTERIORES) -> list[dict]:
    """[{indice, t_s, ms, mediana_ms}] dos quadros que se encaixam na definição de travada."""
    ant: deque = deque(maxlen=janela)
    saida = []
    acumulado = 0.0
    for i, ms in enumerate(quadros_ms):
        if len(ant) >= min_anteriores:
            med = statistics.median(ant)
            if ms > fator * med and ms > med + margem_ms:
                t = tempos_ms[i] if tempos_ms and tempos_ms[i] is not None else acumulado
                saida.append({"indice": i, "t_s": round(t / 1000.0, 3), "ms": round(ms, 3),
                              "mediana_ms": round(med, 3)})
        acumulado += ms
        ant.append(ms)
    return saida


def limitante(quadros_ms: list[float], cpu_ms: list[float], gpu_ms: list[float]) -> dict:
    """Hipótese sobre o que limita o FPS nesta cena (nunca uma conclusão)."""
    base = {"nivel": "hipótese", "alternativas": list(ALTERNATIVAS)}
    if len(cpu_ms) < MIN_QUADROS_1 or len(gpu_ms) < MIN_QUADROS_1:
        return {**base, "hipotese": None,
                "motivo": "o CSV não trouxe tempos de CPU/GPU ocupada suficientes para formar uma hipótese"}
    q, c, g = statistics.median(quadros_ms), statistics.median(cpu_ms), statistics.median(gpu_ms)
    rc, rg = c / q if q else 0.0, g / q if q else 0.0
    dados = {"quadro_mediana_ms": round(q, 3), "cpu_ocupada_mediana_ms": round(c, 3),
             "gpu_ocupada_mediana_ms": round(g, 3)}
    if rg >= OCUPADO_LIMITE and g >= c:
        h = "gpu"
        texto = (f"a GPU parece ser o limite nesta cena: fica ocupada ~{rg:.0%} do tempo de cada quadro "
                 f"(CPU ~{rc:.0%})")
    elif rc >= OCUPADO_LIMITE and c > g:
        h = "cpu"
        texto = (f"a CPU parece ser o limite nesta cena: fica ocupada ~{rc:.0%} do tempo de cada quadro "
                 f"(GPU ~{rg:.0%})")
    elif max(rc, rg) < OCIOSO_LIMITE:
        h = "espera"
        texto = (f"nem a CPU (~{rc:.0%}) nem a GPU (~{rg:.0%}) ficam ocupadas o quadro todo: o ritmo parece "
                 "ditado por outra coisa")
    else:
        h = "inconclusivo"
        texto = f"CPU (~{rc:.0%}) e GPU (~{rg:.0%}) sem um limite claro"
    return {**base, "hipotese": h, "texto": texto, **dados}


PONTOS_SERIE = 600


def serie(quadros: list, pontos: int = PONTOS_SERIE) -> list[list[float]]:
    """Série reduzida para o gráfico: [[t_s, maior tempo de quadro do trecho]]. O MAIOR de cada trecho
    (não a média) para nenhuma travada sumir do gráfico."""
    if not quadros:
        return []
    passo = max(1, -(-len(quadros) // pontos))
    saida, acumulado = [], 0.0
    for i in range(0, len(quadros), passo):
        bloco = quadros[i:i + passo]
        t = bloco[0].t_ms if bloco[0].t_ms is not None else acumulado
        saida.append([round(t / 1000.0, 3), round(max(q.ms for q in bloco), 3)])
        acumulado += sum(q.ms for q in bloco)
    return saida


def calcular(quadros: list, dados_incompletos: bool = False) -> dict:
    """quadros = lista de csv_pm.Quadro (uma swapchain). Devolve só números e definições."""
    ms = [q.ms for q in quadros]
    n = len(ms)
    if n == 0:
        return {"quadros_apresentados": 0, "motivo": "nenhum quadro capturado"}
    soma = sum(ms)
    ordenados = sorted(ms)
    p50, p95, p99, p999 = (percentil(ordenados, p) for p in (0.50, 0.95, 0.99, 0.999))
    r = {
        "quadros_apresentados": n,
        "duracao_quadros_s": round(soma / 1000.0, 3),
        "fps_medio": round(n / (soma / 1000.0), 2),
        "quadro_ms": {"p50": round(p50, 3), "p95": round(p95, 3), "p99": round(p99, 3),
                      "min": round(ordenados[0], 3), "max": round(ordenados[-1], 3),
                      "media": round(soma / n, 3)},
        "low_1": round(1000.0 / p99, 2) if n >= MIN_QUADROS_1 else None,
        "low_01": round(1000.0 / p999, 2) if n >= MIN_QUADROS_01 else None,
        "avisos": [],
        "dados_incompletos": bool(dados_incompletos),
    }
    if n < MIN_QUADROS_1:
        r["avisos"].append(f"poucos quadros ({n}) para o 1% low (mínimo {MIN_QUADROS_1})")
    if n < MIN_QUADROS_01:
        r["avisos"].append(f"poucos quadros ({n}) para o 0,1% low (mínimo {MIN_QUADROS_01})")
    exib = [q.exibido for q in quadros]
    if all(e is None for e in exib):
        r["quadros_exibidos"] = None
        r["quadros_descartados"] = None
        r["avisos"].append("o CSV não informa quais quadros chegaram à tela")
    else:
        ne = sum(1 for e in exib if e)
        r["quadros_exibidos"] = ne
        r["quadros_descartados"] = n - ne
        r["fps_exibido"] = round(ne / (soma / 1000.0), 2)
    tr = travadas(ms, [q.t_ms for q in quadros])
    r["travadas"] = {"quantidade": len(tr), "lista": tr,
                     "definicao": {"janela": JANELA_MEDIANA, "fator": FATOR_TRAVADA, "margem_ms": MARGEM_TRAVADA_MS,
                                   "nivel": "heurística ajustável"}}
    r["limitante"] = limitante(ms, [q.cpu_ms for q in quadros if q.cpu_ms is not None],
                               [q.gpu_ms for q in quadros if q.gpu_ms is not None])
    r["serie"] = serie(quadros)
    if dados_incompletos:
        r["avisos"].append("dados incompletos: o PresentMon indicou eventos perdidos durante a captura")
    return r
