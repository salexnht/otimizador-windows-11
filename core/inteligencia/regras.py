"""Regras da 1ª versão (docs/etapa4_regras.md — Partes G e H). Todas são funções PURAS de
(Fatos, Memoria) → [Resultado]: não leem o sistema e não alteram nada.

Limites: 📘 = documentado (fonte no doc) · 🧪 = heurística nossa (ajustável). Cada evidência
diz a sua origem, para nunca apresentar suposição como fato.
"""

import hashlib
import statistics
import time
from dataclasses import dataclass
from datetime import datetime

from core.inteligencia.fatos import MODO_MELHOR_EFICIENCIA, PLANO_ECONOMIA
from core.inteligencia.modelo import (ACHADO, CONFIRMADO, CONTADORES, DISPOSITIVO, DOCUMENTADO, HEURISTICA,
                                      HIPOTESE, INFORMATIVO, MANUTENCAO, MEDIDO, NADA, NAO_AVALIADO, OBSERVACAO,
                                      OBSERVANDO, PREFERENCIA, PROBLEMA, Evidencia, Resultado)

# ------------------------------------------------------------------ limites
R1_TOLERANCIA = 0.97              # 🧪 margem de arredondamento/leitura do BIOS
R2_COMMIT_PCT = 90.0              # 🧪 memória comprometida (do limite DO MOMENTO)
R2_DISP_PCT, R2_DISP_GB = 10.0, 2.0   # 🧪 disponível < 10% da RAM E < 2 GB
R2_MIN_SEGUIDOS = 5               # 🧪 minutos seguidos por episódio
R2_SESSOES, R2_DIAS = 3, 2        # 🧪 recorrência
R2_COBERTURA_H = 3.0              # 🧪 horas mínimas de dados em 7 dias
R2_PAGINACAO_X, R2_PAGINACAO_MIN = 3.0, 50.0   # 🧪 leitura de páginas ≥ 3× a linha de base deste PC e ≥ 50/s
GAP_SESSAO_S = 600                # 🧪 > 10 min sem dados = outra sessão
R12_MANUT_GB, R12_PROB_GB, R12_FOLGA_GB = 20.0, 10.0, 5.0      # 🧪 (ancorados em fatos 📘 do doc)
R12_JANELA_MANUT_S, R12_JANELA_PROB_S = 86400, 3600            # 🧪 confirmação
R13_DESGASTE_ATENCAO, R13_DESGASTE_LIMITE = 90, 100            # 🧪 90 · 📘 100 = limite estimado
R13_INTERVALO_ERROS_S = 20 * 3600                              # 🧪 "de um dia para o outro"
R14_JANELA_RETRIM_S = 30 * 86400                               # 🧪 sobre a agenda semanal padrão 📘
DATA_GENERICA_DRIVER = "2006-06-21"   # data fixa de drivers que vêm com o Windows (a confirmar)


# ------------------------------------------------------------------ ajudantes
def _ev(texto, origem=MEDIDO):
    return Evidencia(texto, origem)


def _num(v, casas=1):
    return f"{v:.{casas}f}".replace(".", ",")


def _data(t):
    return time.strftime("%d/%m %H:%M", time.localtime(t))


def _frase(texto: str) -> str:
    """Primeira letra maiúscula e ponto final, sem mexer no resto (capitalize() estragaria siglas)."""
    return (texto[:1].upper() + texto[1:]).rstrip(".") + "."


def _nao(regra, objeto, motivo, titulo=""):
    return Resultado(regra, objeto, NAO_AVALIADO, titulo=titulo, motivo=motivo)


def _linhas_validas(linhas, maximo=100.0):
    """Descarta minutos incoerentes (mín > média > máx, fora de 0..máximo): dados contraditórios."""
    ok, ruins = [], 0
    for t, md, mn, mx in linhas or []:
        if None in (t, md, mn, mx) or not (-0.5 <= mn <= md + 0.5 and md <= mx + 0.5 and mx <= maximo + 0.5):
            ruins += 1
            continue
        ok.append((t, md, mn, mx))
    return sorted(ok), ruins


def _sessoes(linhas):
    """{t: id_da_sessão}: um intervalo > GAP_SESSAO_S sem dados começa outra sessão."""
    sess, atual, ant = {}, 0, None
    for t, *_ in linhas:
        if ant is not None and t - ant > GAP_SESSAO_S:
            atual += 1
        sess[t] = atual
        ant = t
    return sess


def _episodios(linhas, cond, minimo=R2_MIN_SEGUIDOS):
    """Trechos de minutos CONSECUTIVOS que satisfazem cond, com pelo menos `minimo` minutos."""
    eps, atual = [], []
    for linha in linhas:
        if cond(linha) and (not atual or linha[0] - atual[-1][0] <= 60):
            atual.append(linha)
        else:
            if len(atual) >= minimo:
                eps.append(atual)
            atual = [linha] if cond(linha) else []
    if len(atual) >= minimo:
        eps.append(atual)
    return eps


def _recorrencia(eps, linhas):
    sess = _sessoes(linhas)
    sessoes = {sess[e[0][0]] for e in eps}
    dias = {datetime.fromtimestamp(e[0][0]).date() for e in eps}
    return sessoes, dias


def _desc_ep(eps, texto_valor, n=3):
    return "; ".join(f"{texto_valor(e)} por {len(e)} min ({_data(e[0][0])})" for e in eps[-n:])


def _reinicio_pendente(f) -> bool:
    rw = f.reinicio_windows or {}
    return bool(f.pendentes_app) or bool(rw.get("wu")) or bool(rw.get("cbs"))


