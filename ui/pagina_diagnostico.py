"""Aba Diagnóstico — somente leitura."""

import threading
from datetime import datetime

import customtkinter as ctk

from core import diagnostico
from ui import tema
from ui.base import Pagina
from ui.componentes import CardInfo

CARDS_POR_VEZ = 3

COLUNAS = 3
COM_BARRA = {"ram"}


class PaginaDiagnostico(Pagina):
    """Informações do sistema (somente leitura). Usada dentro do Dashboard, abaixo do
    monitor em tempo real; LINHA_INICIAL indica onde a seção começa no conteúdo."""
    titulo = "Diagnóstico"
    subtitulo = "Visão geral do sistema — somente leitura, nada é alterado aqui."
    LINHA_INICIAL = 0
    chave_pagina = "diagnostico"

    def montar_topo(self):
        """Gancho para subclasses colocarem algo acima da seção 'Sistema'."""

    def montar(self):
        self._coletando = False
        self._cards: dict[str, CardInfo] = {}
        self._cards_discos: dict[str, CardInfo] = {}

        self._btn = self.botao_acao("⟳  Atualizar", self.atualizar)
        self._lbl_hora = ctk.CTkLabel(self.acoes, text="", font=tema.FONTE_PEQUENA,
                                      text_color=tema.TEXTO_SEC)
        self._lbl_hora.pack(side="right", padx=(0, 6))

        for c in range(COLUNAS):
            self.conteudo.grid_columnconfigure(c, weight=1, uniform="col")

        self.montar_topo()
        self.secao("Sistema").grid(row=self.LINHA_INICIAL, column=0, columnspan=COLUNAS, sticky="w",
                                   padx=12, pady=(14, 6))
        self._grade_sistema = self.LINHA_INICIAL + 1   # primeira linha dos cards do sistema
        self._lbl_discos = self.secao("Espaço nos discos")
        self._linha_discos = None

        self.atualizar()
        self._tick_uptime()

    # ------------------------------------------------------------ coleta
    def atualizar(self):
        if self._coletando:
            return
        self._coletando = True
        self._btn.configure(state="disabled", text="Atualizando…")
        threading.Thread(target=self._coletar_thread, daemon=True).start()

    def _coletar_thread(self):
        try:
            d = diagnostico.coletar()
            erro = None
        except Exception as e:
            d, erro = None, e
        self.app.na_ui(self._mostrar, d, erro)

    def _mostrar(self, d, erro):
        self._coletando = False
        self._btn.configure(state="normal", text="⟳  Atualizar")
        if erro is not None:
            self._lbl_hora.configure(text=f"Erro: {erro}", text_color=tema.VERMELHO)
            return
        self._lbl_hora.configure(text=f"Atualizado às {datetime.now():%H:%M:%S}",
                                 text_color=tema.TEXTO_SEC)

        # Cards do sistema. Na 1ª vez, no máximo CARDS_POR_VEZ cards novos por ciclo da tela (criar todos
        # de uma vez segurava a tela por ~130 ms); o resto entra no ciclo seguinte.
        novos = 0
        for i, info in enumerate(d.sistema):
            card = self._cards.get(info.chave)
            if card is None:
                if novos >= CARDS_POR_VEZ:
                    self.after(15, lambda: self._mostrar(d, erro))
                    return
                novos += 1
                card = CardInfo(self.conteudo, com_barra=info.chave in COM_BARRA)
                card.grid(row=self._grade_sistema + i // COLUNAS, column=i % COLUNAS,
                          sticky="nsew", padx=8, pady=8)
                self._cards[info.chave] = card
            card.atualizar(info.titulo, info.valor, info.detalhe, info.nivel, info.progresso)

        # Seção de discos logo abaixo
        linha = self._grade_sistema + (len(d.sistema) + COLUNAS - 1) // COLUNAS
        if self._linha_discos != linha:
            self._lbl_discos.grid(row=linha, column=0, columnspan=COLUNAS, sticky="w",
                                  padx=12, pady=(16, 6))
            self._linha_discos = linha

        vistos = set()
        for i, info in enumerate(d.discos):
            vistos.add(info.chave)
            card = self._cards_discos.get(info.chave)
            if card is None:
                if novos >= CARDS_POR_VEZ:
                    self.after(15, lambda: self._mostrar(d, erro))
                    return
                novos += 1
                card = CardInfo(self.conteudo, com_barra=True)
                self._cards_discos[info.chave] = card
            card.grid(row=linha + 1 + i // COLUNAS, column=i % COLUNAS,
                      sticky="nsew", padx=8, pady=8)
            card.atualizar(info.titulo, info.valor, info.detalhe, info.nivel, info.progresso)
        for chave in list(self._cards_discos):
            if chave not in vistos:  # disco removido
                self._cards_discos.pop(chave).destroy()

    # ------------------------------------------- tempo ligado em tempo real
    def _tick_uptime(self):
        self.after(1000, self._tick_uptime)
        if self.app.pagina_atual not in (None, getattr(self, "chave_pagina", None)) or self.app.state() == "iconic":
            return       # ninguém está vendo: não atualiza
        card = self._cards.get("uptime")
        if card is not None:
            card.definir_valor(diagnostico.formatar_tempo(diagnostico.segundos_ligado()))
