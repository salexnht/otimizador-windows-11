"""Card de uma função de otimização e linha do gerenciador de inicialização.

Desempenho (as abas demoravam ~3 s para abrir):
- Textos são tk.Label puros. Cada CTkLabel é um canvas que o CustomTkinter
  redesenha a cada mudança de tamanho; com dezenas de cards isso travava a tela.
- Containers internos usam tk.Frame (sem cantos arredondados para redesenhar).
- A parte "O que acontece..." e os selos "Pendente"/"Não disponível" só são
  criados quando usados.
- A quebra de linha já nasce com a largura certa e só é recalculada quando a
  largura muda de verdade (evita cascata de redesenhos).
"""

import tkinter as tk

import customtkinter as ctk

from core.tweaks import Estado, Tweak
from ui import tema

RISCO = {
    "baixo": ("Risco baixo", tema.VERDE, "#0F2A1C"),
    "medio": ("Risco médio", tema.AMBAR, tema.AMBAR_FUNDO),
    "alto": ("Risco alto", tema.VERMELHO, tema.VERMELHO_FUNDO),
}


def selo(master, texto: str, cor: str, fundo: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=f" {texto} ", font=tema.fonte(11, "bold"),
                        text_color=cor, fg_color=fundo, corner_radius=6, height=22)


def caixa(master, cor: str = tema.PAINEL) -> tk.Frame:
    """Container invisível e leve."""
    return tk.Frame(master, bg=cor, bd=0, highlightthickness=0)


def texto(master, txt: str, tamanho: int = 12, peso: str = "normal", cor: str = tema.TEXTO_SEC,
          fundo: str = tema.PAINEL, **kw) -> tk.Label:
    """Texto leve (tk.Label) com a mesma aparência dos textos do CustomTkinter."""
    return tk.Label(master, text=txt, font=tema.fonte_tk(tamanho, peso), fg=cor, bg=fundo,
                    anchor="w", justify="left", bd=0, padx=0, pady=0, **kw)


def link(master, txt: str, comando, fundo: str = tema.PAINEL) -> tk.Label:
    """Texto clicável (substitui um CTkButton transparente, bem mais pesado)."""
    l = texto(master, txt, 12, "bold", tema.CIANO, fundo, cursor="hand2")
    l.bind("<Button-1>", lambda _e: comando())
    l.bind("<Enter>", lambda _e: l.configure(fg=tema.TEXTO))
    l.bind("<Leave>", lambda _e: l.configure(fg=tema.CIANO))
    return l


class _Base(ctk.CTkFrame):
    """Comportamento comum: interruptor, pendência, estado e quebra de linha."""

    def __init__(self, master, tweak: Tweak, ao_mudar, largura: int = 0):
        self._borda_base = tema.VERMELHO if tweak.risco == "alto" else tema.BORDA
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=12,
                         border_width=1, border_color=self._borda_base)
        self.tweak = tweak
        self._ao_mudar = ao_mudar
        self._estado: Estado | None = None
        self._pendente = False
        self._selo_pendente = None
        self._area_selos = None      # onde o selo "Pendente" aparece
        self._largura = largura      # largura prevista (evita relayout ao nascer)
        self._quebraveis: list[tuple[tk.Label, int]] = []   # (label, margem)
        from core import hardware_analyzer
        self._ha = hardware_analyzer.decisao(tweak.id)       # veredito do Hardware Analyzer (ou None)
        self._bloqueado_ha = bool(self._ha and self._ha.get("politica") == "bloquear")
        self.bind("<Configure>", self._ajustar, add="+")

    # ------------------------------------------------------------ largura
    def _ajustar(self, ev):
        if abs(ev.width - self._largura) < 8:   # ignora mudanças mínimas/repetidas
            return
        self._largura = ev.width
        for lbl, margem in self._quebraveis:
            lbl.configure(wraplength=max(200, ev.width - margem))

    def quebrar(self, lbl, margem: int):
        self._quebraveis.append((lbl, margem))
        if self._largura:
            lbl.configure(wraplength=max(200, self._largura - margem))

    # switch ligado <-> "aplicado"? Subclasses definem.
    def _switch_para_aplicado(self, ligado: bool) -> bool:
        return ligado

    def _clicou(self):
        if self._estado is None or not self._estado.disponivel:     # estado ainda desconhecido: ignora
            return
        if self._bloqueado_ha and not self._estado.aplicado:          # Hardware Analyzer: não aplicar aqui
            self.switch.deselect()
            return
        self._ao_mudar(self.tweak, self._switch_para_aplicado(bool(self.switch.get())))

    def definir_estado(self, estado: Estado):
        self._estado = estado
        if not estado.disponivel:
            self.switch.deselect()
            self.switch.configure(state="disabled")
        else:
            # bloqueado pelo Hardware Analyzer: não deixa aplicar (desfazer, se já aplicado, continua livre)
            quer = "disabled" if (self._bloqueado_ha and not estado.aplicado) else "normal"
            if self.switch.cget("state") != quer:
                self.switch.configure(state=quer)
            if not self._pendente:
                self._posicionar(bool(estado.aplicado))
        self._mostrar_estado(estado)

    def _posicionar(self, aplicado: bool):
        ligado = aplicado if self._switch_para_aplicado(True) else not aplicado
        if bool(self.switch.get()) != ligado:     # evita redesenho à toa
            self.switch.select() if ligado else self.switch.deselect()

    def definir_pendente(self, pendente: bool):
        if pendente != self._pendente:
            self._pendente = pendente
            self.configure(border_color=tema.AMBAR if pendente else self._borda_base,
                           border_width=2 if pendente else 1)
            if pendente:
                if self._selo_pendente is None and self._area_selos is not None:
                    self._selo_pendente = selo(self._area_selos, "● Pendente", tema.AMBAR,
                                               tema.AMBAR_FUNDO)
                if self._selo_pendente is not None:
                    self._selo_pendente.pack(side="left", padx=(6, 0))
            elif self._selo_pendente is not None:
                self._selo_pendente.pack_forget()
        if not pendente and self._estado is not None and self._estado.disponivel:
            self._posicionar(bool(self._estado.aplicado))

    def _definir_texto(self, lbl: tk.Label, txt: str, cor: str):
        if lbl.cget("text") != txt or lbl.cget("fg") != cor:
            lbl.configure(text=txt, fg=cor)

    def _mostrar_estado(self, estado: Estado):
        raise NotImplementedError


