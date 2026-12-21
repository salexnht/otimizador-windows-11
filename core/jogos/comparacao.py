"""Comparação de FPS antes × depois de uma otimização — só quando é honesta (plano da Etapa 5, seção 5b):

• só capturas do MESMO jogo (executável), COMPLETAS e que você marcou como "mesma cena" (benchmark do
  jogo ou trecho repetível) e com a mesma duração;
• pelo menos MIN_POR_LADO capturas de cada lado; senão: "inconclusivo — faltam N";
• uma diferença só conta se passar da variação entre as próprias capturas:
  |Δ| > max(MIN_RELATIVO da média de antes, 2 × erro padrão da diferença);
• avisa quando o driver da GPU ou a versão do PresentMon mudaram entre os lados (a diferença pode vir daí).
O ponto de corte é uma sessão do Histórico (qualquer lote aplicado: botão Otimizar ou as abas).
"""

import math
import statistics
from datetime import datetime

MIN_POR_LADO = 3
MIN_RELATIVO = 0.03          # 3%: abaixo disso nem um benchmark embutido costuma ser repetível
METRICAS = (("fps_medio", "FPS médio"), ("low_1", "1% low"), ("low_01", "0,1% low"))


def comparaveis(capturas: list[dict], duracao: float | None = None) -> list[dict]:
    saida = []
    for c in capturas:
        r = c.get("resultado") or {}
        if c.get("situacao") != "completa" or not r.get("comparavel"):
            continue
        if duracao is not None and abs((c.get("duracao_pedida") or 0) - duracao) > 0.5:
            continue
        saida.append(c)
    return saida


def _lado(caps: list[dict], chave: str) -> dict:
    vals = [c["resultado"][chave] for c in caps if (c.get("resultado") or {}).get(chave) is not None]
    if not vals:
        return {"n": 0, "media": None}
    return {"n": len(vals), "media": round(statistics.fmean(vals), 2), "min": round(min(vals), 2),
            "max": round(max(vals), 2), "desvio": round(statistics.stdev(vals), 3) if len(vals) > 1 else 0.0}


def comparar(capturas: list[dict], t_corte: float) -> dict:
    """capturas = de UM jogo (do jogos.db). t_corte = momento da otimização (epoch)."""
    base = comparaveis(capturas)
    # a duração mais usada manda (capturas de 30 s e de 60 s não se misturam)
    duracoes = [c.get("duracao_pedida") for c in base]
    dur = max(set(duracoes), key=duracoes.count) if duracoes else None
    base = comparaveis(capturas, dur)
    antes = [c for c in base if c["t"] < t_corte]
    depois = [c for c in base if c["t"] >= t_corte]
    r = {"duracao": dur, "n_antes": len(antes), "n_depois": len(depois), "linhas": [], "avisos": [],
         "veredito": "inconclusivo", "resumo": ""}
    faltam = [f"{MIN_POR_LADO - n} antes" if lado == "a" else f"{MIN_POR_LADO - n} depois"
              for lado, n in (("a", len(antes)), ("d", len(depois))) if n < MIN_POR_LADO]
    for chave, nome in METRICAS:
        a, d = _lado(antes, chave), _lado(depois, chave)
        linha = {"id": chave, "nome": nome, "antes": a, "depois": d, "veredito": "inconclusivo"}
        if a["n"] >= MIN_POR_LADO and d["n"] >= MIN_POR_LADO:
            delta = d["media"] - a["media"]
            erro = 2 * math.sqrt(a["desvio"] ** 2 / a["n"] + d["desvio"] ** 2 / d["n"])
            limite = max(MIN_RELATIVO * a["media"], erro)
            linha.update(diferenca=round(delta, 2), diferenca_pct=round(delta / a["media"] * 100, 1) if a["media"] else None,
                         limite=round(limite, 2),
                         veredito=("melhor" if delta > 0 else "pior") if abs(delta) > limite else "igual")
        r["linhas"].append(linha)
    if faltam:
        r["resumo"] = ("Inconclusivo: faltam capturas comparáveis (" + ", ".join(faltam) +
                       "). Marque \"mesma cena\" e repita o mesmo trecho/benchmark.")
    else:
        fps = r["linhas"][0]
        r["veredito"] = fps["veredito"]
        if fps["veredito"] == "igual":
            r["resumo"] = "Sem diferença mensurável de FPS (dentro da variação entre as capturas)"
        else:
            r["resumo"] = (f"FPS médio {fps['diferenca']:+.1f} ({fps['diferenca_pct']:+.1f}%) depois da otimização"
                           .replace(".", ","))
    for campo, nome in (("driver_gpu", "o driver da GPU"), ("pm_versao", "a versão do PresentMon")):
        va = {c.get(campo) for c in antes if c.get(campo)}
        vd = {c.get(campo) for c in depois if c.get(campo)}
        if va and vd and va != vd:
            r["avisos"].append(f"{nome} mudou entre as capturas de antes e de depois: parte da diferença pode vir daí")
    if any((c.get("resultado") or {}).get("dados_incompletos") for c in antes + depois):
        r["avisos"].append("alguma captura tem dados incompletos (eventos perdidos)")
    return r


def sessoes_de_corte(limite: int = 30) -> list[dict]:
    """Lotes do Histórico que aplicaram algo, para servir de ponto de corte: [{id, t, texto}]."""
    try:
        from core import historico
        sessoes = historico.listar_sessoes(limite)
    except Exception:
        return []
    saida = []
    for s in sessoes:
        if not s.get("ok") or s.get("simulacao"):
            continue
        try:
            t = datetime.fromisoformat(s["inicio"]).timestamp()
        except (ValueError, TypeError, KeyError):
            continue
        saida.append({"id": s["id"], "t": t,
                      "texto": f"{datetime.fromtimestamp(t):%d/%m %H:%M} — {s.get('origem') or 'alterações'} "
                               f"({s.get('ok')} item(ns))"})
    return saida
