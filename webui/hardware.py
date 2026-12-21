"""Dados das abas de Hardware para a interface nova (somente leitura; mesmas leituras e textos da clássica).

O monitor só lê enquanto alguma aba o assina: a tela chama hw_vivo 1x/s enquanto está visível e hw_parar ao
sair ou ao minimizar (igual à clássica)."""

import threading
import time

from core import alertas, detalhes, diagnostico, hardware, metricas
from core.formato import formatar_bytes
from core.monitor import categoria, monitor_padrao

ABAS = {   # aba: (grupos do monitor, sufixos com histórico, intervalo das coletas próprias em s)
    "visao": ((), (), 5),
    "cpu": (("cpu",), ("uso", "temp"), 5),
    "gpu": (("gpu",), ("uso", "temp"), 30),
    "ram": (("ram",), ("uso", "commit"), 10),
    "armazenamento": (("disco",), ("ativo",), 30),
    "rede": (("rede",), ("down", "up"), 30),
}
PERIODOS = {"1 h": 3600, "24 h": 86400, "7 dias": 7 * 86400}
BALDES = {"1 h": 60, "24 h": 360, "7 dias": 3600}
MAX_GRAFICOS = 6
PREFIXO = {"indisponivel": "indisponível", "suspenso": "suspenso", "erro": "erro", "sem_leitura": "sem leitura"}
COR_SIT = {"indisponivel": "fraco", "suspenso": "aviso", "erro": "perigo", "sem_leitura": "fraco"}
NOME_STATUS = {"ativa": "ATIVO", "lenta": "ATIVO (intervalo aumentado por custo)", "erro": "ERRO", "suspensa": "SUSPENSO",
               "indisponivel": "INDISPONÍVEL", "erro_preparo": "ERRO AO INICIAR", "aguardando": "aguardando"}
COR_STATUS = {"ativa": "ok", "lenta": "info", "erro": "perigo", "suspensa": "aviso", "indisponivel": "fraco",
              "erro_preparo": "perigo", "aguardando": "fraco"}


def _fmt(v, d) -> str:
    if isinstance(v, float):
        return f"{v:.{d.casas}f}".replace(".", ",")
    return str(v)


def _num(v, padrao):
    return v.valor if v is not None and v.disponivel and isinstance(v.valor, (int, float)) else padrao


def _do_grupo(d, grupos) -> bool:
    return not grupos or any(d.grupo == g or d.grupo.startswith(g + ".") for g in grupos)