# ===================================================================== R1
def r1_velocidade_ram(f, m):
    from core.detalhes import _mhz_do_modelo
    if f.inventario is None:
        return [_nao("R1", "ram", "inventário indisponível: " + f.indisponivel.get("inventario", "?"))]
    mods = list(f.inventario.ram_modulos or [])
    if not mods:
        return [_nao("R1", "ram", "o Windows não informou os módulos de memória")]
    assinatura = "|".join(sorted(f"{x.slot}:{x.capacidade}:{x.modelo}" for x in mods))
    obj = "modulos:" + hashlib.sha1(assinatura.encode()).hexdigest()[:10]     # trocar módulos = outro objeto
    confs = [x.mhz_configurado for x in mods]
    if any(not c for c in confs):
        return [_nao("R1", obj, "o Windows não informou a velocidade configurada de algum módulo")]
    if len(set(confs)) > 1:
        return [_nao("R1", obj, f"dados contraditórios: os módulos informam velocidades configuradas diferentes "
                                f"({', '.join(map(str, confs))}), mas a memória trabalha numa só")]
    refs = []
    for x in mods:
        cands = [v for v in (x.mhz_nominal, _mhz_do_modelo(x.modelo)) if v]
        if not cands:
            return [_nao("R1", obj, f"não foi possível saber a velocidade do módulo {x.slot or '?'} (o código do "
                                    "modelo não traz a velocidade e o Windows não informou a nominal)")]
        refs.append(max(cands))
    conf, ref = confs[0], min(refs)
    if 0.45 * ref <= conf <= 0.55 * ref:
        return [_nao("R1", obj, f"unidade ambígua: o Windows informou {conf}, cerca de metade de {ref} — pode ser o "
                                "clock real (MHz) e não a taxa (MT/s); não dá para concluir")]
    evid = [_ev(f"Velocidade em uso: {conf} MT/s · velocidade dos módulos: {ref} MT/s ({len(mods)} módulo(s))"),
            _ev("Referência = o módulo mais lento do conjunto (todos trabalham na velocidade dele)", DOCUMENTADO)]
    if conf >= R1_TOLERANCIA * ref:
        return [Resultado("R1", obj, NADA, "Memória na velocidade dos módulos", evidencias=evid, confirmar_aberturas=2)]
    notebook, quatro = f.tem_bateria is True, len(mods) >= 4
    evid.append(_ev(f"Abaixo de {int(R1_TOLERANCIA * 100)}% da velocidade dos módulos", HEURISTICA))
    limites = ["a velocidade anunciada pelo módulo (perfil XMP/EXPO) é certificada pelo fabricante da MEMÓRIA, "
               "não pelo do processador: pode estar acima do que o processador ou a placa suportam oficialmente"]
    if quatro:
        limites.append("com 4 módulos (ou DDR5 com 2 por canal) a velocidade oficial costuma ser menor")
    if notebook:
        limites.append("em notebooks isso geralmente é fixo pelo fabricante")
    limites.append("o perfil pode ter sido desligado de propósito, por estabilidade")
    return [Resultado(
        "R1", obj, ACHADO, "A memória pode estar abaixo da velocidade dos módulos",
        nivel=HIPOTESE, tipo=INFORMATIVO if (notebook or quatro) else PROBLEMA, gravidade=30,
        resumo=f"Os módulos indicam {ref} MT/s e o sistema usa {conf} MT/s. Isso NÃO garante que o seu PC suporte "
               f"{ref} MT/s.",
        evidencias=evid, alternativa=_frase("; ".join(limites)),
        acao="Se quiser investigar: confira no site do fabricante do processador e da placa a velocidade OFICIAL "
             "suportada com esta quantidade de módulos; só então avalie o perfil XMP/EXPO na BIOS e teste a "
             "estabilidade antes do uso normal. O app não altera a BIOS.",
        risco="Médio: memória acima do suportado pode causar travamentos, erros e corrupção de dados.",
        nao_sabemos="Não temos a especificação oficial do seu processador/placa nem medição de ganho; o benefício "
                    "depende do uso e não pode ser estimado aqui.",
        retrato={"conf": conf, "ref": ref}, confirmar_aberturas=2)]


def _historico_insuficiente(horas: float) -> str:
    falta = max(0.0, R2_COBERTURA_H - horas)
    return (f"histórico insuficiente para avaliar a memória: {_num(horas)} h de {_num(R2_COBERTURA_H, 0)} h necessárias "
            f"(faltam {_num(falta)} h). O histórico só é gravado com o Dashboard ou uma aba de hardware aberta. "
            "Nenhuma conclusão é tirada antes disso.")


