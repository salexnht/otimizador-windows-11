"""Página genérica de otimizações (usada pelas abas Segura e Agressiva).

Fluxo:
- Os estados reais são lidos em segundo plano ao abrir/atualizar.
- Mexer num interruptor só marca o item como PENDENTE (nada é aplicado).
- "Aplicar alterações (N)" → janela de confirmação → thread com ponto de
  restauração + aplicação, com barra de progresso.
"""

import threading

import customtkinter as ctk

from ui import tema
from ui.base import Pagina
from ui.card_tweak import CardTweak, texto
from ui.fluxo import executar_mudancas


AJUSTE_LARGURA = 79  # área de conteúdo − largura real do card (medido: 948 → 869)


class PaginaTweaks(Pagina):
    # Seção dinâmica (lista lida do sistema a cada atualização), ex.: inicialização, apps.
    titulo_dinamico: str | None = None
    texto_dinamico: str = ""
    vazio_dinamico: str = "Nada encontrado."

    def obter_tweaks(self) -> list[tuple[str, object]]:
        raise NotImplementedError

    def listar_dinamicos(self) -> list:
        """Chamado na thread de trabalho. Lista de tweaks da seção dinâmica."""
        return []

    def criar_linha(self, master, tweak):
        return CardTweak(master, tweak, self._ao_mudar, self.largura_card())

    def _ajustar_textos(self, ev):
        if abs(ev.width - self._largura_pag) < 8:
            return
        self._largura_pag = ev.width
        w = self.largura_card()
        for l, margem in self._textos_largos:
            l.configure(wraplength=max(300, w - margem))

    def largura_card(self) -> int:
        """Largura prevista de um card (para nascer com a quebra de linha certa)."""
        w = self.app.area.winfo_width()
        if w < 100:
            w = max(600, self.app.winfo_width() - 250)
        return w - AJUSTE_LARGURA

    def aviso_topo(self) -> str | None:
        return None

    # ------------------------------------------------------------- montagem
    def montar(self):
        self._pendentes: dict[str, tuple] = {}   # id -> (tweak, aplicar: bool)
        self._estados: dict[str, object] = {}
        self._cards: dict[str, object] = {}
        self._carregando = False
        self._ocupado = False
        self._montado = False      # True quando todos os cards já foram criados
        self._textos_largos: list[tuple[object, int]] = []   # (label, margem) da página
        self._largura_pag = 0
        self.bind("<Configure>", self._ajustar_textos, add="+")

        self._btn_aplicar = self.botao_acao("Aplicar alterações (0)", self.aplicar)
        self._btn_descartar = self.botao_acao("Descartar", self.descartar, primario=False)
        self._btn_atualizar = self.botao_acao("⟳", self.recarregar, primario=False)
        self._btn_atualizar.configure(width=40)
        self._atualizar_botoes()

        linha = 0
        aviso = self.aviso_topo()
        if aviso:
            f = ctk.CTkFrame(self.conteudo, fg_color=tema.VERMELHO_FUNDO, corner_radius=10,
                             border_width=1, border_color=tema.VERMELHO)
            f.grid(row=linha, column=0, sticky="ew", padx=8, pady=(4, 8))
            l = texto(f, aviso, 13, "bold", tema.VERMELHO, tema.VERMELHO_FUNDO,
                      wraplength=self.largura_card() - 40)
            l.pack(fill="x", padx=16, pady=12)
            self._textos_largos.append((l, 40))
            linha += 1
        self.conteudo.grid_columnconfigure(0, weight=1)

        # Os cards são criados aos poucos (alguns por vez) para a janela não congelar.
        self._linhas_din: dict[str, object] = {}
        self._lbl_vazio = None
        self._fila_cards = list(self.obter_tweaks())
        self._linha = linha
        self._grupo_atual = None
        self._montar_lote()

    def _montar_lote(self, por_vez: int = 3):
        largura = self.largura_card()
        for _ in range(por_vez):
            if not self._fila_cards:
                break
            grupo, tweak = self._fila_cards.pop(0)
            if grupo != self._grupo_atual:
                self.secao(grupo).grid(row=self._linha, column=0, sticky="w", padx=12, pady=(14, 4))
                self._linha += 1
                self._grupo_atual = grupo
            card = CardTweak(self.conteudo, tweak, self._ao_mudar, largura)
            card.grid(row=self._linha, column=0, sticky="ew", padx=8, pady=6)
            self._cards[tweak.id] = card
            self._linha += 1
        if self._fila_cards:
            self.after(15, self._montar_lote)
        else:
            self._finalizar_montagem()

    def _finalizar_montagem(self):
        linha = self._linha
        if self.titulo_dinamico:
            self.secao(self.titulo_dinamico).grid(row=linha, column=0, sticky="w",
                                                  padx=12, pady=(18, 0))
            linha += 1
            if self.texto_dinamico:
                l = texto(self.conteudo, self.texto_dinamico, 12, "normal", tema.TEXTO_SEC, tema.FUNDO,
                          wraplength=self.largura_card() - 20)
                l.grid(row=linha, column=0, sticky="ew", padx=12, pady=(0, 4))
                self._textos_largos.append((l, 20))
                linha += 1
            self._frame_din = ctk.CTkFrame(self.conteudo, fg_color="transparent")
            self._frame_din.grid(row=linha, column=0, sticky="ew")
            self._frame_din.grid_columnconfigure(0, weight=1)

        self._montado = True
        self.recarregar()

    # ------------------------------------------------------------- estados
    def recarregar(self):
        if self._carregando or self._ocupado or not self._montado:
            return
        self._carregando = True
        self._btn_atualizar.configure(state="disabled")
        self._atualizar_botoes()              # "Aplicar" fica bloqueado até o estado ser relido
        threading.Thread(target=self._ler_estados, daemon=True).start()

    def _ler_estados(self):
        tweaks = [t for _g, t in self.obter_tweaks()]
        erro_din = None
        try:
            din = self.listar_dinamicos() if self.titulo_dinamico else []
        except Exception as e:
            din, erro_din = [], str(e)
        estados = {t.id: t.get_estado() for t in tweaks + din}
        self.app.na_ui(self._mostrar_estados, estados, din, erro_din)

    def _mostrar_estados(self, estados, din, erro_din=None):
        self._carregando = False
        self._btn_atualizar.configure(state="normal")
        self._estados = estados

        if self.titulo_dinamico:
            ids = {t.id for t in din}
            for id_, linha in list(self._linhas_din.items()):
                if id_ not in ids:
                    linha.destroy()
                    self._cards.pop(id_, None)
                    self._pendentes.pop(id_, None)
                    del self._linhas_din[id_]
            for i, t in enumerate(din):
                if t.id not in self._linhas_din:
                    l = self.criar_linha(self._frame_din, t)
                    self._linhas_din[t.id] = l
                    self._cards[t.id] = l
                self._linhas_din[t.id].grid(row=i, column=0, sticky="ew", padx=8, pady=5)
            if self._lbl_vazio is not None:
                self._lbl_vazio.destroy()
                self._lbl_vazio = None
            if not din:
                txt = f"Erro ao ler a lista: {erro_din}" if erro_din else self.vazio_dinamico
                self._lbl_vazio = ctk.CTkLabel(self._frame_din, text=txt, font=tema.fonte(12),
                                               text_color=tema.AMBAR if erro_din else tema.TEXTO_SEC,
                                               anchor="w", justify="left", wraplength=800)
                self._lbl_vazio.grid(row=0, column=0, sticky="w", padx=12, pady=4)

        for id_, est in estados.items():
            card = self._cards.get(id_)
            if card is None:
                continue
            # Se o pendente já bate com o estado real, deixa de ser pendente
            if id_ in self._pendentes and bool(est.aplicado) == self._pendentes[id_][1]:
                del self._pendentes[id_]
            card.definir_pendente(id_ in self._pendentes)
            card.definir_estado(est)
        self._atualizar_botoes()

    # ------------------------------------------------------------ pendências
    def _ao_mudar(self, tweak, aplicar: bool):
        est = self._estados.get(tweak.id)
        atual = bool(est.aplicado) if est else False
        if aplicar == atual:
            self._pendentes.pop(tweak.id, None)
        else:
            self._pendentes[tweak.id] = (tweak, aplicar)
        self._cards[tweak.id].definir_pendente(tweak.id in self._pendentes)
        self._atualizar_botoes()

    def descartar(self):
        ids = list(self._pendentes)
        self._pendentes.clear()
        for id_ in ids:
            self._cards[id_].definir_pendente(False)
        self._atualizar_botoes()

    def pode_aplicar(self) -> bool:
        """Só aplica com informação COMPLETA: nada sendo relido agora e estado conhecido de cada pendente."""
        return (bool(self._pendentes) and not self._ocupado and not self._carregando and self._montado
                and all(i in self._estados for i in self._pendentes))

    def _atualizar_botoes(self):
        n = len(self._pendentes)
        self._btn_aplicar.configure(text=f"Aplicar alterações ({n})" if not self._carregando or not n
                                    else f"Lendo o estado atual… ({n})",
                                    state="normal" if self.pode_aplicar() else "disabled")
        self._btn_descartar.configure(state="normal" if n and not self._ocupado else "disabled")

    # --------------------------------------------------------------- aplicar
    def ao_mostrar(self):
        # A aba é montada em segundo plano e outra aba pode ter mudado algo:
        # relê o estado real sempre que ela aparece (em thread, não trava).
        self.recarregar()

    def aplicar(self):
        if not self.pode_aplicar():          # proteção extra além do botão desabilitado
            return
        ordem = list(self._cards)
        mudancas = sorted(self._pendentes.values(), key=lambda m: ordem.index(m[0].id))
        if executar_mudancas(self, mudancas, self._terminou):
            self._ocupado = True
            self._atualizar_botoes()

    def _terminou(self, resultados, erro):
        self._ocupado = False
        if erro is None and resultados is not None:
            for r in resultados:
                self._pendentes.pop(r.tweak.id, None)
                if r.tweak.id in self._cards:
                    self._cards[r.tweak.id].definir_pendente(False)
        self._atualizar_botoes()
        self.recarregar()