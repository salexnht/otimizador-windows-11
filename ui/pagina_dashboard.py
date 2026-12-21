"""Dashboard (Painel): saudação, anel com o botão Otimizar, atividade recente e 4 cartões de resumo;
abaixo, o monitor em tempo real + avisos informativos + estado dos sensores + sistema.

O resumo (espaço para liberar, ajustes pendentes, inicialização) é lido UMA vez numa thread ao abrir
(~0,3 s de trabalho) e de novo só quando você volta à aba depois de 60 s; a memória vem do mesmo ciclo
do monitor (psutil, microssegundos).

Os cartões são montados a partir das definições das fontes (core.monitor.DefMetrica):
uma fonte nova registrada no monitor aparece aqui sozinha, sem mudar esta tela.
Leveza: ver ui/pagina_monitor.py (só lê enquanto visível; avisos numa thread a cada 5 s).
"""

import os
import shutil
import threading
import time
import tkinter as tk
from datetime import datetime

import customtkinter as ctk

from core import alertas, hardware
from core.monitor import categoria
from ui import tema, visual
from ui.base import Pagina
from core.formato import formatar_bytes
from ui.card_tweak import caixa, selo, texto
from ui.componentes_monitor import CardVivo
from ui.pagina_diagnostico import COLUNAS, PaginaDiagnostico
from ui.pagina_monitor import MonitorVisivel

COR_STATUS = {"ativa": tema.VERDE, "lenta": tema.CIANO, "erro": tema.VERMELHO, "suspensa": tema.AMBAR,
              "indisponivel": tema.TEXTO_SEC, "erro_preparo": tema.VERMELHO, "aguardando": tema.TEXTO_SEC}
NOME_STATUS = {"ativa": "ATIVO", "lenta": "ATIVO (intervalo aumentado por custo)", "erro": "ERRO",
               "suspensa": "SUSPENSO", "indisponivel": "INDISPONÍVEL", "erro_preparo": "ERRO AO INICIAR",
               "aguardando": "aguardando"}
LEGENDA = ("INDISPONÍVEL = o recurso não existe neste PC ou falta permissão (não é mais lido).  "
           "SUSPENSO = falhou várias vezes seguidas; pausa temporária, volta a tentar sozinho.  "
           "ERRO = a última leitura falhou; tenta de novo no próximo ciclo.")
_COR_CATEGORIA = {"indisponivel": COR_STATUS["indisponivel"], "suspenso": COR_STATUS["suspensa"],
                  "erro": COR_STATUS["erro"]}


def _aquecer_inventario():
    """Lê o inventário em segundo plano (cache). Uma falha aqui não pode escapar da thread:
    cada aba de hardware tenta de novo e mostra o motivo."""
    try:
        hardware.inventario()
    except Exception:
        pass


def _saudacao() -> str:
    h = datetime.now().hour
    nome = os.environ.get("USERNAME", "").strip()
    oi = "Bom dia" if 5 <= h < 12 else "Boa tarde" if 12 <= h < 18 else "Boa noite"
    return f"{oi}, {nome}" if nome else oi


def _ler_resumo() -> dict:
    """Leituras do resumo (thread). Cada parte falha sozinha, sem derrubar as outras."""
    r = {}
    try:
        from core import limpeza
        total = 0
        for a in limpeza.ALVOS:
            if a.id in ("temp_usuario", "temp_windows", "miniaturas", "lixeira"):
                try:
                    total += limpeza.medir(a).bytes_total
                except Exception:
                    pass
        r["limpeza"] = total
    except Exception:
        r["limpeza"] = None
    try:
        from core import catalogo
        estados = [t.get_estado() for _g, t in catalogo.tweaks_seguros()]
        validos = [e for e in estados if e.disponivel]
        r["ajustes"] = (sum(1 for e in validos if not e.aplicado), len(validos))
    except Exception:
        r["ajustes"] = None
    try:
        from core import inicializacao
        itens = inicializacao.listar()
        r["inicio"] = (sum(1 for i in itens if i.habilitado), len(itens))
    except Exception:
        r["inicio"] = None
    try:
        from core import historico
        r["sessoes"] = [x for x in historico.listar_sessoes(5) if x.get("ok")][:1]
    except Exception:
        r["sessoes"] = []
    try:
        from core import comparador
        r["comparador"] = comparador.situacao()
    except Exception:
        r["comparador"] = None
    try:
        d = shutil.disk_usage("C:\\")
        r["disco"] = (d.free, d.total)
    except Exception:
        r["disco"] = None
    return r