# ===================================================================== R2a
def r2a_pressao_memoria(f, m):
    if "ram.commit" not in f.metricas:
        motivo = f.indisponivel.get("metricas")
        return [_nao("R2a", "ram", "histórico de memória indisponível" + (f": {motivo}" if motivo else ""))]
    linhas, ruins = _linhas_validas(f.metricas["ram.commit"])
    horas = len(linhas) / 60
    if horas < R2_COBERTURA_H:          # pouco histórico: nenhuma conclusão, nem parcial
        return [_nao("R2a", "ram", _historico_insuficiente(horas))]
    eps = _episodios(linhas, lambda x: x[1] >= R2_COMMIT_PCT)
    extra = [_ev(f"{ruins} minuto(s) com dados incoerentes foram descartados", MEDIDO)] if ruins else []
    if not eps:
        pico = max(x[3] for x in linhas)
        return [Resultado("R2a", "ram", NADA, "Memória comprometida dentro do normal", evidencias=[
            _ev(f"{_num(horas)} h observadas em 7 dias; pico {_num(pico, 0)}%")] + extra)]
    sessoes, dias = _recorrencia(eps, linhas)
    evid = [_ev(f"Memória comprometida ≥ {_num(R2_COMMIT_PCT, 0)}%: "
                + _desc_ep(eps, lambda e: f"até {_num(max(x[3] for x in e), 0)}%"), MEDIDO),
            _ev(f"Limites: ≥ {R2_MIN_SEGUIDOS} min seguidos, em ≥ {R2_SESSOES} sessões e ≥ {R2_DIAS} dias", HEURISTICA),
            _ev("O limite usado é o do momento: com paginação automática ele cresce (até 3× a RAM ou 4 GB, limitado "
                "a 1/8 do disco)", DOCUMENTADO)] + extra
    retrato = {"episodios": len(eps), "sessoes": len(sessoes)}
    if len(sessoes) < R2_SESSOES or len(dias) < R2_DIAS:
        return [Resultado("R2a", "ram", OBSERVANDO, "Memória comprometida alta (observando)", evidencias=evid,
                          motivo=f"ainda não é uma conclusão: visto em {len(sessoes)} sessão(ões) e {len(dias)} dia(s); "
                                 f"precisa de {R2_SESSOES} sessões em {R2_DIAS} dias", retrato=retrato)]
    return [Resultado(
        "R2a", "ram", ACHADO, "Memória comprometida perto do limite, de forma recorrente", nivel=CONFIRMADO,
        tipo=PROBLEMA, gravidade=60, evidencias=evid, retrato=retrato,
        resumo="O Windows chegou perto do limite de memória que pode reservar para os programas, várias vezes. "
               "Perto de 100%, programas podem falhar ao pedir memória.",
        alternativa="Programas que reservam muita memória sem usar (ex.: máquinas virtuais) também elevam esse número.",
        acao="Veja na aba Memória RAM quem mais usa memória nesses horários. Se for o seu uso normal, mais RAM ou um "
             "arquivo de paginação maior evitaria falhas.",
        risco="Nenhum: nada é alterado.",
        nao_sabemos="Ainda não guardamos quais programas estavam abertos nesses momentos (fase 2).")]


# ===================================================================== R2b
def r2b_falta_ram_fisica(f, m):
    if "ram.uso" not in f.metricas or not f.ram_total:
        return [_nao("R2b", "ram", "histórico de memória ou total de RAM indisponível")]
    total_gb = f.ram_total / 2**30
    linhas, ruins = _linhas_validas(f.metricas["ram.uso"])
    horas = len(linhas) / 60

    def pouca(x):
        disp_pct = 100 - x[1]
        return disp_pct < R2_DISP_PCT and total_gb * disp_pct / 100 < R2_DISP_GB
    if horas < R2_COBERTURA_H:          # pouco histórico: nenhuma conclusão, nem parcial
        return [_nao("R2b", "ram", _historico_insuficiente(horas))]
    eps = _episodios(linhas, pouca)
    if not eps:
        return [Resultado("R2b", "ram", NADA, "Memória disponível suficiente", evidencias=[
            _ev(f"{_num(horas)} h observadas; menor disponível: "
                f"{_num(total_gb * (100 - max(x[3] for x in linhas)) / 100)} GB")])]
    sessoes, dias = _recorrencia(eps, linhas)
    evid = [_ev("Pouca memória disponível: " + _desc_ep(
                eps, lambda e: f"{_num(total_gb * (100 - max(x[3] for x in e)) / 100)} GB livres"), MEDIDO),
            _ev(f"Limite: disponível < {_num(R2_DISP_PCT, 0)}% da RAM E < {_num(R2_DISP_GB, 0)} GB (o cache "
                "reaproveitável conta como disponível)", HEURISTICA)]
    if ruins:
        evid.append(_ev(f"{ruins} minuto(s) com dados incoerentes foram descartados"))
    retrato = {"episodios": len(eps), "sessoes": len(sessoes)}
    if len(sessoes) < R2_SESSOES or len(dias) < R2_DIAS:
        return [Resultado("R2b", "ram", OBSERVANDO, "Pouca memória disponível (observando)", evidencias=evid,
                          retrato=retrato, motivo=f"ainda não é uma conclusão: visto em {len(sessoes)} sessão(ões) e "
                                                  f"{len(dias)} dia(s); precisa de {R2_SESSOES} sessões em {R2_DIAS} dias")]
    # Evidência complementar: o Windows teve de buscar dados no disco ALÉM do normal deste PC?
    # Paginação sozinha NUNCA dispara a regra (antivírus/indexação também leem páginas).
    pag, _r = _linhas_validas(f.metricas.get("ram.paginas_entrada"), maximo=1e9)
    nos_eps = {x[0] for e in eps for x in e}
    dentro = [x[1] for x in pag if x[0] in nos_eps]
    fora = [x[1] for x in pag if x[0] not in nos_eps]
    base = dict(resumo="A memória disponível ficou muito baixa várias vezes.", evidencias=evid, retrato=retrato,
                alternativa="Um programa pesado usado só nesses momentos (não o uso normal); antivírus e indexação "
                            "também leem páginas do disco.",
                acao="Veja na aba Memória RAM quem mais usa memória. Se for o seu uso normal, mais RAM ajudaria.",
                risco="Nenhum: nada é alterado.")
    if not dentro or not fora:
        return [Resultado("R2b", "ram", ACHADO, "Pode estar faltando RAM física", nivel=HIPOTESE, tipo=PROBLEMA,
                          gravidade=45, nao_sabemos="Sem a medição de leitura de páginas do disco nesses momentos, "
                                                    "não dá para confirmar que isso prejudicou o desempenho.", **base)]
    ep_med, linha_base = statistics.median(dentro), statistics.median(fora)
    elevado = ep_med >= max(R2_PAGINACAO_X * linha_base, R2_PAGINACAO_MIN)
    evid.append(_ev(f"Leitura de páginas do disco nesses momentos: {_num(ep_med, 0)}/s (normal deste PC: "
                    f"{_num(linha_base, 0)}/s)", MEDIDO))
    evid.append(_ev(f"Critério complementar: ≥ {_num(R2_PAGINACAO_X, 0)}× o normal deste PC e ≥ "
                    f"{_num(R2_PAGINACAO_MIN, 0)}/s", HEURISTICA))
    if elevado:
        return [Resultado("R2b", "ram", ACHADO, "Falta de RAM física", nivel=CONFIRMADO, tipo=PROBLEMA, gravidade=65,
                          nao_sabemos="Não sabemos ainda quanto isso afeta jogos (Etapa 5).", **base)]
    return [Resultado("R2b", "ram", ACHADO, "Pouca memória livre, sem sinal de prejuízo", nivel=OBSERVACAO,
                      tipo=INFORMATIVO, gravidade=10, nao_sabemos="",
                      **{**base, "resumo": "A memória disponível ficou baixa, mas o Windows não precisou buscar mais "
                                           "dados no disco do que o normal: não há sinal de prejuízo.", "acao": ""})]


