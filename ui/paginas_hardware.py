"""Abas detalhadas de hardware: CPU, GPU, RAM, Armazenamento e Rede (somente leitura).

Cada aba = informações do inventário + cartões ao vivo do(s) grupo(s) do monitor +
seções próprias (coletas sob demanda, só enquanto a aba está visível) + histórico por minuto.
Nada aqui altera o sistema. O teste de rede só envia pings quando o usuário clica.
"""

import threading
import webbrowser

import customtkinter as ctk

from core import detalhes, hardware, metricas
from core.formato import formatar_bytes
from ui import tema
from ui.base import Pagina
from ui.card_tweak import caixa, texto
from ui.componentes_monitor import BarrasNucleos, CardVivo, GraficoHistorico, Tabela
from ui.pagina_monitor import MonitorVisivel

PERIODOS = {"1 h": 3600, "24 h": 86400, "7 dias": 7 * 86400}
# tamanho de cada ponto do gráfico por período (~60–240 pontos; o pico de cada ponto é o MAIOR do intervalo)
BALDES = {"1 h": 60, "24 h": 360, "7 dias": 3600}
MAX_GRAFICOS = 6


def _num(v, padrao):
    """Valor numérico de uma leitura do monitor, ou `padrao` se indisponível."""
    return v.valor if v is not None and v.disponivel and isinstance(v.valor, (int, float)) else padrao


def _sim_nao(v):
    return "—" if v is None else ("sim" if v else "não")