class _CartaoResumo(ctk.CTkFrame):
    def __init__(self, master, simbolo, titulo, ao_clicar):
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=18, border_width=1, border_color=tema.BORDA)
        self._ao_clicar = ao_clicar
        visual.icone(self, simbolo, tema.PAINEL).pack(pady=(20, 10))
        def lbl(t, tam, peso, cor):
            return tk.Label(self, text=t, font=tema.fonte_tk(tam, peso), fg=cor, bg=tema.PAINEL, bd=0,
                            justify="center")
        self.titulo = lbl(titulo, 13, "bold", tema.TEXTO)
        self.valor = lbl("…", 24, "bold", tema.TEXTO)
        self.sub = lbl("", 11, "normal", tema.TEXTO_SEC)
        for w in (self.titulo, self.valor, self.sub):
            w.pack(fill="x", padx=12)
        self.sub.pack_configure(pady=(2, 18))
        for w in (self, self.titulo, self.valor, self.sub):
            w.bind("<Button-1>", lambda _e: self._ao_clicar(), add="+")
        self.configure(cursor="hand2")

    def mostrar(self, valor, sub):
        if self.valor.cget("text") != valor:
            self.valor.configure(text=valor)
        if self.sub.cget("text") != sub:
            self.sub.configure(text=sub)


