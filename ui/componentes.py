"""Componentes visuais reutilizáveis."""

import customtkinter as ctk

from ui import tema

COR_NIVEL = {
    "ok": tema.VERDE,
    "info": tema.CIANO,
    "aviso": tema.AMBAR,
    "risco": tema.VERMELHO,
    "indisponivel": tema.TEXTO_SEC,
}


class CardInfo(ctk.CTkFrame):
    """Card de leitura: título pequeno, valor grande, detalhe e barra opcional."""

    def __init__(self, master, titulo: str = "", com_barra: bool = False):
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=12,
                         border_width=1, border_color=tema.BORDA)

        topo = ctk.CTkFrame(self, fg_color="transparent")
        topo.pack(fill="x", padx=18, pady=(14, 0))
        self._indicador = ctk.CTkFrame(topo, width=8, height=8, corner_radius=4,
                                       fg_color=tema.TEXTO_SEC)
        self._indicador.pack(side="left", padx=(0, 8))
        self._titulo = ctk.CTkLabel(topo, text=titulo.upper(), font=tema.fonte(11, "bold"),
                                    text_color=tema.TEXTO_SEC, anchor="w")
        self._titulo.pack(side="left", fill="x")

        self._valor = ctk.CTkLabel(self, text="…", font=tema.fonte(22, "bold"),
                                   text_color=tema.TEXTO, anchor="w")
        self._valor.pack(fill="x", padx=18, pady=(4, 0))

        self._barra = None
        if com_barra:
            self._barra = ctk.CTkProgressBar(self, height=8, corner_radius=4,
                                             fg_color=tema.BORDA, progress_color=tema.DESTAQUE)
            self._barra.set(0)
            self._barra.pack(fill="x", padx=18, pady=(8, 0))

        self._detalhe = ctk.CTkLabel(self, text="", font=tema.fonte(12),
                                     text_color=tema.TEXTO_SEC, anchor="w", justify="left",
                                     wraplength=300)
        self._detalhe.pack(fill="x", padx=18, pady=(6, 14))
        self.bind("<Configure>", self._ajustar_quebra)

    def _ajustar_quebra(self, evento):
        self._detalhe.configure(wraplength=max(160, evento.width - 40))

    def atualizar(self, titulo: str, valor: str, detalhe: str, nivel: str,
                  progresso: float | None = None):
        cor = COR_NIVEL.get(nivel, tema.CIANO)
        self._titulo.configure(text=titulo.upper())
        self._indicador.configure(fg_color=cor)
        self._valor.configure(text=valor,
                              text_color=tema.TEXTO_SEC if nivel == "indisponivel" else tema.TEXTO)
        self._detalhe.configure(text=detalhe)
        if self._barra is not None and progresso is not None:
            self._barra.set(max(0.0, min(1.0, progresso)))
            # A barra fica azul no normal e muda de cor só em aviso/risco
            self._barra.configure(progress_color=cor if nivel in ("aviso", "risco") else tema.DESTAQUE)

    def definir_valor(self, valor: str):
        self._valor.configure(text=valor)