# ===================================================================== R7
_NOMES_BASICO = ("basic display", "vídeo básico", "video básico", "básico da microsoft")


def r7_gpu_sem_driver(f, m):
    from core.hardware import fabricante_por_pnp
    if f.inventario is None:
        return [_nao("R7", "gpus", "inventário indisponível")]
    saida = []
    for g in f.inventario.gpus:
        fab = fabricante_por_pnp(g.pnp_id or "")
        if fab not in ("NVIDIA", "AMD", "Intel") or not any(p in (g.nome or "").lower() for p in _NOMES_BASICO):
            continue
        evid = [_ev(f"Placa {fab} (código PCI do fabricante) funcionando como \"{g.nome}\"", DOCUMENTADO)]
        if _reinicio_pendente(f):
            saida.append(Resultado("R7", g.pnp_id, OBSERVANDO, f"Placa {fab} com driver genérico", evidencias=evid,
                                   motivo="há um reinício pendente: logo após instalar um driver o Windows pode usar "
                                          "o adaptador básico até reiniciar"))
            continue
        saida.append(Resultado(
            "R7", g.pnp_id, ACHADO, f"Placa de vídeo {fab} sem o driver do fabricante", nivel=CONFIRMADO,
            tipo=PROBLEMA, gravidade=70, evidencias=evid, confirmar_aberturas=2,
            resumo="O Windows está usando o driver genérico: sem aceleração completa, resolução e jogos ficam limitados.",
            acao="Instale o driver pelo site oficial do fabricante (link na aba Placa de vídeo). O app não instala drivers.",
            risco="Baixo."))
    return saida or [Resultado("R7", "gpus", NADA, "Placas de vídeo com driver do fabricante")]


# ===================================================================== R11
def r11_idade_driver(f, m):
    if f.inventario is None:
        return [_nao("R11", "gpus", "inventário indisponível")]
    saida = []
    for g in f.inventario.gpus_reais:
        obj = g.pnp_id or g.nome
        if not g.driver_data:
            saida.append(_nao("R11", obj, f"o Windows não informou a data do driver de {g.nome}"))
            continue
        if g.driver_data.startswith(DATA_GENERICA_DRIVER):
            saida.append(Resultado("R11", obj, ACHADO, f"Driver de {g.nome}: idade desconhecida", nivel=OBSERVACAO,
                                   tipo=INFORMATIVO, evidencias=[_ev(f"Data informada: {g.driver_data} — data fixa de "
                                                                     "drivers que vêm com o Windows", HEURISTICA)]))
            continue
        try:
            d = datetime.strptime(g.driver_data[:10], "%Y-%m-%d")
        except ValueError:
            saida.append(_nao("R11", obj, f"data do driver em formato inesperado: {g.driver_data}"))
            continue
        meses = max(0, int((datetime.fromtimestamp(f.agora) - d).days / 30.4))
        saida.append(Resultado(
            "R11", obj, ACHADO, f"Driver de {g.nome}: {meses} mês(es)", nivel=OBSERVACAO, tipo=INFORMATIVO,
            evidencias=[_ev(f"Versão {g.driver_versao or '?'} de {d:%d/%m/%Y}")],
            nao_sabemos="A idade sozinha não indica problema: drivers antigos e estáveis são uma escolha legítima. "
                        "Não há recomendação automática de atualizar."))
    return saida or [Resultado("R11", "gpus", NADA, "Sem placa de vídeo física para informar")]