class CardTweak(_Base):
    def __init__(self, master, tweak: Tweak, ao_mudar, largura: int = 0):
        super().__init__(master, tweak, ao_mudar, largura)
        self.grid_columnconfigure(0, weight=1)

        # Linha 1: nome + selos | interruptor
        topo = caixa(self)
        topo.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 0))
        texto(topo, tweak.nome, 15, "bold", tema.TEXTO).pack(side="left")
        self._area_selos = caixa(topo)
        self._area_selos.pack(side="left", padx=(10, 0))
        txt, cor, fundo = RISCO.get(tweak.risco, RISCO["baixo"])
        selo(self._area_selos, txt, cor, fundo).pack(side="left")
        if tweak.requer_reinicio:
            selo(self._area_selos, "⟳ Requer reinício", tema.CIANO, "#0B2238").pack(side="left", padx=(6, 0))
        ha = self._ha
        if ha:
            st = ha.get("status")
            if ha.get("recomendada"):
                selo(self._area_selos, "★ Recomendado p/ este PC", tema.VERDE, "#0F2A1C").pack(side="left", padx=(6, 0))
            elif ha.get("politica") == "bloquear":
                selo(self._area_selos, "Bloqueado neste PC", tema.VERMELHO, tema.VERMELHO_FUNDO).pack(side="left", padx=(6, 0))
            elif st == "compativel_com_ressalvas":
                selo(self._area_selos, "Com ressalvas neste PC", tema.AMBAR, tema.AMBAR_FUNDO).pack(side="left", padx=(6, 0))
            elif st == "desnecessaria":
                selo(self._area_selos, "Sem efeito neste PC", tema.TEXTO_SEC, tema.BORDA).pack(side="left", padx=(6, 0))
        self._selo_indisp = None

        self.switch = ctk.CTkSwitch(self, text="", width=46, switch_width=46, switch_height=24,
                                    progress_color=tema.DESTAQUE, button_color=tema.TEXTO,
                                    button_hover_color=tema.CIANO, fg_color=tema.BORDA,
                                    command=self._clicou, state="disabled")   # liberado ao saber o estado
        self.switch.grid(row=0, column=1, rowspan=2, sticky="ne", padx=(8, 14), pady=(16, 0))

        # Descrição
        self._desc = texto(self, tweak.descricao)
        self._desc.grid(row=1, column=0, sticky="ew", padx=18, pady=(6, 0))
        self.quebrar(self._desc, 120)

        # Veredito do Hardware Analyzer (só quando não é um "compatível" simples)
        if ha and ha.get("status") != "compativel":
            cor = tema.VERMELHO if self._bloqueado_ha else tema.AMBAR
            lbl_ha = texto(self, "Hardware Analyzer: " + ha.get("justificativa", ""), 11, "normal", cor)
            lbl_ha.grid(row=2, column=0, columnspan=2, sticky="ew", padx=18, pady=(6, 0))
            self.quebrar(lbl_ha, 60)

        # Estado atual
        self._lbl_estado = texto(self, "lendo…")
        self._detalhe_estado = ""
        self._lbl_detalhe = None
        self._lbl_estado.grid(row=3, column=0, columnspan=2, sticky="ew", padx=18, pady=(6, 0))
        self.quebrar(self._lbl_estado, 60)

        # Expansível (conteúdo criado só no primeiro clique)
        self._aberto = False
        self._exp = None
        self._btn_exp = link(self, "▸  Ver detalhes", self._alternar)
        self._btn_exp.grid(row=4, column=0, columnspan=2, sticky="w", padx=18, pady=(8, 12))

    def _criar_expansivel(self):
        self._exp = ctk.CTkFrame(self, fg_color=tema.FUNDO, corner_radius=8)
        oq = self.tweak.o_que_acontece
        for i, (icone, titulo, txt, cor) in enumerate([
            ("✔", "Ganho", oq["ganho"], tema.VERDE),
            ("⚠", "Efeito colateral", oq["efeito_colateral"], tema.AMBAR),
            ("↺", "Como desfazer", oq["como_desfazer"], tema.CIANO),
            ("ⓘ", "Estado lido", self._detalhe_estado or "lendo…", tema.TEXTO_SEC),
        ]):
            pad = (10 if i == 0 else 4, 4 if i < 3 else 10)
            texto(self._exp, f"{icone}  {titulo}", 12, "bold", cor, tema.FUNDO).grid(
                row=i, column=0, sticky="nw", padx=(14, 8), pady=pad)
            lbl = texto(self._exp, txt, 12, "normal", tema.TEXTO, tema.FUNDO)
            lbl.grid(row=i, column=1, sticky="new", padx=(0, 14), pady=pad)
            if titulo == "Estado lido":
                self._lbl_detalhe = lbl
            self.quebrar(lbl, 220)
        self._exp.grid_columnconfigure(1, weight=1)

    def _alternar(self):
        self._aberto = not self._aberto
        if self._aberto:
            if self._exp is None:
                self._criar_expansivel()
            self._exp.grid(row=5, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 14))
            self._btn_exp.configure(text="▾  Ocultar detalhes")
        else:
            self._exp.grid_forget()
            self._btn_exp.configure(text="▸  Ver detalhes")

    def _mostrar_estado(self, estado: Estado):
        self._detalhe_estado = estado.detalhe
        if getattr(self, "_lbl_detalhe", None) is not None:
            self._definir_texto(self._lbl_detalhe, estado.detalhe, tema.TEXTO)
        if not estado.disponivel:
            if self._selo_indisp is None:
                self._selo_indisp = selo(self._area_selos, "Não disponível", tema.TEXTO_SEC, tema.BORDA)
            self._selo_indisp.pack(side="left", padx=(6, 0))
            self._definir_texto(self._lbl_estado, "Não disponível neste PC", tema.TEXTO_SEC)
            return
        if self._selo_indisp is not None:
            self._selo_indisp.pack_forget()
        if estado.aplicado is None:
            cor, marca = tema.AMBAR, "?"
        elif estado.aplicado:
            cor, marca = tema.VERDE, "● Aplicado"
        else:
            cor, marca = tema.TEXTO_SEC, "○ Não aplicado"
        self._definir_texto(self._lbl_estado, marca, cor)


