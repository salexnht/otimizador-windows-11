"""Base de todas as páginas: cabeçalho (título, subtítulo, ações) e área rolável."""

import customtkinter as ctk

from ui import tema


ESPERA_BARRA_MS = 40
MONTAGEM_ADIADA_MS = 15


def rolagem_sem_tempestade(area: ctk.CTkScrollableFrame):
    """O CTkScrollbar redesenha a barra INTEIRA (formas arredondadas) a cada chamada de set(), mesmo
    sem mudança — e o conteúdo crescendo (cards entrando aos poucos) chama set() centenas de vezes.
    Medido: até 4 s de tela parada na abertura. Aqui: chamada repetida é ignorada e as outras são
    juntadas num único redesenho a cada ESPERA_BARRA_MS. A rolagem continua igual para o usuário."""
    barra = area._scrollbar
    original = barra.set
    pendente = {}

    def aplicar():
        pendente.pop("id", None)
        valores = pendente.pop("v", None)
        if valores is not None:
            original(*valores)

    def set_juntado(inicio, fim):
        valores = (float(inicio), float(fim))
        if valores == barra.get() and "v" not in pendente:
            return
        pendente["v"] = valores
        if "id" not in pendente:
            pendente["id"] = barra.after(ESPERA_BARRA_MS, aplicar)

    barra.set = set_juntado
    area._parent_canvas.configure(yscrollcommand=set_juntado)
    # Causa principal (medida): CTkScrollbar._draw termina com self._canvas.update_idletasks(), que força
    # o layout e o desenho da JANELA INTEIRA na hora — 100 a 600 ms com as 11 abas montadas. Sem isso, a
    # barra é desenhada no próximo momento ocioso do Tk (milissegundos depois), como todo o resto.
    barra._canvas.update_idletasks = lambda: None


class Pagina(ctk.CTkFrame):
    titulo = ""
    subtitulo = ""
    fase = 0  # fase em que o conteúdo real será implementado (para os esqueletos)

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app

        cab = ctk.CTkFrame(self, fg_color="transparent")
        cab.pack(fill="x", padx=32, pady=(28, 12))
        cab.grid_columnconfigure(0, weight=1)

        textos = ctk.CTkFrame(cab, fg_color="transparent")
        textos.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(textos, text=self.titulo, font=tema.FONTE_TITULO,
                     text_color=tema.TEXTO, anchor="w").pack(fill="x")
        ctk.CTkLabel(textos, text=self.subtitulo, font=tema.FONTE_SUBTITULO,
                     text_color=tema.TEXTO_SEC, anchor="w").pack(fill="x", pady=(2, 0))

        # Botões do cabeçalho (lado direito)
        # width/height=1: vazio, o CTkFrame teria 200x200 e abriria um buraco sob o subtítulo;
        # com botões dentro ele cresce sozinho (propagação de geometria).
        self.acoes = ctk.CTkFrame(cab, fg_color="transparent", width=1, height=1)
        self.acoes.grid(row=0, column=1, sticky="e")

        grupo = getattr(app, "abas_do_grupo", lambda _c: None)(type(self))
        if grupo:
            atual, abas = grupo
            nomes = {r: k for k, r in abas}
            seg = ctk.CTkSegmentedButton(
                self, values=[r for _k, r in abas], font=tema.fonte(13, "bold"), height=34,
                fg_color=tema.PAINEL, selected_color=tema.DESTAQUE, selected_hover_color=tema.DESTAQUE_HOVER,
                unselected_color=tema.PAINEL, unselected_hover_color=tema.PAINEL_HOVER, text_color=tema.TEXTO,
                command=lambda r: app.mostrar_pagina(nomes[r]))
            seg.set(next(r for k, r in abas if k == atual))
            seg.pack(anchor="w", padx=32, pady=(0, 12))
            self._abas_grupo = seg

        ctk.CTkFrame(self, height=2, fg_color=tema.BORDA).pack(fill="x", padx=32)

        self.conteudo = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color=tema.BORDA,
            scrollbar_button_hover_color=tema.DESTAQUE,
        )
        self.conteudo.pack(fill="both", expand=True, padx=20, pady=12)
        rolagem_sem_tempestade(self.conteudo)

        # Carregamento progressivo: a aba aparece JÁ (título + "Carregando…") e o conteúdo é montado
        # logo em seguida, no próximo ciclo da tela. O primeiro desenho dos widgets (o que custa
        # 100–200 ms) não segura mais a troca de aba.
        self.pronta = False
        self._mostrar_quando_pronta = False
        self._lbl_carregando = ctk.CTkLabel(self.conteudo, text="Carregando…", font=tema.fonte(12),
                                            text_color=tema.TEXTO_SEC, anchor="w")
        self._lbl_carregando.pack(anchor="w", padx=12, pady=8)
        self.after(MONTAGEM_ADIADA_MS, self.montar_agora)

    def montar_agora(self):
        """Monta o conteúdo (uma vez). Chamado sozinho logo após a criação; os testes podem antecipar."""
        if self.pronta:
            return
        self._lbl_carregando.destroy()
        self.montar()
        self.pronta = True
        if self._mostrar_quando_pronta:
            self.ao_mostrar()

    def montar(self):
        """Sobrescrever nas páginas. O padrão mostra 'Em construção'."""
        card = ctk.CTkFrame(self.conteudo, fg_color=tema.PAINEL, corner_radius=12,
                            border_width=1, border_color=tema.BORDA)
        card.pack(fill="x", padx=12, pady=8)
        ctk.CTkLabel(card, text="Em construção", font=tema.fonte(16, "bold"),
                     text_color=tema.CIANO, anchor="w").pack(fill="x", padx=20, pady=(16, 2))
        ctk.CTkLabel(card, text=f"O conteúdo desta aba será implementado na Fase {self.fase}.",
                     font=tema.FONTE_SUBTITULO, text_color=tema.TEXTO_SEC,
                     anchor="w").pack(fill="x", padx=20, pady=(0, 16))

    def ao_mostrar(self):
        """Chamado sempre que a página fica visível."""
        pass

    def _reposicionar_grupo(self):
        """O botão do grupo volta a marcar esta aba (o clique trocou a seleção antes de trocar de aba)."""
        seg = getattr(self, "_abas_grupo", None)
        if seg is not None:
            atual, abas = self.app.abas_do_grupo(type(self))
            seg.set(next(r for k, r in abas if k == atual))

    def ao_ocultar(self):
        """Chamado quando outra página passa para a frente."""
        pass

    def botao_acao(self, texto: str, comando, primario: bool = True) -> ctk.CTkButton:
        b = ctk.CTkButton(
            self.acoes, text=texto, command=comando, height=36, corner_radius=8,
            font=tema.fonte(13, "bold"),
            fg_color=tema.DESTAQUE if primario else tema.PAINEL,
            hover_color=tema.DESTAQUE_HOVER if primario else tema.PAINEL_HOVER,
            border_width=0 if primario else 1, border_color=tema.BORDA,
            text_color=tema.TEXTO,
        )
        b.pack(side="right", padx=(8, 0))
        return b

    def secao(self, texto: str) -> ctk.CTkLabel:
        lbl = ctk.CTkLabel(self.conteudo, text=texto.upper(), font=tema.fonte(12, "bold"),
                           text_color=tema.CIANO, anchor="w")
        return lbl