class PaginaDashboard(Pagina):
    """Painel: só o essencial — anel com o botão Otimizar agora (animado enquanto otimiza), atividade
    recente e 4 cartões. Sem monitor em tempo real (ele fica em Hardware > Visão geral)."""
    subtitulo = "Um clique em Otimizar agora faz tudo o que você configurou."
    REFAZER_RESUMO_S = 60

    @property
    def titulo(self):
        return _saudacao()

    def montar(self):
        for c in range(COLUNAS):
            self.conteudo.grid_columnconfigure(c, weight=1)
        self._montar_hero()

    # ------------------------------------------------------------ painel (topo)
    def _montar_hero(self):
        self._resumo_em = 0.0
        self._resumo = {}
        hero = caixa(self.conteudo, tema.FUNDO)
        hero.grid(row=0, column=0, columnspan=COLUNAS, sticky="ew", padx=8, pady=(4, 8))
        hero.grid_columnconfigure(0, weight=1)

        self._anel = visual.anel(hero, tema.FUNDO, 290)
        self._anel.grid(row=0, column=0, pady=4)
        c = int(self._anel.cget("width")) / 2
        self._anel_titulo = self._anel.create_text(c, c, text="Verificando…", fill=tema.TEXTO,
                                                   font=tema.fonte_tk(16, "bold"), width=c * 0.95, justify="center")
        self._anel_sub = self._anel.create_text(c, c, text="", fill=tema.TEXTO_SEC, anchor="n",
                                                font=tema.fonte_tk(10), width=c * 0.92, justify="center")
        self._btn_agora = ctk.CTkButton(self._anel, text="Otimizar agora", width=150, height=40, corner_radius=20,
                                         font=tema.fonte(14, "bold"), fg_color=tema.DESTAQUE,
                                         hover_color=tema.DESTAQUE_HOVER, bg_color=tema.FUNDO,
                                         command=self.otimizar_agora)
        self._janela_btn = self._anel.create_window(c, c, window=self._btn_agora)
        self._layout_anel("repouso")
        self._rodando = False
        self._mostrando_resultado = False
        links = caixa(hero, tema.FUNDO)
        links.grid(row=1, column=0, pady=(0, 4))
        cfg_lnk = self._lnk_cfg = texto(links, "⚙  Configurar o botão", 12, "bold", tema.CIANO, tema.FUNDO,
                                        cursor="hand2")
        cfg_lnk.grid(row=0, column=0, padx=10)
        cfg_lnk.bind("<Button-1>", lambda _e: self.configurar_botao())
        self._lnk_detalhes = texto(links, "☰  Ver o que foi feito", 12, "bold", tema.CIANO, tema.FUNDO, cursor="hand2")
        self._lnk_detalhes.grid(row=0, column=1, padx=10)
        self._lnk_detalhes.bind("<Button-1>", lambda _e: self.ver_detalhes())
        self._lnk_detalhes.grid_remove()
        self._mostrar_sub_anel()

        ativ = ctk.CTkFrame(hero, width=330, fg_color=tema.PAINEL, corner_radius=18, border_width=1,
                            border_color=tema.BORDA)
        ativ.grid(row=0, column=1, sticky="ne", padx=(16, 0), pady=(10, 0))
        texto(ativ, "Atividade recente", 15, "bold", tema.TEXTO).pack(fill="x", padx=18, pady=(16, 8))
        self._ativ_lista = caixa(ativ)
        self._ativ_lista.pack(fill="x", padx=14)
        ctk.CTkButton(ativ, text="Ver recomendações", height=34, corner_radius=10, font=tema.fonte(12, "bold"),
                      fg_color=tema.PAINEL_ESCURO, hover_color=tema.PAINEL_HOVER, border_width=1,
                      border_color=tema.BORDA, command=lambda: self.app.mostrar_pagina("recomendacoes")
                      ).pack(fill="x", padx=14, pady=(8, 16))

        self._cmp_card = ctk.CTkFrame(self.conteudo, fg_color=tema.PAINEL, corner_radius=18, border_width=1,
                                      border_color=tema.BORDA)
        self._cmp_card.grid(row=1, column=0, columnspan=COLUNAS, sticky="ew", padx=8, pady=(0, 6))
        self._cmp_card.grid_remove()                        # aparece depois da 1ª otimização
        cards = caixa(self.conteudo, tema.FUNDO)
        cards.grid(row=2, column=0, columnspan=COLUNAS, sticky="ew", padx=2)
        self._cartoes = {}
        for i, (k, simb, tit, aba) in enumerate((("limpeza", "♻", "Espaço para liberar", "limpeza"),
                                                 ("memoria", "▥", "Memória em uso", "ram"),
                                                 ("ajustes", "✓", "Ajustes seguros pendentes", "otimizar"),
                                                 ("inicio", "⏻", "Itens de inicialização", "segura"))):
            cards.grid_columnconfigure(i, weight=1, uniform="resumo")
            cart = _CartaoResumo(cards, simb, tit, lambda a=aba: self.app.mostrar_pagina(a))
            cart.grid(row=0, column=i, sticky="nsew", padx=6, pady=6)
            self._cartoes[k] = cart
        self._mostrar_memoria()
        if self.app.diagnostico is not None:
            self.app.diagnostico.assinar(lambda _s: self.app.na_ui(self._mostrar_atividade))
        self._mostrar_atividade()

    def _pedir_resumo(self):
        if time.monotonic() - self._resumo_em < self.REFAZER_RESUMO_S:
            return
        self._resumo_em = time.monotonic()
        threading.Thread(target=lambda: self.app.na_ui(self._mostrar_resumo, _ler_resumo()), daemon=True).start()

    def _mostrar_resumo(self, r):
        if not self.winfo_exists():
            return
        self._resumo = r
        lim = r.get("limpeza")
        self._cartoes["limpeza"].mostrar("—" if lim is None else formatar_bytes(lim),
                                         "temporários, miniaturas e Lixeira")
        aj = r.get("ajustes")
        if aj is None:
            self._cartoes["ajustes"].mostrar("—", "não foi possível ler")
        else:
            self._cartoes["ajustes"].mostrar(str(aj[0]), f"{aj[1] - aj[0]} de {aj[1]} já aplicados")
        ini = r.get("inicio")
        if ini is None:
            self._cartoes["inicio"].mostrar("—", "não foi possível ler")
        else:
            self._cartoes["inicio"].mostrar(str(ini[0]), f"abrem com o Windows ({ini[1]} no total)")
        self._estado_anel = "PC otimizado" if aj and aj[0] == 0 and not lim else "Pode otimizar"
        if not self._rodando and not self._mostrando_resultado:
            self._anel_normal()
        self._mostrar_atividade()

    def _layout_anel(self, modo):
        """Posições do centro do anel, de cima para baixo, sem nada se sobrepor:
        repouso/resultado = título · texto curto (até 2 linhas) · botão; rodando = porcentagem grande · etapa."""
        c = int(self._anel.cget("width")) / 2
        if modo == "rodando":
            self._anel.coords(self._anel_titulo, c, c - c * 0.12)
            self._anel.coords(self._anel_sub, c, c + c * 0.10)
        else:
            self._anel.coords(self._anel_titulo, c, c - c * 0.36)
            self._anel.coords(self._anel_sub, c, c - c * 0.24)
            self._anel.coords(self._janela_btn, c, c + c * 0.25)

    def _anel_normal(self):
        """Estado de repouso do centro do anel (o resultado da última otimização sai daqui)."""
        self._mostrando_resultado = False
        self._layout_anel("repouso")
        self._anel.itemconfigure(self._anel_titulo, text=getattr(self, "_estado_anel", "Pode otimizar"),
                                 fill=tema.TEXTO, font=tema.fonte_tk(16, "bold"))
        self._btn_agora.configure(text="Otimizar agora")
        self._mostrar_sub_anel()

    @staticmethod
    def _texto_resultado(r, cmp, simular) -> str:
        """Resumo curto do fim (cabe em 2 linhas dentro do anel). O detalhe fica em 'Ver o que foi feito'."""
        def plural(n, um, varios):
            return f"{n} {um if n == 1 else varios}"
        partes = []
        if r["fechados"]:
            partes.append(plural(r["fechados"], "programa fechado", "programas fechados"))
        if r["bytes"]:
            partes.append(f"{formatar_bytes(r['bytes'])} limpos")
        txt = "\n".join(partes) or ("nada foi alterado" if simular else "tudo já estava otimizado")
        ram = next((l for l in (cmp or {}).get("linhas", [])
                    if l["id"] == "ram_mb" and l["veredito"] == "melhor"), None)
        if ram:
            from core import comparador
            txt += f"\n{comparador.formatar_valor(abs(ram['diferenca']), 'MB')} de RAM a menos"
        return txt

    def _mostrar_sub_anel(self):
        from core import rotina
        cfg = rotina.carregar()
        txt = rotina.resumo(cfg) if cfg["configurado"] else "Configure uma vez o que o botão faz"
        self._anel.itemconfigure(self._anel_sub, text=txt)

    # ------------------------------------------------------------ Otimizar agora
    def configurar_botao(self, rodar_depois=False):
        from core import rotina
        if self._rodando:
            return
        cfg = rotina.carregar()

        def ler():
            try:
                abertos = rotina.programas_abertos()
            except Exception:
                abertos = []
            try:
                instalados = rotina.programas_instalados()
            except Exception:
                instalados = []
            self.app.na_ui(abrir, abertos, instalados)

        def abrir(abertos, instalados):
            from ui.dialogo_rotina import DialogoRotina
            self._lnk_cfg.configure(text="⚙  Configurar o botão")
            DialogoRotina(self, cfg, abertos, self._config_salva, instalados)
        self._lnk_cfg.configure(text="⚙  Carregando a lista de programas…")
        threading.Thread(target=ler, daemon=True).start()

    def _config_salva(self, cfg, rodar):
        if not self._mostrando_resultado:
            self._mostrar_sub_anel()
        if rodar:
            self._executar(cfg)

    def otimizar_agora(self):
        from core import rotina
        if self._rodando:
            return
        if not self._garantir_admin():
            return
        cfg = rotina.carregar()
        if not cfg["configurado"]:
            self.configurar_botao()
            return
        self._executar(cfg)

    def _garantir_admin(self) -> bool:
        """Sem administrador o Windows não deixa fechar parte dos programas nem limpar a pasta do Windows:
        oferece reabrir o app como administrador (o pedido do Windows aparece) antes de começar."""
        from core import contexto
        if self.app.admin or contexto.simular():
            return True
        from ui.dialogos import perguntar
        if not perguntar(self, "Administrador necessário",
                         "Para fechar todos os programas e limpar tudo, o Otimizador precisa rodar como "
                         "administrador.\n\nReabrir agora como administrador? O Windows vai pedir a sua "
                         "permissão; depois clique em \"Otimizar agora\" de novo.", "Reabrir como administrador",
                         "Cancelar"):
            return False
        from core.admin import relancar_como_admin
        r = relancar_como_admin()
        if r == "ok":
            self.app.after(200, self.app.destroy)
        else:
            from ui.dialogos import informar
            informar(self, "Não reaberto", "O pedido de administrador foi recusado ou falhou; nada foi feito.")
        return False

    def _executar(self, cfg):
        """Roda a rotina numa thread e anima o anel: o degradê gira, o centro mostra a porcentagem e a
        etapa; no fim, ✔ e o resumo. A animação só existe enquanto otimiza (sem custo em repouso)."""
        from core import rotina
        self._rodando = True
        self._fase = 0.0
        self._pct = 0
        self._anel.itemconfigure(self._janela_btn, state="hidden")
        self._layout_anel("rodando")
        self._anel.itemconfigure(self._anel_titulo, text="0%", fill=tema.TEXTO, font=tema.fonte_tk(34, "bold"))
        self._anel.itemconfigure(self._anel_sub, text="Começando…")
        self._lnk_detalhes.grid_remove()
        self._animar()
        em_ui = self.app.na_ui
        admin = self.app.admin

        comparar = cfg.get("comparar", True)

        def faixa(ini, fim):
            """Progresso de uma etapa encaixado num trecho do anel (antes 0–25%, otimizar 25–75%, depois 75–100%)."""
            if not comparar:
                ini, fim = 0, 100
            return lambda i, n, t: em_ui(self._progresso, ini + (fim - ini) * (i / n if n else 1), 100, t)

        def trabalho():
            from core import comparador
            antes = depois = cmp = None
            try:
                if comparar:
                    p = faixa(0, 25)
                    antes = comparador.medir(comparador.DURACAO_PADRAO_S, ler_boot=lambda: None,
                                             progresso=lambda i, n: p(i, n, f"Medindo o antes… {n - i} s "
                                                                          "(não mexa no PC)"))
                r = rotina.executar(cfg, faixa(25, 75) if comparar else faixa(0, 100), admin=admin)
                if comparar and antes:
                    p = faixa(75, 100)
                    p(0, 1, "Esperando o PC assentar…")
                    time.sleep(3)
                    depois = comparador.medir(comparador.DURACAO_PADRAO_S, ler_boot=lambda: None,
                                              progresso=lambda i, n: p(i, n, f"Medindo o depois… {n - i} s"))
                    cmp = comparador.comparar_rapido(antes, depois, r["bytes"])
                erro = None
            except Exception as e:
                r, erro = None, e
            em_ui(self._fim_executar, r, erro, cmp)
        threading.Thread(target=trabalho, daemon=True).start()

    def _animar(self):
        if not self._rodando or not self.winfo_exists():
            return
        self._fase = (self._fase + 0.015) % 1.0
        visual.girar(self._anel, self._fase)
        self.after(40, self._animar)

    def _progresso(self, i, n, txt):
        pct = min(100, int(100 * i / n)) if n else 100
        self._pct = max(self._pct, pct)
        self._anel.itemconfigure(self._anel_titulo, text=f"{self._pct}%")
        self._anel.itemconfigure(self._anel_sub, text=txt)

    def _fim_executar(self, r, erro, cmp=None):
        from core import contexto
        self._rodando = False
        self._mostrando_resultado = True
        self._ultimo = (r, erro)
        self._anel.itemconfigure(self._janela_btn, state="normal")
        self._layout_anel("resultado")
        self._btn_agora.configure(text="Otimizar de novo")
        falhas = 0
        if erro is not None:
            self._anel.itemconfigure(self._anel_titulo, text="Não deu certo", fill=tema.VERMELHO,
                                     font=tema.fonte_tk(18, "bold"))
            self._anel.itemconfigure(self._anel_sub, text="O resto foi interrompido")
            visual.girar(self._anel, 0.0)
        else:
            simular = contexto.simular()
            falhas = sum(1 for ok, *_ in r["linhas"] if not ok)
            self._anel.itemconfigure(self._anel_titulo, text="Simulado" if simular else "✔ Pronto",
                                     fill=tema.AMBAR if simular else tema.VERDE, font=tema.fonte_tk(20, "bold"))
            self._anel.itemconfigure(self._anel_sub, text=self._texto_resultado(r, cmp, simular))
            self._brilho(0)
        if erro is not None or falhas:
            aviso = "Ver o erro" if erro is not None else \
                f"{falhas} etapa{'s' if falhas > 1 else ''} não {'deram' if falhas > 1 else 'deu'} certo — ver"
            self._lnk_detalhes.configure(text=f"⚠  {aviso}", fg=tema.AMBAR)
        else:
            self._lnk_detalhes.configure(text="☰  Ver o que foi feito", fg=tema.CIANO)
        self._lnk_detalhes.grid()
        if cmp is not None:
            self._mostrar_comparacao(cmp)
        self._resumo_em = 0.0
        self._pedir_resumo()
        self._mostrar_memoria()

    def _brilho(self, passo):
        """Fim: um clarão rápido no anel (8 quadros) e volta ao degradê normal."""
        if not self.winfo_exists() or self._rodando:
            return
        b = [0.15, 0.3, 0.45, 0.35, 0.25, 0.15, 0.07, 0.0][passo]
        visual.girar(self._anel, 0.0, b)
        if passo < 7:
            self.after(45, self._brilho, passo + 1)

    def _mostrar_comparacao(self, cmp):
        """Cartão Antes × Depois: um bloco por métrica, com a diferença colorida (só conta o que passa da
        variação normal da própria medição)."""
        from core import comparador
        c = self._cmp_card
        for w in c.winfo_children():
            w.destroy()
        topo = caixa(c)
        topo.pack(fill="x", padx=18, pady=(14, 2))
        texto(topo, "Antes × Depois", 15, "bold", tema.TEXTO).pack(side="left")
        texto(topo, f"  ·  agora há pouco, {datetime.now():%H:%M}", 11).pack(side="left")
        ganhos = [l for l in cmp["linhas"] if l["veredito"] == "melhor"]
        res = cmp["resumo"][:1].upper() + cmp["resumo"][1:]
        texto(c, ("✔ " if ganhos else "") + res, 12, "bold",
              tema.VERDE if ganhos else tema.TEXTO_SEC, wraplength=900).pack(fill="x", padx=18)
        grade = caixa(c)
        grade.pack(fill="x", padx=12, pady=(8, 4))
        cores = {"melhor": tema.VERDE, "pior": tema.VERMELHO, "igual": tema.TEXTO_SEC, "indisponivel": tema.TEXTO_SEC}
        rot = {"melhor": "melhorou", "pior": "piorou", "igual": "sem diferença", "indisponivel": "indisponível"}
        linhas = [l for l in cmp["linhas"] if l["veredito"] != "indisponivel"]
        for i, l in enumerate(linhas):
            grade.grid_columnconfigure(i, weight=1, uniform="cmp")
            b = ctk.CTkFrame(grade, fg_color=tema.PAINEL_ESCURO, corner_radius=12)
            b.grid(row=0, column=i, sticky="nsew", padx=6, pady=4)
            fundo = tema.PAINEL_ESCURO
            texto(b, l["nome"], 11, "bold", tema.TEXTO_SEC, fundo).pack(anchor="w", padx=12, pady=(10, 2))
            un = l["unidade"]
            if l["id"] == "limpeza":
                texto(b, comparador.formatar_valor(l["depois"], un), 18, "bold", tema.TEXTO, fundo).pack(anchor="w", padx=12)
            else:
                texto(b, f"{comparador.formatar_valor(l['antes'], un)}  →  {comparador.formatar_valor(l['depois'], un)}",
                      14, "bold", tema.TEXTO, fundo).pack(anchor="w", padx=12)
            d = l.get("diferenca")
            dif = "" if d is None or l["id"] == "limpeza" or l["veredito"] == "igual" else (
                ("−" if d < 0 else "+") + comparador.formatar_valor(abs(d), un) + "  ")
            texto(b, dif + rot[l["veredito"]], 11, "bold", cores[l["veredito"]], fundo).pack(anchor="w", padx=12,
                                                                                            pady=(2, 10))
        for a in cmp["avisos"]:
            texto(c, "⚠ " + a, 11, "normal", tema.AMBAR, wraplength=900).pack(fill="x", padx=18)
        texto(c, f"Medido por {comparador.DURACAO_PADRAO_S} s antes e {comparador.DURACAO_PADRAO_S} s depois. Só conta "
                 "como diferença o que passa da variação normal da medição; ajustes que pedem reinício só aparecem "
                 "depois de reiniciar.", 10, wraplength=900).pack(fill="x", padx=18, pady=(2, 14))
        c.grid()

    def ver_detalhes(self):
        from core import contexto
        from ui.dialogos import DialogoProgresso
        r, erro = getattr(self, "_ultimo", (None, None))
        dlg = DialogoProgresso(self, contexto.simular(), "O que foi feito")
        if erro is not None:
            dlg.concluir_linhas("Erro inesperado", tema.VERMELHO, [(False, "Otimizar agora", str(erro))])
            return
        if r is None:
            dlg.destroy()
            return
        linhas = list(r["linhas"]) or [(True, "Nada a fazer", "tudo já estava como configurado")]
        if r["ram"]:
            linhas.append((True, "Memória", f"os programas fechados usavam {formatar_bytes(r['ram'])} de RAM"))
        if r["requer_reinicio"]:
            linhas.append((True, "Reinício", "alguns ajustes só valem depois de reiniciar o PC"))
        dlg.concluir_linhas("O que foi feito", tema.VERDE if all(ok for ok, *_ in linhas) else tema.AMBAR, linhas)

    def _mostrar_memoria(self):
        try:
            import psutil
            m = psutil.virtual_memory()
        except Exception:
            return
        gb = 1024 ** 3
        self._cartoes["memoria"].mostrar(f"{m.percent:.0f}%",
                                         f"{(m.total - m.available) / gb:.1f} GB de {m.total / gb:.1f} GB"
                                         .replace(".", ","))

    def _mostrar_atividade(self):
        if not self.winfo_exists():
            return
        for w in self._ativ_lista.winfo_children():
            w.destroy()
        itens = []
        rel = self.app.diagnostico.relatorio if self.app.diagnostico else None
        if rel is not None:
            n = len(rel.recomendacoes)
            itens.append(("★", "Diagnóstico concluído",
                          f"{n} recomendação(ões) para ver" if n else "Nada pedindo atenção agora",
                          "Atenção" if n else "OK", tema.AMBAR if n else tema.VERDE))
        else:
            itens.append(("★", "Diagnóstico", "Analisando o PC em segundo plano…", "…", tema.TEXTO_SEC))
        cmp = self._resumo.get("comparador")
        if cmp and cmp.get("fase") == "aplicada":
            itens.append(("⚡", "Medir o depois", "Reinicie e meça para ver os ganhos", "Pendente", tema.CIANO))
        disco = self._resumo.get("disco")
        if disco:
            livre, total = disco
            pouco = livre < total * 0.15
            itens.append(("▦", "C: com pouco espaço" if pouco else "Espaço no C:",
                          f"{formatar_bytes(livre)} livres de {formatar_bytes(total)}",
                          "Aviso" if pouco else "OK", tema.AMBAR if pouco else tema.VERDE))
        sess = self._resumo.get("sessoes") or []
        if sess:
            x = sess[0]
            try:
                quando = datetime.fromisoformat(x["inicio"]).strftime("%d/%m %H:%M")
            except Exception:
                quando = ""
            itens.append(("↺", "Última alteração", f"{x.get('origem') or 'Alterações'} · {x.get('ok')} item(ns)",
                          quando, tema.TEXTO_SEC))
        elif self._resumo:
            itens.append(("↺", "Nenhuma alteração ainda", "Tudo o que o app fizer fica no Histórico", "Dica",
                          tema.CIANO))
        for simb, tit, sub, tag, cor in itens[:4]:
            f = ctk.CTkFrame(self._ativ_lista, fg_color=tema.PAINEL_ESCURO, corner_radius=12, border_width=1,
                             border_color=tema.BORDA)
            f.pack(fill="x", pady=3)
            texto(f, simb, 14, "bold", cor, tema.PAINEL_ESCURO).pack(side="left", padx=(12, 10), pady=8)
            meio = caixa(f, tema.PAINEL_ESCURO)
            meio.pack(side="left", fill="x", expand=True, pady=8)
            texto(meio, tit, 12, "bold", tema.TEXTO, tema.PAINEL_ESCURO).pack(fill="x")
            texto(meio, sub, 10, fundo=tema.PAINEL_ESCURO).pack(fill="x")
            selo(f, tag, cor, tema.PAINEL).pack(side="right", padx=10)

    def ao_mostrar(self):
        if getattr(self, "_cartoes", None):
            if self._mostrando_resultado and not self._rodando:     # voltou ao Painel: anel em repouso
                self._anel_normal()
            self._pedir_resumo()
            self._mostrar_memoria()