class LinhaInicializacao(_Base):
    """Uma linha do gerenciador. Interruptor ligado = programa INICIA com o Windows."""

    def __init__(self, master, tweak, nota, ao_mudar, largura: int = 0):
        super().__init__(master, tweak, ao_mudar, largura)
        self.grid_columnconfigure(0, weight=1)
        item = tweak.item

        topo = caixa(self)
        topo.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 0))
        texto(topo, item.nome, 14, "bold", tema.TEXTO).pack(side="left")
        selo(topo, item.origem, tema.TEXTO_SEC, tema.BORDA).pack(side="left", padx=(10, 0))
        self._area_selos = topo

        linha = 2
        if nota:
            nivel, txt = nota
            cor = tema.AMBAR if nivel == "aviso" else tema.CIANO
            self._nota = texto(self, ("⚠ " if nivel == "aviso" else "ℹ ") + txt, 12, "normal", cor)
            self._nota.grid(row=2, column=0, sticky="ew", padx=16, pady=(4, 0))
            self.quebrar(self._nota, 220)
            linha = 3
        self._lbl_estado = texto(self, "")
        self._lbl_estado.grid(row=linha, column=0, sticky="ew", padx=16, pady=(4, 12))

        self.switch = ctk.CTkSwitch(self, text="Inicia com o Windows", font=tema.fonte(12),
                                    text_color=tema.TEXTO_SEC, progress_color=tema.DESTAQUE,
                                    button_color=tema.TEXTO, button_hover_color=tema.CIANO,
                                    fg_color=tema.BORDA, command=self._clicou,
                                    state="disabled")                         # liberado ao saber o estado
        self.switch.grid(row=0, column=1, rowspan=2, sticky="e", padx=16, pady=(12, 0))

    def _switch_para_aplicado(self, ligado: bool) -> bool:
        return not ligado  # aplicado = desativado

    def _mostrar_estado(self, estado: Estado):
        if estado.aplicado:
            self._definir_texto(self._lbl_estado, "○ Desativado na inicialização", tema.TEXTO_SEC)
        else:
            self._definir_texto(self._lbl_estado, "● Ativo na inicialização", tema.VERDE)