class Hardware:
    def __init__(self):
        self._m = None
        self._clock_max = 0.0
        self._saude_lida = False
        self._avaliador = None
        self._gateways = []

    @property
    def m(self):
        if self._m is None:
            self._m = monitor_padrao()
        return self._m

    # ------------------------------------------------------------------ ao vivo
    def vivo(self, aba: str) -> dict:
        grupos, _suf, _int = ABAS[aba]
        m = self.m
        m.assinar("web_" + aba)
        valores = m.valores()
        por_grupo: dict[str, list] = {}
        for d in m.definicoes():
            if _do_grupo(d, grupos):
                por_grupo.setdefault(d.grupo, []).append(d)
        cards = []
        for g, defs in por_grupo.items():
            p = next((d for d in defs if d.principal), defs[0])
            graf = next((d for d in defs if d.grafico), None)
            v = valores.get(p.id)
            card = {"grupo": g, "titulo": m.titulo_grupo(g) or g.replace(".", " ").upper(), "unidade": p.unidade,
                    "rotulo": p.titulo}
            if v and v.disponivel and not isinstance(v.valor, list):
                card.update(valor=_fmt(v.valor, p), ok=True)
                if p.unidade == "%" and isinstance(v.valor, (int, float)):
                    card["pct"] = max(0.0, min(100.0, float(v.valor)))
            else:
                sit = v.situacao if v else "sem_leitura"
                card.update(valor="—", ok=False, cor=COR_SIT.get(sit, "fraco"),
                            rotulo=f"{p.titulo}: {PREFIXO.get(sit, sit)} — {v.motivo if v else '?'}")
            sec = []
            for d in defs:
                if d is p:
                    continue
                x = valores.get(d.id)
                if x is None or isinstance(x.valor, list):
                    continue
                if x.disponivel:
                    sec.append({"t": d.titulo, "v": f"{_fmt(x.valor, d)} {d.unidade}".rstrip(), "cor": ""})
                else:
                    sec.append({"t": d.titulo, "v": f"{PREFIXO.get(x.situacao, x.situacao)} ({x.motivo})",
                                "cor": COR_SIT.get(x.situacao, "fraco")})
            card["sec"] = sec
            if graf:
                card["serie"] = [v for _t, v in m.serie(graf.id)[-60:]]
                card["serie_titulo"] = f"últimos 60 s · {graf.titulo.lower()}"
                card["escala_max"] = graf.escala_max
            cards.append(card)
        out = {"cards": cards}
        if not cards and grupos:
            est = [e for e in m.estados() if any(e.id.startswith(g.split(".")[0]) for g in grupos)]
            out["sem_vivo"] = "; ".join(f"{e.nome}: {e.motivo}" for e in est if e.motivo) or "aguardando os sensores"
        if aba == "cpu":
            out["cpu"] = self._cpu_extra(valores)
        return out

    def _cpu_extra(self, valores) -> dict:
        out = {}
        v = valores.get("cpu.nucleos")
        if v and v.disponivel:
            n_100 = sum(1 for u in v.valor if u >= 95)
            out["nucleos"] = [round(float(u), 1) for u in v.valor]
            out["nucleos_txt"] = (f"{len(v.valor)} núcleos lógicos · {n_100} acima de 95%"
                                  + (" — um programa pode estar usando só 1 núcleo (limite de desempenho dele, não do PC)"
                                     if n_100 == 1 and _num(valores.get('cpu.uso'), 100) < 30 else ""))
        t, lim, clk, uso = (valores.get(k) for k in ("cpu.temp", "cpu.tjmax", "cpu.clock", "cpu.uso"))
        if clk and clk.disponivel:
            self._clock_max = max(self._clock_max, clk.valor)
        if t and t.disponivel and lim and lim.disponivel and clk and clk.disponivel and uso and uso.disponivel:
            perto = lim.valor - t.valor < 5
            caindo = self._clock_max and clk.valor < self._clock_max * 0.85
            if perto and caindo and uso.valor >= 70:
                out["termico"] = (f"Indício de limitação térmica: {t.valor:.0f} °C (limite {lim.valor:.0f} °C) e clock "
                                  f"{clk.valor:.0f} MHz, abaixo do máximo visto ({self._clock_max:.0f} MHz).", "aviso")
            else:
                out["termico"] = ("Nenhum indício de limitação térmica agora.", "")
        elif not (t and t.disponivel):
            motivo = t.motivo if t and t.motivo else "sem leitura de temperatura"
            out["termico"] = (f"Limitação térmica: não avaliada (temperatura indisponível — {motivo}).", "")
        else:
            out["termico"] = ("Limitação térmica: não avaliada (limite térmico deste modelo não identificado).", "")
        return out

    def parar(self, aba: str) -> None:
        if self._m is not None:
            self._m.cancelar("web_" + aba)
        if aba == "armazenamento":
            self._saude_lida = False

    def parar_todas(self) -> None:
        for a in ABAS:
            self.parar(a)

    # ------------------------------------------------------------------ inventário
    def info(self, aba: str) -> dict:
        try:
            inv = hardware.inventario()
        except Exception as e:
            return {"erro": f"Não foi possível ler o inventário: {e}"}
        try:
            return self._info(aba, inv)
        except Exception as e:
            return {"erro": f"Não foi possível exibir o inventário ({type(e).__name__}: {e}). O monitor ao vivo "
                            "continua funcionando."}

    def _info(self, aba, inv) -> dict:
        if aba == "cpu":
            c = inv.cpu
            return {"chips": [["Modelo", c.nome or "não identificado"], ["Fabricante", c.fabricante or "não identificado"],
                              ["Núcleos", f"{c.nucleos or '?'} físicos · {c.threads or '?'} lógicos"],
                              ["Clock nominal", f"{c.mhz_nominal} MHz" if c.mhz_nominal else "não informado"]]}
        if aba == "gpu":
            if not inv.gpus:
                return {"texto": "Nenhuma placa de vídeo encontrada pelo Windows."}
            itens = []
            for g in inv.gpus:
                tipo = ("adaptador virtual/remoto — ignorado no monitor" if g.virtual else
                        {True: "integrada", False: "dedicada", None: "tipo não identificado"}[g.integrada])
                vram = f" · VRAM {formatar_bytes(g.vram_bytes)}" if g.vram_bytes else ""
                driver = f"Driver {g.driver_versao or '?'}" + (f" de {g.driver_data}" if g.driver_data else "")
                url = detalhes.site_driver(g.fabricante)
                itens.append({"nome": g.nome, "sub": f"{g.fabricante or 'fabricante não identificado'} · {tipo}{vram} · {driver}",
                              "virtual": bool(g.virtual), "url": url if url and not g.virtual else None})
            return {"gpus": itens, "nota": "O app não instala nem atualiza drivers: o link abre o site do fabricante."}
        if aba == "ram":
            analise = detalhes.analisar_modulos(inv.ram_modulos)
            return {"titulo": f"Total: {formatar_bytes(inv.ram_total) if inv.ram_total else '?'} · {len(inv.ram_modulos)} módulo(s)",
                    "tabela": {"colunas": ["Slot", "Capacidade", "Configurado", "Nominal (Windows)", "Do modelo", "Observação"],
                               "linhas": [[a.slot or "?", f"{a.capacidade_gb:.0f} GB" if a.capacidade_gb else "?",
                                           f"{a.mhz_configurado} MT/s" if a.mhz_configurado else "?",
                                           f"{a.mhz_nominal} MT/s" if a.mhz_nominal else "?",
                                           f"{a.mhz_do_modelo} MT/s" if a.mhz_do_modelo else "—", a.observacao or "—"]
                                          for a in analise],
                               "cores": ["aviso" if a.observacao and "abaixo" in a.observacao else "" for a in analise]}}
        if aba == "armazenamento":
            self._discos = inv.discos
            return {"tabela": {"colunas": ["Disco", "Tipo", "Barramento", "Tamanho", "Saúde (Windows)", "Letras"],
                               "linhas": [[d.nome or "?", d.tipo or "não identificado", d.barramento or "?",
                                           formatar_bytes(d.tamanho) if d.tamanho else "?", d.saude or "?",
                                           ", ".join(x + ":" for x in d.letras) or "—"] for d in inv.discos],
                               "cores": ["" if (d.saude or "").lower() in ("healthy", "") else "aviso" for d in inv.discos]}}
        if aba == "rede":
            return {"tabela": {"colunas": ["Adaptador", "Descrição", "Velocidade do link", "Conectado", "Driver"],
                               "linhas": [[a.nome, a.descricao or "?",
                                           f"{a.velocidade_bps / 1e6:.0f} Mbit/s" if a.velocidade_bps else "?",
                                           "—" if a.conectado is None else ("sim" if a.conectado else "não"),
                                           a.driver_versao or "?"] for a in inv.rede]
                               or [["—", "nenhum adaptador físico encontrado", "", "", ""]]}}
        return {}

    # ------------------------------------------------------------------ coletas (histórico + próprias)
    def extras(self, aba: str, periodo: str) -> dict:
        grupos, sufixos, _int = ABAS[aba]
        out = {}
        if sufixos:
            defs = [d for d in self.m.definicoes() if d.grafico and _do_grupo(d, grupos)
                    and d.id.rsplit(".", 1)[-1] in sufixos][:MAX_GRAFICOS]
            try:
                hist = []
                for d in defs:
                    titulo = self.m.titulo_grupo(d.grupo)
                    titulo = f"{titulo} — {d.titulo}" if titulo.lower() != d.titulo.lower() else titulo
                    pontos = metricas.consultar(d.id, PERIODOS[periodo], balde_s=BALDES[periodo])
                    hist.append({"id": d.id, "titulo": titulo, "unidade": d.unidade, "escala_max": d.escala_max,
                                 "casas": d.casas, "pontos": [list(p) for p in pontos],
                                 "rodape": self._rodape(pontos, d, PERIODOS[periodo], BALDES[periodo])})
                out["historico"] = hist
            except Exception as e:
                out["historico_erro"] = str(e)
        try:
            out.update(self._proprios(aba) or {})
        except Exception as e:
            out["falha"] = f"{type(e).__name__}: {e}"
        return out

    @staticmethod
    def _rodape(linhas, d, periodo_s, balde_s) -> str:
        if not linhas:
            return ("Ainda sem dados neste período: o histórico é gravado por minuto enquanto o Painel ou uma aba de "
                    "hardware está aberta.")
        fmt = lambda v: f"{v:.{d.casas}f}".replace(".", ",") + (f" {d.unidade}" if d.unidade else "")  # noqa: E731
        n = len(linhas)
        media = sum(m for _t, m, _mi, _ma in linhas) / n
        t_pico, _m, _mi, pico = max(linhas, key=lambda x: x[3])
        cobertura = min(100.0, n * balde_s / periodo_s * 100)
        return (f"Média do período {fmt(media)} · maior pico {fmt(pico)} em "
                f"{time.strftime('%d/%m %H:%M', time.localtime(t_pico))} · dados em {cobertura:.0f}% do período "
                "(só grava com o monitor aberto; trechos vazios = app fechado).")

    def _proprios(self, aba) -> dict:
        if aba == "cpu":
            ps = detalhes.processos(8, "cpu")
            return {"tabelas": {"proc": {"colunas": ["Processo", "CPU (do total)", "RAM", "O que é", "Caminho"],
                                         "linhas": [[p.nome, f"{p.cpu_pct_total:.1f}%", f"{p.ram_mb:.0f} MB", p.contexto or "",
                                                     p.caminho or "(sem acesso)"] for p in ps]}}}
        if aba == "ram":
            ps = detalhes.processos(10, "memoria")
            return {"tabelas": {"proc": {"colunas": ["Processo", "RAM", "O que é", "Caminho"],
                                         "linhas": [[p.nome, f"{p.ram_mb:.0f} MB", p.contexto or "", p.caminho or "(sem acesso)"]
                                                    for p in ps]}}}
        if aba == "armazenamento":
            out = {"tabelas": {}}
            if not self._saude_lida:
                saude, erro = detalhes.saude_discos()
                trim, msg = detalhes.trim_ativo()
                self._saude_lida = True
                nomes = {d.numero: d.nome for d in getattr(self, "_discos", [])}
                linhas = [[nomes.get(s.numero, f"Disco {s.numero}"),
                           f"{s.temperatura_c:.0f} °C" if s.temperatura_c else "—",
                           f"{s.desgaste_pct:.0f}%" if s.desgaste_pct is not None else "—",
                           f"{s.horas_ligado}" if s.horas_ligado is not None else "—",
                           f"{s.erros_leitura or 0}/{s.erros_escrita or 0}" if s.erros_leitura is not None else "—",
                           s.motivo or "ok"] for s in saude]
                out["tabelas"]["saude"] = {"colunas": ["Disco", "Temperatura", "Vida útil usada", "Horas ligado",
                                                       "Erros não corrigidos", "Observação"],
                                           "linhas": linhas or [["—", "", "", "", "", erro or "sem dados"]]}
                out["trim"] = [{True: "TRIM: ativo (o Windows avisa os SSDs sobre blocos livres — correto).",
                                False: "TRIM: DESATIVADO — SSDs podem perder desempenho com o tempo.",
                                None: f"TRIM: não foi possível consultar ({msg})."}[trim], "aviso" if trim is False else ""]
            out["volumes"] = []
            for v in detalhes.volumes():
                pct = v.livre / v.total * 100 if v.total else 0
                out["volumes"].append({"letra": v.letra, "fs": v.sistema_arquivos or "?", "total": formatar_bytes(v.total),
                                       "livre": formatar_bytes(v.livre), "usado_pct": 100 - pct,
                                       "situacao": f"{pct:.0f}% livre" + (" — pouco espaço (abaixo de 10%)" if pct < 10 else ""),
                                       "cor": "aviso" if pct < 10 else ""})
            return out
        if aba == "rede":
            cfg = detalhes.config_rede()
            if cfg.erro:
                return {"cfg": [f"Não foi possível ler a configuração: {cfg.erro}", "aviso"]}
            self._gateways = cfg.gateways
            return {"cfg": [f"Gateway (roteador): {', '.join(cfg.gateways) or 'nenhum'} · DNS: {', '.join(cfg.dns) or 'nenhum'}", ""]}
        if aba == "visao":
            if self._avaliador is None:
                self._avaliador = alertas.Avaliador(self.m)
            lista = self._avaliador.avaliar()
            sensores = []
            for e in self.m.estados():
                info = f"intervalo {e.intervalo:g} s · custo médio {e.custo_medio_ms:.1f} ms · {e.leituras} leituras"
                if e.falhas:
                    info += f" · {e.falhas} falha(s)"
                if e.status == "suspensa":
                    info += f" · volta a tentar em {max(0, e.suspensa_ate - time.monotonic()):.0f} s"
                cat = categoria(e.status)
                cor = {"indisponivel": "fraco", "suspenso": "aviso", "erro": "perigo"}.get(cat, COR_STATUS.get(e.status, "fraco"))
                sensores.append({"nome": e.nome, "status": NOME_STATUS.get(e.status, e.status), "info": info,
                                 "motivo": e.motivo, "cor": cor})
            return {"avisos": [{"nivel": a.nivel, "titulo": a.titulo, "detalhe": a.detalhe} for a in lista],
                    "sensores": sensores}
        return {}

    def sistema(self) -> dict:
        """Seção 'Sistema' da Visão geral (diagnostico.coletar, só leitura)."""
        d = diagnostico.coletar()
        conv = lambda i: {"chave": i.chave, "titulo": i.titulo, "valor": i.valor, "detalhe": i.detalhe,  # noqa: E731
                          "nivel": i.nivel, "progresso": i.progresso}
        return {"sistema": [conv(i) for i in d.sistema], "discos": [conv(i) for i in d.discos],
                "hora": time.strftime("%H:%M:%S")}

    @staticmethod
    def uptime() -> str:
        return diagnostico.formatar_tempo(diagnostico.segundos_ligado())

    def testar_rede(self, emitir) -> None:
        destinos = (self._gateways[:1] or []) + ["1.1.1.1"]

        def trabalho():
            from concurrent.futures import ThreadPoolExecutor

            def um(d):
                try:
                    return detalhes.testar_latencia(d, 20)
                except Exception as e:
                    return detalhes.ResultadoPing(d, 20, 0, [], f"falhou: {e}"[:160])
            with ThreadPoolExecutor(len(destinos)) as ex:
                res = list(ex.map(um, destinos))
            linhas, cores = [], []
            for r in res:
                if r.erro:
                    linhas.append([r.destino, "—", "—", "—", "—", r.erro])
                    cores.append("aviso")
                    continue
                obs = []
                if r.perda_pct > 1:
                    obs.append(f"perda de {r.perda_pct:.0f}% — pode causar travadas em jogos/chamadas")
                if r.jitter_ms is not None and r.jitter_ms > 30:
                    obs.append("jitter alto — a latência está oscilando")
                linhas.append([r.destino, f"{r.recebidos}/{r.enviados}", f"{r.perda_pct:.0f}%",
                               f"{r.media_ms:.0f} ms" if r.media_ms is not None else "—",
                               f"{r.jitter_ms:.1f} ms" if r.jitter_ms is not None else "—", "; ".join(obs) or "normal"])
                cores.append("aviso" if obs else "")
            emitir("rede_teste", colunas=["Destino", "Recebidos", "Perda", "Latência média", "Jitter", "Leitura"],
                   linhas=linhas, cores=cores)
        threading.Thread(target=trabalho, daemon=True).start()