class PaginaVisaoGeral(MonitorVisivel, PaginaDiagnostico):
    """Monitor em tempo real + avisos + sensores + sistema (antes ficava no Painel)."""
    titulo = "Hardware"
    subtitulo = "Estado do PC em tempo real — somente leitura. Avisos são informativos, não diagnósticos."
    LINHA_INICIAL = 3
    chave_pagina = "visao"
    intervalo_extras = 5          # avisos

    def montar_topo(self):
        self.iniciar_monitor()
        self.avaliador = alertas.Avaliador(self.monitor)
        self._cards_vivos: dict[str, CardVivo] = {}
        self._versao = -1
        self._sensores_abertos = False

        self._frame_avisos = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        self._frame_avisos.grid(row=0, column=0, columnspan=COLUNAS, sticky="ew", padx=8, pady=(2, 4))
        self._frame_avisos.grid_columnconfigure(0, weight=1)
        self._lbl_sem_avisos = texto(self._frame_avisos, "Observando… os avisos precisam de pelo menos 1 minuto "
                                     "de dados.", 11, "normal", tema.TEXTO_SEC, tema.FUNDO)
        self._lbl_sem_avisos.grid(row=0, column=0, sticky="w", padx=6)
        self._widgets_avisos = []

        self._grade = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        self._grade.grid(row=1, column=0, columnspan=COLUNAS, sticky="ew")
        for c in range(COLUNAS):
            self._grade.grid_columnconfigure(c, weight=1, uniform="viva")

        sens = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        sens.grid(row=2, column=0, columnspan=COLUNAS, sticky="ew", padx=8, pady=(6, 0))
        self._lnk_sens = texto(sens, "▸  Sensores: estado de cada fonte de dados", 12, "bold", tema.CIANO,
                               tema.FUNDO, cursor="hand2")
        self._lnk_sens.pack(anchor="w", padx=4)
        self._lnk_sens.bind("<Button-1>", lambda _e: self._alternar_sensores())
        self._frame_sens = ctk.CTkFrame(sens, fg_color=tema.PAINEL, corner_radius=10)
        texto(self._frame_sens, LEGENDA, 10, wraplength=900).pack(fill="x", padx=12, pady=(8, 4))
        self._lbls_sens: dict[str, tk.Label] = {}

        threading.Thread(target=_aquecer_inventario, daemon=True).start()

    # ------------------------------------------------------------ monitor
    def atualizar_vivo(self, valores):
        if self.monitor.versao_defs != self._versao:
            self._montar_cards()
        for card in self._cards_vivos.values():
            card.atualizar(valores, self.monitor)
        if self._sensores_abertos:
            self._atualizar_sensores()

    def _montar_cards(self):
        self._versao = self.monitor.versao_defs
        grupos: dict[str, list] = {}
        for d in self.monitor.definicoes():
            grupos.setdefault(d.grupo, []).append(d)
        largura = max(240, (self.app.area.winfo_width() - 100) // COLUNAS)
        for g, defs in grupos.items():
            if g in self._cards_vivos and self._cards_vivos[g].defs == defs:
                continue
            if g in self._cards_vivos:
                self._cards_vivos.pop(g).destroy()
            self._cards_vivos[g] = CardVivo(self._grade, self.monitor.titulo_grupo(g), defs, largura)
        for i, g in enumerate(grupos):
            self._cards_vivos[g].grid(row=i // COLUNAS, column=i % COLUNAS, sticky="nsew", padx=8, pady=8)

    # ---------------------------------------------------------------- avisos
    def coletar_extras(self):
        return self.avaliador.avaliar()

    def mostrar_extras(self, lista, erro):
        if erro is not None:
            lista = [alertas.Alerta("erro", "info", "Não foi possível avaliar os avisos", str(erro), 0)]
        for w in self._widgets_avisos:
            w.destroy()
        self._widgets_avisos = []
        if not lista:
            self._lbl_sem_avisos.configure(text="✔  Nenhuma situação fora do comum nos últimos minutos.")
            self._lbl_sem_avisos.grid()
            return
        self._lbl_sem_avisos.grid_remove()
        for i, a in enumerate(lista):
            cor, fundo = (tema.AMBAR, tema.AMBAR_FUNDO) if a.nivel == "aviso" else (tema.CIANO, "#0B2238")
            f = ctk.CTkFrame(self._frame_avisos, fg_color=fundo, corner_radius=10, border_width=1, border_color=cor)
            f.grid(row=i, column=0, sticky="ew", pady=3)
            topo = caixa(f, fundo)
            topo.pack(fill="x", padx=14, pady=(8, 0))
            texto(topo, ("⚠  " if a.nivel == "aviso" else "ℹ  ") + a.titulo, 13, "bold", cor, fundo).pack(side="left")
            selo(topo, "informativo", tema.TEXTO_SEC, tema.BORDA).pack(side="left", padx=8)
            texto(f, a.detalhe, 12, "normal", tema.TEXTO, fundo, wraplength=900).pack(fill="x", padx=14, pady=(2, 8))
            self._widgets_avisos.append(f)

    # -------------------------------------------------------------- sensores
    def _alternar_sensores(self):
        self._sensores_abertos = not self._sensores_abertos
        if self._sensores_abertos:
            self._frame_sens.pack(fill="x", pady=(4, 0))
            self._lnk_sens.configure(text="▾  Sensores: estado de cada fonte de dados")
            self._atualizar_sensores()
        else:
            self._frame_sens.pack_forget()
            self._lnk_sens.configure(text="▸  Sensores: estado de cada fonte de dados")

    def _atualizar_sensores(self):
        for e in self.monitor.estados():
            lbl = self._lbls_sens.get(e.id)
            if lbl is None:
                lbl = texto(self._frame_sens, "", 11, wraplength=900)
                lbl.pack(fill="x", padx=12, pady=2)
                self._lbls_sens[e.id] = lbl
            info = f"intervalo {e.intervalo:g} s · custo médio {e.custo_medio_ms:.1f} ms · {e.leituras} leituras"
            if e.falhas:
                info += f" · {e.falhas} falha(s)"
            if e.status == "suspensa":
                info += f" · volta a tentar em {max(0, e.suspensa_ate - time.monotonic()):.0f} s"
            txt = f"●  {e.nome}: {NOME_STATUS.get(e.status, e.status)} — {info}" + (f" — {e.motivo}" if e.motivo else "")
            cor = _COR_CATEGORIA.get(categoria(e.status), COR_STATUS.get(e.status, tema.TEXTO_SEC))
            if lbl.cget("text") != txt:
                lbl.configure(text=txt, fg=cor)
