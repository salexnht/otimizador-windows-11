"""Acompanhamento do que foi feito a partir de uma recomendação (Etapa 4b).

Dois resultados, sempre separados:

1. ESTADO — o problema apontado ainda existe? (o diagnóstico diz "nada" para o mesmo item →
   "corrigido"; o ajuste foi desfeito pelo Histórico → "desfeito"). É verificação direta.
2. DESEMPENHO — comparação antes/depois de uma métrica. Regras (pedido do usuário):
   • mesma métrica, mesmo contexto disponível (minutos com o monitor aberto, mesmo hardware e Windows);
   • dados suficientes dos DOIS lados; senão → "inconclusivo";
   • mudanças externas na janela (outros ajustes aplicados/desfeitos, hardware ou Windows diferentes)
     → "inconclusivo";
   • uma diferença NUNCA é atribuída automaticamente à ação: o veredito é "diferença observada depois
     da ação", com a ressalva escrita. Só "sem diferença mensurável" (com dados suficientes e sem
     mudanças externas) alimenta o aprendizado ("não recomendar de novo nestas condições").
"""

import statistics

INCONCLUSIVO = "inconclusivo"
SEM_DIFERENCA = "sem_diferenca"
DIFERENCA_OBSERVADA = "diferenca_observada"
NAO_APLICAVEL = "nao_aplicavel"          # a ação não tem métrica de desempenho associada

CORRIGIDO, PERSISTE, DESFEITO, AGUARDANDO = "corrigido", "persiste", "desfeito", "aguardando"

HORAS_MINIMAS = 3.0          # 🧪 por lado
JANELA_S = 7 * 86400         # 🧪 até 7 dias antes e depois


def _n(v):
    return f"{v:.1f}".replace(".", ",")


def _iqr(v):
    if len(v) < 4:
        return 0.0
    q = statistics.quantiles(v, n=4)
    return q[2] - q[0]


def comparar(antes: list[tuple], depois: list[tuple], mudancas_externas: list[str], unidade: str = "") -> dict:
    """antes/depois = [(t, media, minimo, maximo)] por minuto. Retorna {veredito, texto, ...}."""
    ha, hd = len(antes) / 60, len(depois) / 60
    base = {"horas_antes": round(ha, 1), "horas_depois": round(hd, 1), "mudancas_externas": mudancas_externas}
    if mudancas_externas:
        return {**base, "veredito": INCONCLUSIVO,
                "texto": "Inconclusivo: houve outras mudanças no mesmo período (" + "; ".join(mudancas_externas) +
                         "), então não dá para separar o efeito desta ação."}
    if ha < HORAS_MINIMAS or hd < HORAS_MINIMAS:
        return {**base, "veredito": INCONCLUSIVO,
                "texto": f"Inconclusivo: dados insuficientes ({_n(ha)} h antes e {_n(hd)} h depois; são necessárias "
                         f"{HORAS_MINIMAS:.0f} h de cada lado com o monitor aberto)."}
    va, vd = [x[1] for x in antes], [x[1] for x in depois]
    ma, md = statistics.median(va), statistics.median(vd)
    ruido = max(_iqr(va), _iqr(vd)) / 2 + 1.0       # 🧪 variação normal + margem mínima
    dif = md - ma
    base.update(mediana_antes=round(ma, 2), mediana_depois=round(md, 2), diferenca=round(dif, 2),
                ruido=round(ruido, 2))
    if abs(dif) <= ruido:
        return {**base, "veredito": SEM_DIFERENCA,
                "texto": f"Sem diferença mensurável: {_n(ma)} {unidade} antes e {_n(md)} {unidade} depois (dentro da "
                         "variação normal)."}
    sentido = "subiu" if dif > 0 else "caiu"
    return {**base, "veredito": DIFERENCA_OBSERVADA,
            "texto": f"Depois da ação o valor {sentido} de {_n(ma)} para {_n(md)} {unidade}. Isso aconteceu DEPOIS da "
                     "ação, mas não prova que foi causado por ela (uso diferente, atualizações e outros fatores "
                     "também mudam o resultado)."}


def mudancas_externas(sessoes: list[dict], acao: dict, condicoes_agora: dict, ate: float) -> list[str]:
    """Outros lotes (aplicar/desfazer) na janela da comparação e troca de hardware/Windows."""
    saida = []
    t0 = acao["t"] - JANELA_S
    from datetime import datetime
    for s in sessoes:
        try:
            ts = datetime.fromisoformat(s["inicio"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if s.get("id") == acao.get("sessao"):
            continue
        if t0 <= ts <= ate:
            saida.append(f"sessão #{s['id']} ({s.get('origem') or '?'})")
    cond = acao.get("condicoes") or {}
    for k, rotulo in (("cpu", "processador"), ("gpus", "placa de vídeo"), ("windows", "versão do Windows")):
        if k in cond and cond.get(k) != condicoes_agora.get(k):
            saida.append(f"{rotulo} mudou")
    return saida


def veredito_estado(acao: dict, rel, desfeita: bool) -> str:
    """O problema que motivou a ação ainda aparece no diagnóstico?"""
    if desfeita:
        return DESFEITO
    atuais = [r for r in rel.todos() if r.chave == acao["chave"]]
    if any(r.situacao == "nada" for r in atuais) or (not atuais and acao["regra"] in rel.regras_avaliadas
                                                      and not any(r.regra == acao["regra"] and
                                                                  r.situacao == "nao_avaliado"
                                                                  for r in rel.todos())):
        return CORRIGIDO
    if any(r.situacao in ("achado", "observando") for r in atuais):
        return PERSISTE
    return AGUARDANDO