# ===================================================================== R12
def r12_espaco_sistema(f, m):
    if f.volumes is None:
        return [_nao("R12", f.disco_sistema, "lista de unidades indisponível: " + f.indisponivel.get("volumes", "?"))]
    v = next((x for x in f.volumes if x.letra.upper() == f.disco_sistema.upper()), None)
    if v is None or not v.total:
        return [_nao("R12", f.disco_sistema, f"a unidade do sistema ({f.disco_sistema}) não foi encontrada")]
    obj = v.guid or v.letra
    chave_leitura = f"R12|{obj}"
    livre = v.livre / 2**30
    ant = m.achados.get(f"R12|{obj}")
    nivel_ant = (ant or {}).get("retrato", {}).get("nivel") if ant and ant.get("ativo") else None
    lim_m = R12_MANUT_GB + (R12_FOLGA_GB if nivel_ant in ("manutencao", "problema") else 0)   # folga de saída
    lim_p = R12_PROB_GB + (R12_FOLGA_GB if nivel_ant == "problema" else 0)
    nivel = "problema" if livre < lim_p else "manutencao" if livre < lim_m else None
    pct = v.livre / v.total * 100
    base_ev = [_ev(f"{_num(livre)} GB livres em {v.letra} ({_num(pct, 0)}% de {_num(v.total / 2**30, 0)} GB)")]
    leituras = {chave_leitura: round(livre, 2)}
    if nivel is None:
        return [Resultado("R12", obj, NADA, f"Espaço livre suficiente em {v.letra}", evidencias=base_ev,
                          leituras=leituras)]
    limiar = lim_p if nivel == "problema" else lim_m
    janela = R12_JANELA_PROB_S if nivel == "problema" else R12_JANELA_MANUT_S
    inicio = None                                  # desde quando está abaixo, sem interrupção
    for t, val in reversed(m.leituras_de(chave_leitura)):
        if val is None or val >= limiar:
            break
        inicio = t
    retrato = {"livre_gb": round(livre, 2), "nivel": nivel}
    evid = base_ev + [
        _ev(f"Limites: manutenção < {_num(R12_MANUT_GB, 0)} GB, problema < {_num(R12_PROB_GB, 0)} GB (a porcentagem "
            "não dispara o aviso; o aviso só sai {0} GB acima do limite)".format(_num(R12_FOLGA_GB, 0)), HEURISTICA),
        _ev("Com pouco espaço: a paginação automática não consegue crescer (até 3× a RAM, limitada a 1/8 do disco) "
            "e atualizações do Windows podem falhar", DOCUMENTADO)]
    if inicio is None or f.agora - inicio < janela:
        return [Resultado("R12", obj, OBSERVANDO, f"Pouco espaço em {v.letra} (confirmando)", evidencias=evid,
                          retrato=retrato, leituras=leituras,
                          motivo=f"confirma se continuar abaixo do limite por {'1 hora' if janela == 3600 else '1 dia'} "
                                 "(descarta downloads e instalações temporárias)")]
    nominal = R12_PROB_GB if nivel == "problema" else R12_MANUT_GB
    evid.append(_ev(f"Abaixo de {_num(nominal, 0)} GB desde {_data(inicio)}"))
    return [Resultado(
        "R12", obj, ACHADO, f"Pouco espaço livre na unidade do sistema ({v.letra})", nivel=CONFIRMADO,
        tipo=PROBLEMA if nivel == "problema" else MANUTENCAO, gravidade=55 if nivel == "problema" else 35,
        evidencias=evid, retrato=retrato, leituras=leituras,
        resumo=f"Restam {_num(livre)} GB em {v.letra}.",
        acao="Na aba Limpeza, veja quanto cada categoria liberaria (a limpeza não tem desfazer). Mover arquivos "
             "grandes para outro disco também resolve.",
        risco="Nenhum: nada é alterado automaticamente.")]


def _r12_relevante(antes, agora):
    if not antes or not agora:
        return False, ""
    if agora.get("livre_gb", 1e9) < 0.5 * antes.get("livre_gb", 0):
        return True, f"o espaço livre caiu de {_num(antes['livre_gb'])} GB para {_num(agora['livre_gb'])} GB"
    if antes.get("nivel") == "manutencao" and agora.get("nivel") == "problema":
        return True, "passou de manutenção para problema (menos de 10 GB livres)"
    return False, ""


# ===================================================================== R13
_ESTADO_SAUDE = {"Healthy": "Saudável (informado pelo Windows)", "Warning": "Aviso (informado pelo Windows)",
                 "Unhealthy": "Não saudável (informado pelo Windows)"}