class PaginaHardware(MonitorVisivel, Pagina):
    grupos: tuple[str, ...] = ()          # prefixos de grupo do monitor mostrados nesta aba
    # métricas com histórico, pelo final do id (ex.: "uso" pega cpu.uso, gpu.0.uso, gpu.1.uso...).
    # Vêm das definições do monitor: outra GPU/outro disco ganha gráfico sozinho.
    historico_sufixos: tuple[str, ...] = ()

    def montar(self):
        self.iniciar_monitor()
        self.conteudo.grid_columnconfigure(0, weight=1)
        self._linha = 0
        self._cards: dict[str, CardVivo] = {}
        self._versao = -1
        self._periodo = "1 h"

        # linha 0: aviso de falha parcial (escondido quando está tudo bem)
        self._lbl_falha = texto(self.conteudo, "", 11, "normal", tema.AMBAR, tema.FUNDO, wraplength=900)
        self._lbl_falha.grid(row=0, column=0, sticky="w", padx=12, pady=(0, 4))
        self._lbl_falha.grid_remove()
        self.secao("Este equipamento").grid(row=self._prox(), column=0, sticky="w", padx=12, pady=(4, 4))
        self._info = ctk.CTkFrame(self.conteudo, fg_color=tema.PAINEL, corner_radius=12)
        self._info.grid(row=self._prox(), column=0, sticky="ew", padx=8, pady=4)
        self._lbl_info = texto(self._info, "Lendo o inventário…", 12)
        self._lbl_info.pack(fill="x", padx=16, pady=12)

        self.secao("Ao vivo").grid(row=self._prox(), column=0, sticky="w", padx=12, pady=(14, 4))
        self._grade = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        self._grade.grid(row=self._prox(), column=0, sticky="ew")
        for c in range(3):
            self._grade.grid_columnconfigure(c, weight=1, uniform="hw")

        self.montar_secoes()

        self._graficos: dict[str, GraficoHistorico] = {}
        if self.historico_sufixos:
            cab = caixa(self.conteudo, tema.FUNDO)
            cab.grid(row=self._prox(), column=0, sticky="ew", padx=12, pady=(14, 4))
            self.secao("Histórico (mínimo, média e pico)").pack(in_=cab, side="left")
            self._seg = ctk.CTkSegmentedButton(cab, values=list(PERIODOS), command=self._mudar_periodo,
                                               selected_color=tema.DESTAQUE, font=tema.fonte(11))
            self._seg.set(self._periodo)
            self._seg.pack(side="right")
            self._frame_hist = ctk.CTkFrame(self.conteudo, fg_color="transparent")
            self._frame_hist.grid(row=self._prox(), column=0, sticky="ew", padx=8, pady=4)
            self._lbl_sem_hist = texto(self._frame_hist, "Aguardando os sensores…", 11, "normal", tema.TEXTO_SEC,
                                       tema.FUNDO)
            self._lbl_sem_hist.pack(anchor="w", padx=4)

        threading.Thread(target=self._carregar_info, daemon=True).start()

    def _prox(self) -> int:
        self._linha += 1
        return self._linha

    # ------------------------------------------------------------ inventário
    def _carregar_info(self):
        try:
            inv, erro = hardware.inventario(), None
        except Exception as e:
            inv, erro = None, e
        self.app.na_ui(self._mostrar_info, inv, erro)

    def _mostrar_info(self, inv, erro):
        if erro is not None or inv is None:
            self._lbl_info.configure(text=f"Não foi possível ler o inventário: {erro}", fg=tema.AMBAR)
            return
        try:
            self.mostrar_info(inv)
        except Exception as e:
            self._lbl_info.configure(text=f"Não foi possível exibir o inventário ({type(e).__name__}: {e}). "
                                          "O monitor ao vivo continua funcionando.", fg=tema.AMBAR)
            return
        self._lbl_info.destroy()

    def mostrar_info(self, inv):
        """Subclasses: preenchem self._info com o que importa do inventário."""

    def montar_secoes(self):
        """Subclasses: seções próprias entre 'Ao vivo' e 'Histórico'."""

    # ------------------------------------------------------------ ao vivo
    def atualizar_vivo(self, valores):
        if self.monitor.versao_defs != self._versao:
            self._versao = self.monitor.versao_defs
            grupos: dict[str, list] = {}
            for d in self.monitor.definicoes():
                if any(d.grupo == g or d.grupo.startswith(g + ".") for g in self.grupos):
                    grupos.setdefault(d.grupo, []).append(d)
            largura = max(240, (self.app.area.winfo_width() - 100) // 3)
            for g, defs in grupos.items():
                if g not in self._cards:
                    self._cards[g] = CardVivo(self._grade, self.monitor.titulo_grupo(g), defs, largura)
            for i, g in enumerate(grupos):
                self._cards[g].grid(row=i // 3, column=i % 3, sticky="nsew", padx=8, pady=8)
            if not grupos:
                self._sem_vivo()
            self._criar_graficos()
        for card in self._cards.values():
            card.atualizar(valores, self.monitor)
        self.vivo_extra(valores)

    def _sem_vivo(self):
        if not getattr(self, "_aviso_sem_vivo", None):
            estados = [e for e in self.monitor.estados() if any(e.id.startswith(g.split(".")[0]) for g in self.grupos)]
            motivo = "; ".join(f"{e.nome}: {e.motivo}" for e in estados if e.motivo) or "aguardando os sensores"
            self._aviso_sem_vivo = texto(self._grade, f"Sem leitura ao vivo: {motivo}", 12, "normal", tema.TEXTO_SEC,
                                         tema.FUNDO, wraplength=900)
            self._aviso_sem_vivo.grid(row=0, column=0, columnspan=3, sticky="w", padx=8)

    def vivo_extra(self, valores):
        """Subclasses: atualizações ao vivo próprias (ex.: barras por núcleo)."""

    # ------------------------------------------------------------ histórico
    def _defs_historico(self) -> list:
        if not self.historico_sufixos:
            return []
        return [d for d in self.monitor.definicoes()
                if d.grafico and any(d.grupo == g or d.grupo.startswith(g + ".") for g in self.grupos)
                and d.id.rsplit(".", 1)[-1] in self.historico_sufixos][:MAX_GRAFICOS]

    def _criar_graficos(self):
        for d in self._defs_historico():
            if d.id in self._graficos:
                continue
            titulo = self.monitor.titulo_grupo(d.grupo)
            titulo = f"{titulo} — {d.titulo}" if titulo.lower() != d.titulo.lower() else titulo
            g = GraficoHistorico(self._frame_hist, titulo, d.unidade, d.escala_max, d.casas)
            g.pack(fill="x", pady=4)
            self._graficos[d.id] = g
            self._ultimo_extras = -1e9                 # busca o histórico do gráfico novo já
        if self._graficos and self._lbl_sem_hist.winfo_manager():
            self._lbl_sem_hist.pack_forget()

    def _mudar_periodo(self, valor):
        self._periodo = valor
        self._ultimo_extras = -1e9          # força nova coleta

    def coletar_extras(self):
        saida = {}
        ids, periodo = list(self._graficos), self._periodo
        if ids:
            try:
                saida["historico"] = {i: metricas.consultar(i, PERIODOS[periodo], balde_s=BALDES[periodo]) for i in ids}
                saida["periodo"] = periodo
            except Exception as e:
                saida["historico_erro"] = str(e)
        try:                                   # uma coleta que falha não leva junto o histórico
            saida.update(self.coletar_proprios() or {})
        except Exception as e:
            saida["proprios_erro"] = f"{type(e).__name__}: {e}"
        return saida

    def mostrar_extras(self, dados, erro):
        if erro is not None or dados is None:
            dados = {"proprios_erro": str(erro or "sem resposta")}
        falha = dados.get("proprios_erro")
        if falha:
            self._lbl_falha.configure(text=f"⚠  Parte das informações desta aba não pôde ser lida agora ({falha}). "
                                           "O resto continua funcionando; nova tentativa em instantes.")
            self._lbl_falha.grid()
        else:
            self._lbl_falha.grid_remove()
        if "historico_erro" in dados:
            for g in self._graficos.values():
                g.mensagem(f"Histórico indisponível agora: {dados['historico_erro']} (o resto da aba continua).")
        elif "historico" in dados:
            p = dados["periodo"]
            for i, linhas in dados["historico"].items():
                if i in self._graficos:
                    self._graficos[i].mostrar(linhas, PERIODOS[p], BALDES[p])
        if not falha:                          # falhou: mantém o que já estava na tela
            try:
                self.mostrar_proprios(dados)
            except Exception as e:             # dado inesperado de um fabricante/driver: avisa, não quebra a aba
                self._lbl_falha.configure(text=f"⚠  Não foi possível exibir parte das informações ({type(e).__name__}: "
                                               f"{e}). O resto da aba continua funcionando.")
                self._lbl_falha.grid()

    def coletar_proprios(self) -> dict:
        return {}

    def mostrar_proprios(self, dados):
        pass

    def bloco(self, titulo: str) -> ctk.CTkFrame:
        self.secao(titulo).grid(row=self._prox(), column=0, sticky="w", padx=12, pady=(14, 4))
        f = ctk.CTkFrame(self.conteudo, fg_color=tema.PAINEL, corner_radius=12)
        f.grid(row=self._prox(), column=0, sticky="ew", padx=8, pady=4)
        return f


# ===================================================================== CPU
class PaginaCPU(PaginaHardware):
    titulo, subtitulo = "Processador", "Uso por núcleo, clock real, temperatura e quem está consumindo — somente leitura."
    chave_pagina, grupos, intervalo_extras = "cpu", ("cpu",), 5
    historico_sufixos = ("uso", "temp")

    def mostrar_info(self, inv):
        c = inv.cpu
        linhas = [f"Modelo: {c.nome or 'não identificado'}", f"Fabricante: {c.fabricante or 'não identificado'}",
                  f"Núcleos: {c.nucleos or '?'} físicos · {c.threads or '?'} lógicos",
                  f"Clock nominal: {c.mhz_nominal} MHz" if c.mhz_nominal else "Clock nominal: não informado"]
        texto(self._info, "\n".join(linhas), 12, "normal", tema.TEXTO).pack(fill="x", padx=16, pady=12)

    def montar_secoes(self):
        f = self.bloco("Uso por núcleo lógico")
        self._barras = BarrasNucleos(f)
        self._barras.pack(fill="x", padx=12, pady=(10, 4))
        self._lbl_nucleos = texto(f, "", 11)
        self._lbl_nucleos.pack(fill="x", padx=14, pady=(0, 10))
        self._lbl_termico = texto(f, "", 11, wraplength=900)
        self._lbl_termico.pack(fill="x", padx=14, pady=(0, 10))
        f = self.bloco("Quem está usando a CPU agora (atualiza a cada 5 s)")
        self._tab = Tabela(f, ["Processo", "CPU (do total)", "RAM", "O que é", "Caminho"], [160, 90, 70, 220, 300])
        self._tab.pack(fill="x", padx=6, pady=8)
        self._clock_max = 0.0

    def vivo_extra(self, valores):
        v = valores.get("cpu.nucleos")
        if v and v.disponivel:
            self._barras.atualizar(v.valor)
            n_100 = sum(1 for u in v.valor if u >= 95)
            self._lbl_nucleos.configure(text=f"{len(v.valor)} núcleos lógicos · {n_100} acima de 95%"
                                        + (" — um programa pode estar usando só 1 núcleo (limite de desempenho dele, "
                                           "não do PC)" if n_100 == 1 and _num(valores.get('cpu.uso'), 100) < 30 else ""))
        # Indício (informativo) de limitação térmica: clock caindo com carga alta e perto do limite
        t, lim, clk, uso = (valores.get(k) for k in ("cpu.temp", "cpu.tjmax", "cpu.clock", "cpu.uso"))
        if clk and clk.disponivel:
            self._clock_max = max(self._clock_max, clk.valor)
        if t and t.disponivel and lim and lim.disponivel and clk and clk.disponivel and uso and uso.disponivel:
            perto = lim.valor - t.valor < 5
            caindo = self._clock_max and clk.valor < self._clock_max * 0.85
            if perto and caindo and uso.valor >= 70:
                txt, cor = (f"Indício de limitação térmica: {t.valor:.0f} °C (limite {lim.valor:.0f} °C) e clock "
                            f"{clk.valor:.0f} MHz, abaixo do máximo visto ({self._clock_max:.0f} MHz).", tema.AMBAR)
            else:
                txt, cor = "Nenhum indício de limitação térmica agora.", tema.TEXTO_SEC
        elif not (t and t.disponivel):
            motivo = (t.motivo if t and t.motivo else "sem leitura de temperatura")
            txt, cor = f"Limitação térmica: não avaliada (temperatura indisponível — {motivo}).", tema.TEXTO_SEC
        else:
            txt, cor = "Limitação térmica: não avaliada (limite térmico deste modelo não identificado).", tema.TEXTO_SEC
        if self._lbl_termico.cget("text") != txt:
            self._lbl_termico.configure(text=txt, fg=cor)

    def coletar_proprios(self):
        return {"processos": detalhes.processos(8, "cpu")}

    def mostrar_proprios(self, dados):
        self._tab.preencher([[p.nome, f"{p.cpu_pct_total:.1f}%", f"{p.ram_mb:.0f} MB", p.contexto or "",
                              p.caminho or "(sem acesso)"] for p in dados.get("processos", [])])


# ===================================================================== GPU
class PaginaGPU(PaginaHardware):
    titulo, subtitulo = "Placa de vídeo", "Uso, VRAM, temperatura, clock e driver de cada GPU — somente leitura."
    chave_pagina, grupos, intervalo_extras = "gpu", ("gpu",), 30
    historico_sufixos = ("uso", "temp")

    def mostrar_info(self, inv):
        if not inv.gpus:
            texto(self._info, "Nenhuma placa de vídeo encontrada pelo Windows.", 12).pack(fill="x", padx=16, pady=12)
            return
        for g in inv.gpus:
            linha = caixa(self._info)
            linha.pack(fill="x", padx=16, pady=6)
            tipo = ("adaptador virtual/remoto — ignorado no monitor" if g.virtual else
                    {True: "integrada", False: "dedicada", None: "tipo não identificado"}[g.integrada])
            vram = f" · VRAM {formatar_bytes(g.vram_bytes)}" if g.vram_bytes else ""
            driver = f"Driver {g.driver_versao or '?'}" + (f" de {g.driver_data}" if g.driver_data else "")
            texto(linha, f"{g.nome}", 13, "bold", tema.TEXTO_SEC if g.virtual else tema.TEXTO).pack(anchor="w")
            texto(linha, f"{g.fabricante or 'fabricante não identificado'} · {tipo}{vram} · {driver}", 11).pack(anchor="w")
            url = detalhes.site_driver(g.fabricante)
            if url and not g.virtual:
                l = texto(linha, "Abrir o site oficial de drivers ↗", 11, "bold", tema.CIANO, cursor="hand2")
                l.bind("<Button-1>", lambda _e, u=url: webbrowser.open(u))
                l.pack(anchor="w")
        texto(self._info, "O app não instala nem atualiza drivers: o link abre o site do fabricante.", 10).pack(
            fill="x", padx=16, pady=(0, 10))


# ===================================================================== RAM
class PaginaRAM(PaginaHardware):
    titulo, subtitulo = "Memória RAM", "Uso real x cache, memória comprometida, módulos e quem mais usa — somente leitura."
    chave_pagina, grupos, intervalo_extras = "ram", ("ram",), 10
    historico_sufixos = ("uso", "commit")

    def mostrar_info(self, inv):
        texto(self._info, f"Total: {formatar_bytes(inv.ram_total) if inv.ram_total else '?'} · "
                          f"{len(inv.ram_modulos)} módulo(s)", 12, "bold", tema.TEXTO).pack(fill="x", padx=16, pady=(12, 4))
        tab = Tabela(self._info, ["Slot", "Capacidade", "Configurado", "Nominal (Windows)", "Do modelo", "Observação"],
                     [80, 80, 90, 120, 80, 380])
        tab.pack(fill="x", padx=6, pady=(0, 10))
        analise = detalhes.analisar_modulos(inv.ram_modulos)
        tab.preencher([[a.slot or "?", f"{a.capacidade_gb:.0f} GB" if a.capacidade_gb else "?",
                        f"{a.mhz_configurado} MT/s" if a.mhz_configurado else "?",
                        f"{a.mhz_nominal} MT/s" if a.mhz_nominal else "?",
                        f"{a.mhz_do_modelo} MT/s" if a.mhz_do_modelo else "—", a.observacao or "—"] for a in analise],
                      [tema.AMBAR if a.observacao and "abaixo" in a.observacao else None for a in analise])

    def montar_secoes(self):
        f = self.bloco("Quem mais usa memória (atualiza a cada 10 s)")
        texto(f, "RAM em cache não aparece aqui: é memória que o Windows reaproveita e libera sozinho.", 10).pack(
            fill="x", padx=14, pady=(8, 0))
        self._tab = Tabela(f, ["Processo", "RAM", "O que é", "Caminho"], [180, 90, 220, 360])
        self._tab.pack(fill="x", padx=6, pady=8)

    def coletar_proprios(self):
        return {"processos": detalhes.processos(10, "memoria")}

    def mostrar_proprios(self, dados):
        self._tab.preencher([[p.nome, f"{p.ram_mb:.0f} MB", p.contexto or "", p.caminho or "(sem acesso)"]
                             for p in dados.get("processos", [])])


# ============================================================ Armazenamento
class PaginaArmazenamento(PaginaHardware):
    titulo, subtitulo = "Armazenamento", "Discos, saúde, TRIM, espaço e atividade — somente leitura."
    chave_pagina, grupos, intervalo_extras = "armazenamento", ("disco",), 30
    historico_sufixos = ("ativo",)

    def mostrar_info(self, inv):
        self._tab_discos = Tabela(self._info, ["Disco", "Tipo", "Barramento", "Tamanho", "Saúde (Windows)", "Letras"],
                                  [260, 60, 90, 90, 120, 80])
        self._tab_discos.pack(fill="x", padx=6, pady=8)
        self._tab_discos.preencher([[d.nome or "?", d.tipo or "não identificado", d.barramento or "?",
                                     formatar_bytes(d.tamanho) if d.tamanho else "?", d.saude or "?",
                                     ", ".join(x + ":" for x in d.letras) or "—"] for d in inv.discos],
                                   [None if (d.saude or "").lower() in ("healthy", "") else tema.AMBAR for d in inv.discos])
        self._discos = inv.discos

    def montar_secoes(self):
        f = self.bloco("Saúde detalhada (contadores SMART do Windows)")
        self._tab_saude = Tabela(f, ["Disco", "Temperatura", "Vida útil usada", "Horas ligado", "Erros não corrigidos",
                                     "Observação"], [200, 90, 110, 100, 120, 300])
        self._tab_saude.pack(fill="x", padx=6, pady=8)
        self._lbl_trim = texto(f, "", 11)
        self._lbl_trim.pack(fill="x", padx=14, pady=(0, 10))
        f = self.bloco("Espaço por unidade")
        self._tab_vol = Tabela(f, ["Unidade", "Sistema", "Total", "Livre", "Situação"], [70, 70, 90, 90, 300])
        self._tab_vol.pack(fill="x", padx=6, pady=8)
        self._saude_lida = False

    def coletar_proprios(self):
        d = {"volumes": detalhes.volumes()}
        if not self._saude_lida:                 # SMART e TRIM: uma vez por abertura da aba
            d["saude"], d["saude_erro"] = detalhes.saude_discos()
            d["trim"] = detalhes.trim_ativo()
        return d

    def ao_ocultar(self):
        super().ao_ocultar()
        self._saude_lida = False

    def mostrar_proprios(self, dados):
        if "saude" in dados:
            self._saude_lida = True
            nomes = {d.numero: d.nome for d in getattr(self, "_discos", [])}
            linhas = [[nomes.get(s.numero, f"Disco {s.numero}"),
                       f"{s.temperatura_c:.0f} °C" if s.temperatura_c else "—",
                       f"{s.desgaste_pct:.0f}%" if s.desgaste_pct is not None else "—",
                       f"{s.horas_ligado}" if s.horas_ligado is not None else "—",
                       f"{s.erros_leitura or 0}/{s.erros_escrita or 0}" if s.erros_leitura is not None else "—",
                       s.motivo or "ok"] for s in dados["saude"]]
            self._tab_saude.preencher(linhas or [["—", "", "", "", "", dados.get("saude_erro") or "sem dados"]])
            trim, msg = dados["trim"]
            self._lbl_trim.configure(text={True: "TRIM: ativo (o Windows avisa os SSDs sobre blocos livres — correto).",
                                           False: "TRIM: DESATIVADO — SSDs podem perder desempenho com o tempo.",
                                           None: f"TRIM: não foi possível consultar ({msg})."}[trim],
                                     fg=tema.AMBAR if trim is False else tema.TEXTO_SEC)
        linhas, cores = [], []
        for v in dados.get("volumes", []):
            pct = v.livre / v.total * 100 if v.total else 0
            linhas.append([v.letra, v.sistema_arquivos or "?", formatar_bytes(v.total), formatar_bytes(v.livre),
                           f"{pct:.0f}% livre" + (" — pouco espaço (abaixo de 10%)" if pct < 10 else "")])
            cores.append(tema.AMBAR if pct < 10 else None)
        self._tab_vol.preencher(linhas, cores)


# ===================================================================== Rede
class PaginaRede(PaginaHardware):
    titulo, subtitulo = "Rede", "Adaptadores, tráfego e teste de latência sob demanda — somente leitura, sem ajustes."
    chave_pagina, grupos, intervalo_extras = "rede", ("rede",), 30
    historico_sufixos = ("down", "up")

    def mostrar_info(self, inv):
        tab = Tabela(self._info, ["Adaptador", "Descrição", "Velocidade do link", "Conectado", "Driver"],
                     [120, 300, 120, 80, 120])
        tab.pack(fill="x", padx=6, pady=8)
        tab.preencher([[a.nome, a.descricao or "?", f"{a.velocidade_bps / 1e6:.0f} Mbit/s" if a.velocidade_bps else "?",
                        _sim_nao(a.conectado), a.driver_versao or "?"] for a in inv.rede]
                      or [["—", "nenhum adaptador físico encontrado", "", "", ""]])

    def montar_secoes(self):
        f = self.bloco("Configuração")
        self._lbl_cfg = texto(f, "Lendo…", 11, wraplength=900)
        self._lbl_cfg.pack(fill="x", padx=14, pady=10)
        f = self.bloco("Teste de latência, jitter e perda (sob demanda)")
        texto(f, "Envia 20 pings ao seu roteador (gateway) e 20 ao servidor público 1.1.1.1. Só mede; nada é "
                 "alterado. Leva cerca de 20 s.", 11, wraplength=900).pack(fill="x", padx=14, pady=(10, 4))
        self._btn_teste = ctk.CTkButton(f, text="Testar agora", width=140, height=32, corner_radius=8,
                                        font=tema.fonte(12, "bold"), fg_color=tema.DESTAQUE,
                                        hover_color=tema.DESTAQUE_HOVER, command=self._testar)
        self._btn_teste.pack(anchor="w", padx=14, pady=4)
        self._tab_ping = Tabela(f, ["Destino", "Recebidos", "Perda", "Latência média", "Jitter", "Leitura"],
                                [160, 80, 70, 110, 80, 360])
        self._tab_ping.pack(fill="x", padx=6, pady=(4, 10))
        self._gateways = []

    def coletar_proprios(self):
        return {"cfg": detalhes.config_rede()}

    def mostrar_proprios(self, dados):
        cfg = dados.get("cfg")
        if cfg is None:
            return
        if cfg.erro:
            self._lbl_cfg.configure(text=f"Não foi possível ler a configuração: {cfg.erro}", fg=tema.AMBAR)
            return
        self._gateways = cfg.gateways
        self._lbl_cfg.configure(text=f"Gateway (roteador): {', '.join(cfg.gateways) or 'nenhum'} · "
                                     f"DNS: {', '.join(cfg.dns) or 'nenhum'}", fg=tema.TEXTO_SEC)

    def _testar(self):
        self._btn_teste.configure(state="disabled", text="Testando…")
        destinos = (self._gateways[:1] or []) + ["1.1.1.1"]
        threading.Thread(target=self._rodar_teste, args=(destinos,), daemon=True).start()

    def _rodar_teste(self, destinos):
        """Destinos em paralelo (~20 s no total); uma falha vira linha de erro, nunca trava o botão."""
        from concurrent.futures import ThreadPoolExecutor

        def um(d):
            try:
                return detalhes.testar_latencia(d, 20)
            except Exception as e:
                return detalhes.ResultadoPing(d, 20, 0, [], f"falhou: {e}"[:160])

        with ThreadPoolExecutor(len(destinos)) as ex:
            resultados = list(ex.map(um, destinos))
        self.app.na_ui(self._mostrar_teste, resultados)

    def _mostrar_teste(self, resultados):
        self._btn_teste.configure(state="normal", text="Testar de novo")
        linhas, cores = [], []
        for r in resultados:
            if r.erro:
                linhas.append([r.destino, "—", "—", "—", "—", r.erro])
                cores.append(tema.AMBAR)
                continue
            obs = []
            if r.perda_pct > 1:
                obs.append(f"perda de {r.perda_pct:.0f}% — pode causar travadas em jogos/chamadas")
            if r.jitter_ms is not None and r.jitter_ms > 30:
                obs.append("jitter alto — a latência está oscilando")
            linhas.append([r.destino, f"{r.recebidos}/{r.enviados}", f"{r.perda_pct:.0f}%",
                           f"{r.media_ms:.0f} ms" if r.media_ms is not None else "—",
                           f"{r.jitter_ms:.1f} ms" if r.jitter_ms is not None else "—",
                           "; ".join(obs) or "normal"])
            cores.append(tema.AMBAR if obs else None)
        self._tab_ping.preencher(linhas, cores)
