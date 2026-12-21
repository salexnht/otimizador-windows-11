"""Aba Reparos: um cartão por conserto (quando usar, o que faz, tempo, reinício) e o botão Executar.
Nada roda ao abrir a aba."""

import threading

import customtkinter as ctk

from core import contexto, reparos
from ui import tema
from ui.base import Pagina
from ui.card_tweak import caixa, selo, texto
from ui.dialogos import DialogoProgresso, informar, perguntar


class _CardReparo(ctk.CTkFrame):
    def __init__(self, master, r: reparos.Reparo, ao_executar):
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=12, border_width=1, border_color=tema.BORDA)
        self.grid_columnconfigure(0, weight=1)
        topo = caixa(self)
        topo.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 0))
        texto(topo, r.nome, 15, "bold", tema.TEXTO).pack(side="left")
        selo(topo, r.tempo, tema.CIANO, tema.FUNDO).pack(side="left", padx=(10, 0))
        if r.requer_reinicio:
            selo(topo, "⟳ Requer reinício", tema.AMBAR, tema.AMBAR_FUNDO).pack(side="left", padx=(6, 0))
        if r.requer_admin:
            selo(topo, "Administrador", tema.TEXTO_SEC, tema.FUNDO).pack(side="left", padx=(6, 0))
        self._textos = [texto(self, r.quando, 12, "normal", tema.TEXTO)]
        self._textos[0].grid(row=1, column=0, sticky="ew", padx=16, pady=(4, 0))
        # detalhes técnicos só quando pedidos
        self._det = [texto(self, "O que faz: " + r.o_que_faz)]
        if r.aviso:
            self._det.append(texto(self, "⚠ " + r.aviso, 12, "normal", tema.AMBAR))
        self._lnk = texto(self, "▸  Ver detalhes", 11, "bold", tema.CIANO, cursor="hand2")
        self._lnk.grid(row=2, column=0, sticky="w", padx=16, pady=(6, 12))
        self._lnk.bind("<Button-1>", lambda _e: self._alternar())
        self._aberto = False
        self._textos += self._det
        self.botao = ctk.CTkButton(self, text="Executar", width=110, height=32, corner_radius=8,
                                   font=tema.fonte(12, "bold"), fg_color=tema.DESTAQUE,
                                   hover_color=tema.DESTAQUE_HOVER, command=lambda: ao_executar(r))
        self.botao.grid(row=0, column=1, rowspan=3, sticky="e", padx=16, pady=14)
        self._largura = 0
        self.bind("<Configure>", self._ajustar, add="+")

    def _alternar(self):
        self._aberto = not self._aberto
        for i, t in enumerate(self._det, start=3):
            if self._aberto:
                t.grid(row=i, column=0, sticky="ew", padx=16, pady=(0, 6))
            else:
                t.grid_remove()
        self._lnk.configure(text="▾  Ocultar detalhes" if self._aberto else "▸  Ver detalhes")

    def _ajustar(self, ev):
        if abs(ev.width - self._largura) < 8:
            return
        self._largura = ev.width
        for t in self._textos:
            t.configure(wraplength=max(300, ev.width - 190))


class PaginaReparos(Pagina):
    titulo = "Reparos"
    subtitulo = "Consertos comuns do Windows. Use só quando algo estiver com problema; um de cada vez."

    def montar(self):
        self._ocupado = False
        self.conteudo.grid_columnconfigure(0, weight=1)
        self._cards = {}
        for i, r in enumerate(reparos.REPAROS):
            c = _CardReparo(self.conteudo, r, self.executar)
            c.grid(row=i, column=0, sticky="ew", padx=8, pady=6)
            self._cards[r.id] = c

    def _travar(self, sim: bool):
        self._ocupado = sim
        for c in self._cards.values():
            c.botao.configure(state="disabled" if sim else "normal")

    def executar(self, r: reparos.Reparo):
        if self._ocupado:
            return
        simular = contexto.simular()
        if r.requer_admin and not simular and not self.app.admin:
            informar(self, "Administrador necessário",
                     "Este reparo precisa do app aberto como administrador. Feche e abra pelo Otimizador.exe "
                     "(aceite o pedido do Windows).")
            return
        passos = "\n".join(f"•  {p.descricao}" for p in r.passos)
        txt = (f"{r.o_que_faz}\n\n{passos}\n\nTempo: {r.tempo}."
               + ("\nDepois será preciso reiniciar o PC." if r.requer_reinicio else "")
               + (f"\n\n⚠ {r.aviso}" if r.aviso else "")
               + ("\n\nMODO SIMULAÇÃO: nada será executado, só registrado." if simular else ""))
        if not perguntar(self, r.nome, txt, "Simular" if simular else "Executar", "Cancelar"):
            return
        self._travar(True)
        dlg = DialogoProgresso(self, simular, r.nome)
        em_ui = self.app.na_ui
        admin = self.app.admin

        def trabalho():
            try:
                res, erro = reparos.executar(r, lambda i, n, t: em_ui(dlg.progresso, i, n, t), admin=admin), None
            except Exception as e:
                res, erro = None, e
            em_ui(self._terminou, dlg, r, res, erro)
        threading.Thread(target=trabalho, daemon=True).start()

    def _terminou(self, dlg, r, res, erro):
        self._travar(False)
        if erro is not None:
            dlg.concluir_linhas("Erro inesperado", tema.VERMELHO, [(False, r.nome, str(erro))])
            return
        simular = contexto.simular()
        if simular:
            titulo, cor = "Simulação concluída — nada foi executado", tema.AMBAR
        elif res.ok:
            titulo, cor = "Concluído", tema.VERDE
        else:
            titulo, cor = "Concluído com falhas (veja abaixo)", tema.AMBAR
        if r.requer_reinicio and not simular and res.ok:
            ctk.CTkLabel(dlg._rod, text="⟳ Reinicie para concluir", font=tema.fonte(12, "bold"),
                         text_color=tema.CIANO).pack(side="left")
            dlg.botao(dlg._rod, "Reiniciar agora", dlg._reiniciar).pack(side="right", padx=(10, 0))
        dlg.concluir_linhas(titulo, cor, res.linhas)