def r13_saude_disco(f, m):
    if f.discos is None:
        return [_nao("R13", "discos", "não foi possível ler a saúde dos discos: " + f.indisponivel.get("discos", "?"))]
    saida = []
    for d in f.discos:
        obj = d.id_unico or d.serial or f"disco{d.numero}"
        nome = d.nome or f"Disco {d.numero}"
        saude = d.saude if d.saude in _ESTADO_SAUDE else None
        ops = [o.lower() for o in d.status_operacional or []]
        sinais = []                                # (gravidade, nivel, origem, texto)
        if saude == "Unhealthy":
            sinais.append((100, CONFIRMADO, DISPOSITIVO, "o Windows classifica o disco como NÃO SAUDÁVEL"))
        if any("predictive failure" in o for o in ops):
            sinais.append((100, CONFIRMADO, DISPOSITIVO, "o disco informa FALHA PREVISTA (alerta do próprio disco)"))
        if saude == "Warning":
            sinais.append((80, CONFIRMADO, DISPOSITIVO, "o Windows classifica a saúde do disco como AVISO"))
        if d.desgaste_pct is not None:
            if d.desgaste_pct >= R13_DESGASTE_LIMITE:
                sinais.append((90, CONFIRMADO, CONTADORES, f"contador de desgaste em {d.desgaste_pct}% (100% = limite "
                                                           "estimado de vida útil atingido, definição da Microsoft)"))
            elif d.desgaste_pct >= R13_DESGASTE_ATENCAO:
                sinais.append((60, HIPOTESE, CONTADORES, f"contador de desgaste em {d.desgaste_pct}% (o limite "
                                                         "estimado é 100%)"))
        leituras = {}
        erros = None
        if d.erros_nc_leitura is not None or d.erros_nc_escrita is not None:
            erros = (d.erros_nc_leitura or 0) + (d.erros_nc_escrita or 0)
            k = f"R13nc|{obj}"
            leituras[k] = erros
            antigas = [(t, v) for t, v in m.leituras_de(k) if f.agora - t >= R13_INTERVALO_ERROS_S]
            if antigas and erros > antigas[-1][1]:
                sinais.append((70, HIPOTESE, CONTADORES, f"erros NÃO corrigidos aumentaram de {int(antigas[-1][1])} "
                                                         f"para {erros} desde {_data(antigas[-1][0])}"))
        contadores = ("disponíveis" if d.contadores_disponiveis else (d.motivo_contadores or "indisponíveis"))
        area = {"objeto": obj, "nome": nome, "barramento": d.barramento, "midia": d.midia,
                "estado": _ESTADO_SAUDE.get(saude, "Desconhecida — o Windows não informou a saúde deste disco"),
                "saude_informada": saude, "contadores": contadores, "temperatura_c": d.temperatura_c,
                "desgaste_pct": d.desgaste_pct, "sinais": [s[3] for s in sinais]}
        if not sinais:
            if saude == "Healthy":
                saida.append(Resultado("R13", obj, NADA, f"{nome}: saudável", leituras=leituras, area_saude=area,
                                       evidencias=[_ev("Saúde informada pelo Windows: Healthy", DISPOSITIVO)]))
            else:
                motivo = "saúde desconhecida: o Windows não informou" + (
                    " (comum em discos USB e RAID)" if (d.barramento or "").upper() in ("USB", "RAID") else "")
                saida.append(Resultado("R13", obj, NAO_AVALIADO, f"{nome}: saúde desconhecida", motivo=motivo,
                                       leituras=leituras, area_saude=area))
            continue
        g, nivel, _o, _t = max(sinais)
        do_dispositivo = any(s[2] == DISPOSITIVO for s in sinais)
        area["origem"] = "alerta do dispositivo/Windows" if do_dispositivo else "indício por contadores"
        saida.append(Resultado(
            "R13", obj, ACHADO,
            f"O Windows informa que o disco {nome} pode falhar" if do_dispositivo
            else f"Indício nos contadores do disco {nome}",
            nivel=CONFIRMADO if do_dispositivo else nivel, tipo=PROBLEMA, gravidade=g,
            evidencias=[_ev(s[3], s[2]) for s in sorted(sinais, reverse=True)], area_saude=area, leituras=leituras,
            resumo=("Faça backup dos arquivos importantes deste disco. Isso não quer dizer que ele vai falhar hoje, mas "
                    "é o aviso mais importante que um disco pode dar.") if do_dispositivo else
                   ("Os contadores do disco mostram desgaste ou erros. Mantenha o backup em dia e acompanhe."),
            alternativa="" if do_dispositivo else
                        "Contadores podem refletir eventos antigos ou isolados; o próprio disco não emitiu alerta.",
            acao="Faça backup agora e planeje a troca do disco." if g >= 90 else
                 "Mantenha backup em dia; se piorar, planeje a troca do disco.",
            risco="Nenhum: nada é alterado.",
            retrato={"gravidade": g, "desgaste": d.desgaste_pct, "erros": erros},
            confirmar_aberturas=1))            # alerta de possível perda de dados: na hora
    return saida or [Resultado("R13", "discos", NAO_AVALIADO, "Saúde dos discos", motivo="nenhum disco informado")]


def _r13_relevante(antes, agora):
    if not antes or not agora:
        return False, ""
    if agora.get("gravidade", 0) > antes.get("gravidade", 0):
        return True, "a saúde do disco piorou"
    if (agora.get("desgaste") or 0) - (antes.get("desgaste") or 0) >= 5:
        return True, f"o desgaste subiu de {antes.get('desgaste')}% para {agora.get('desgaste')}%"
    if (agora.get("erros") or 0) > (antes.get("erros") or 0):
        return True, "os erros não corrigidos aumentaram"
    return False, ""


# ===================================================================== R14
def _letras_por_disco(f) -> dict:
    if f.inventario is None:
        return {}
    return {d.numero: [x.upper().rstrip(":") + ":" for x in d.letras] for d in f.inventario.discos}


def r14_trim(f, m):
    saida = []
    discos = f.discos
    if discos is None:
        return [_nao("R14", "windows", "lista de discos indisponível: " + f.indisponivel.get("discos", "?"))]
    ssds = [d for d in discos if (d.midia or "").upper() in ("SSD", "SCM") or (d.barramento or "").upper() == "NVME"]
    # a) habilitado no Windows (estado)
    if f.trim is None:
        saida.append(_nao("R14", "windows", "não foi possível ler a configuração de TRIM do Windows"))
    else:
        desligados = [fs for fs, v in f.trim.items() if v is False]
        if desligados and ssds:
            saida.append(Resultado(
                "R14", "windows", ACHADO, f"TRIM desligado no Windows ({', '.join(desligados)})", nivel=CONFIRMADO,
                tipo=MANUTENCAO, gravidade=40, confirmar_aberturas=2,
                evidencias=[_ev(f"Configuração do Windows: TRIM desabilitado para {', '.join(desligados)}", DOCUMENTADO),
                            _ev(f"{len(ssds)} SSD(s) neste PC")],
                resumo="Sem TRIM, SSDs perdem desempenho com o tempo. Não muda nada 'na hora'.",
                acao="Reativar o TRIM (é o padrão do Windows); será oferecido como ajuste reversível.",
                risco="Baixo; reversível."))
        elif all(v is None for v in f.trim.values()):
            saida.append(_nao("R14", "windows", "configuração de TRIM não informada"))
        else:
            saida.append(Resultado("R14", "windows", NADA, "TRIM habilitado no Windows",
                                   evidencias=[_ev(", ".join(f"{fs}: {'sim' if v else 'não' if v is False else '?'}"
                                                           for fs, v in f.trim.items()), DOCUMENTADO)]))
    # b) o Windows reconhece cada SSD como SSD?
    for d in discos:
        parece_ssd = (d.barramento or "").upper() == "NVME" or "ssd" in (d.nome or "").lower()
        if parece_ssd and (d.midia or "").upper() not in ("SSD", "SCM"):
            saida.append(Resultado(
                "R14", f"midia|{d.id_unico or d.serial or d.numero}", ACHADO,
                f"O Windows pode não reconhecer {d.nome} como SSD", nivel=HIPOTESE, tipo=MANUTENCAO, gravidade=25,
                confirmar_aberturas=2,
                evidencias=[_ev(f"Tipo informado pelo Windows: {d.midia or 'não especificado'} · barramento "
                                f"{d.barramento or '?'} · nome \"{d.nome}\"", DOCUMENTADO)],
                alternativa="O nome pode enganar; adaptadores e controladoras RAID às vezes escondem o tipo.",
                acao="Em 'Desfragmentar e Otimizar Unidades', confira se o tipo aparece como 'Unidade de estado sólido'.",
                risco="Nenhum."))
    # c/d) o TRIM está FUNCIONANDO em cada SSD? (sem confirmação = desconhecido, nunca "desativado")
    letras = _letras_por_disco(f)
    if f.otimizacao is None:
        motivo = "registro do Otimizador de unidades indisponível: " + f.indisponivel.get("otimizacao", "?")
        for d in ssds:
            for letra in letras.get(d.numero, []):
                saida.append(_nao("R14", f"retrim|{letra}", f"TRIM em {letra} desconhecido — {motivo}"))
        return saida
    evs = f.otimizacao.get("eventos") or []
    reconhece = any(e["retrim"] is not None for e in evs)
    tarefa = (f.otimizacao.get("tarefa") or "").lower()
    if tarefa == "disabled" and ssds:
        saida.append(Resultado(
            "R14", "tarefa", ACHADO, "A otimização automática de unidades está desligada", nivel=HIPOTESE,
            tipo=MANUTENCAO, gravidade=30, confirmar_aberturas=2,
            evidencias=[_ev("Tarefa agendada 'ScheduledDefrag' do Windows: desativada", DOCUMENTADO)],
            alternativa="Você pode estar rodando a otimização manualmente; nesse caso está tudo certo.",
            acao="Em 'Desfragmentar e Otimizar Unidades', ative a otimização agendada (padrão do Windows).",
            risco="Baixo; reversível."))
    for d in ssds:
        usb = (d.barramento or "").upper() == "USB"
        for letra in letras.get(d.numero, []):
            obj = f"retrim|{letra}"
            nsup = [e for e in evs if e["letra"] == letra and e["nao_suportado"]]
            ok = [e["t"] for e in evs if e["letra"] == letra and e["ok"] and e["retrim"] is True]
            if nsup:
                saida.append(Resultado(
                    "R14", obj, ACHADO, f"{letra} não aceita TRIM (informado pelo Windows)", nivel=OBSERVACAO,
                    tipo=INFORMATIVO, evidencias=[_ev("Registro do Otimizador de unidades: operação não suportada "
                                                      "(0x8900002A)", DOCUMENTADO)],
                    nao_sabemos="Comum em discos USB (o adaptador não repassa o comando); não há o que ajustar no Windows."))
            elif ok and f.agora - max(ok) <= R14_JANELA_RETRIM_S:
                saida.append(Resultado("R14", obj, NADA, f"TRIM funcionando em {letra}",
                                       evidencias=[_ev(f"Último TRIM registrado: {_data(max(ok))}", DOCUMENTADO)]))
            elif not evs or not reconhece:
                saida.append(_nao("R14", obj, f"TRIM em {letra} desconhecido — não há registros do otimizador ou "
                                              "o idioma deste Windows não é reconhecido"))
            else:
                saida.append(_nao("R14", obj, f"TRIM em {letra} desconhecido — nenhum registro nos últimos 30 dias "
                                              "(o PC pode não ter ficado ligado no horário da manutenção)"
                                              + ("; discos USB muitas vezes não aceitam TRIM" if usb else "")))
    return saida


# ===================================================================== R19
def r19_reinicio(f, m):
    if f.pendentes_app is None and f.reinicio_windows is None:
        return [_nao("R19", "sistema", "não foi possível ler os ajustes pendentes nem o estado do Windows Update")]
    evid, nivel = [], CONFIRMADO
    if f.pendentes_app:
        evid.append(_ev(f"{len(f.pendentes_app)} ajuste(s) do app aguardando reinício: "
                        + ", ".join(map(str, f.pendentes_app[:5])), MEDIDO))
    rw = f.reinicio_windows or {}
    if rw.get("wu") or rw.get("cbs"):
        fonte = " e ".join(x for x, ok in (("Windows Update", rw.get("wu")), ("manutenção de componentes", rw.get("cbs")))
                           if ok)
        texto = f"{fonte} indica reinício pendente" + (f" desde {_data(rw['desde'])}" if rw.get("desde") else "")
        evid.append(_ev(texto, DOCUMENTADO))
        if rw.get("desde") and f.segundos_ligado and rw["desde"] < f.agora - f.segundos_ligado and not f.pendentes_app:
            nivel = HIPOTESE
            evid.append(_ev("Esse aviso é anterior ao último reinício: pode ser um aviso preso do Windows", HEURISTICA))
    faltou = [n for n, v in (("ajustes do app", f.pendentes_app), ("Windows Update", f.reinicio_windows)) if v is None]
    if not evid:
        return [Resultado("R19", "sistema", NADA, "Nenhum reinício pendente",
                          evidencias=[_ev(f"Não foi possível ler: {', '.join(faltou)}")] if faltou else [])]
    return [Resultado(
        "R19", "sistema", ACHADO, "Reinício pendente", nivel=nivel, tipo=INFORMATIVO, gravidade=20, evidencias=evid,
        resumo="O efeito do que foi aplicado/instalado só vale depois de reiniciar.",
        acao="Reinicie quando for conveniente.", risco="Nenhum.",
        alternativa="O Windows às vezes mantém o aviso mesmo após reiniciar." if nivel == HIPOTESE else "",
        nao_sabemos=f"Não foi possível ler: {', '.join(faltou)}." if faltou else "")]


# ===================================================================== R20
def r20_energia(f, m):
    if f.energia is None:
        return [_nao("R20", "energia", "plano de energia indisponível: " + f.indisponivel.get("energia", "?"))]
    if f.tem_bateria is None:
        return [_nao("R20", "energia", "não foi possível saber se há bateria")]
    if f.tem_bateria:
        return [Resultado("R20", "energia", NADA, "Modo de energia: escolha pessoal",
                          evidencias=[_ev("Há bateria (notebook ou no-break USB): o modo de energia é uma escolha "
                                          "pessoal, não um problema")])]
    economia = []
    if f.energia.get("plano") == PLANO_ECONOMIA:
        economia.append(f"plano \"{f.energia.get('plano_nome') or 'Economia de energia'}\"")
    if f.energia.get("modo_ac") == MODO_MELHOR_EFICIENCIA:
        economia.append("modo de energia \"Melhor eficiência energética\"")
    if not economia:
        return [Resultado("R20", "energia", NADA, "Sem modo de economia ativo",
                          evidencias=[_ev(f"Plano: {f.energia.get('plano_nome') or '?'}")])]
    return [Resultado(
        "R20", "energia", ACHADO, "Modo de economia de energia ativo neste PC de mesa", nivel=OBSERVACAO,
        tipo=PREFERENCIA, gravidade=10, confirmar_aberturas=2,
        evidencias=[_ev("Ativo: " + " e ".join(economia), DOCUMENTADO), _ev("Sem bateria detectada (PC de mesa)")],
        resumo="Se foi intencional, está tudo certo. Esse modo limita a atividade para economizar energia.",
        acao="Se não foi intencional: plano Equilibrado (aba Otimização Segura) ou Configurações > Sistema > "
             "Energia > Modo de energia.",
        risco="Baixo; reversível.",
        nao_sabemos="Não medimos se isso afeta o seu desempenho; nenhum ganho é prometido.",
        ajuste="plano_equilibrado" if f.energia.get("plano") == PLANO_ECONOMIA else None)]


# ===================================================================== registro
def _padrao_relevante(antes, agora):
    """Regras de ESTADO: só voltam se o problema tinha sido resolvido e reapareceu (tratado no motor)."""
    return False, ""


def _r2_relevante(antes, agora):
    if not antes or not agora:
        return False, ""
    if agora.get("episodios", 0) >= 2 * max(1, antes.get("episodios", 0)) and \
            agora.get("episodios", 0) >= antes.get("episodios", 0) + 2:
        return True, f"os episódios passaram de {antes.get('episodios')} para {agora.get('episodios')}"
    return False, ""


@dataclass
class Regra:
    id: str
    nome: str
    familia: str              # "estado" ou "comportamento"
    avaliar: object
    relevante: object = _padrao_relevante
    silenciavel: bool = False


REGRAS = [
    Regra("R1", "Velocidade da memória RAM", "estado", r1_velocidade_ram),
    Regra("R2a", "Pressão de memória comprometida", "comportamento", r2a_pressao_memoria, _r2_relevante),
    Regra("R2b", "Falta de RAM física", "comportamento", r2b_falta_ram_fisica, _r2_relevante),
    Regra("R7", "Driver da placa de vídeo", "estado", r7_gpu_sem_driver),
    Regra("R11", "Idade do driver de vídeo", "estado", r11_idade_driver),
    Regra("R12", "Espaço na unidade do sistema", "comportamento", r12_espaco_sistema, _r12_relevante),
    Regra("R13", "Saúde dos discos", "estado", r13_saude_disco, _r13_relevante, silenciavel=True),
    Regra("R14", "TRIM dos SSDs", "estado", r14_trim),
    Regra("R19", "Reinício pendente", "estado", r19_reinicio),
    Regra("R20", "Modo de energia", "estado", r20_energia),
]
