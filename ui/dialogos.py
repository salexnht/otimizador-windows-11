"""Janelas modais: pergunta, confirmação de alterações e progresso."""

import customtkinter as ctk

from core import backup
from core.aplicador import APLICAR
from core.sistema import executar
from ui import tema
from ui.card_tweak import RISCO


class _Modal(ctk.CTkToplevel):
    def __init__(self, master, titulo: str, largura: int, altura: int):
        super().__init__(master)
        self.title(titulo)
        self.configure(fg_color=tema.FUNDO)
        self.resizable(True, True)
        self.minsize(min(largura, 480), min(altura, 260))
        raiz = master.winfo_toplevel()
        raiz.update_idletasks()
        x = raiz.winfo_rootx() + (raiz.winfo_width() - largura) // 2
        y = raiz.winfo_rooty() + (raiz.winfo_height() - altura) // 3
        self.geometry(f"{largura}x{altura}+{max(0, x)}+{max(0, y)}")
        self.transient(raiz)
        self.protocol("WM_DELETE_WINDOW", self._fechar_x)
        self.after(80, self._focar)

    def _focar(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass

    def _fechar_x(self):
        self.destroy()

    def botao(self, master, texto, comando, estilo="primario"):
        cores = {
            "primario": (tema.DESTAQUE, tema.DESTAQUE_HOVER, tema.TEXTO, 0),
            "perigo": (tema.VERMELHO, "#D93A4A", tema.TEXTO, 0),
            "secundario": (tema.PAINEL, tema.PAINEL_HOVER, tema.TEXTO, 1),
        }[estilo]
        return ctk.CTkButton(master, text=texto, command=comando, height=38, corner_radius=8,
                             font=tema.fonte(13, "bold"), fg_color=cores[0], hover_color=cores[1],
                             text_color=cores[2], border_width=cores[3], border_color=tema.BORDA)


# ------------------------------------------------------------------ perguntar
class _Pergunta(_Modal):
    def __init__(self, master, titulo, texto, sim, nao, perigo):
        super().__init__(master, titulo, 560, 300)
        self.resposta = False
        cor = tema.VERMELHO if perigo else tema.CIANO
        ctk.CTkLabel(self, text=("⚠  " if perigo else "") + titulo, font=tema.fonte(17, "bold"),
                     text_color=cor, anchor="w").pack(fill="x", padx=24, pady=(22, 8))
        ctk.CTkLabel(self, text=texto, font=tema.fonte(13), text_color=tema.TEXTO, anchor="nw",
                     justify="left", wraplength=500).pack(fill="both", expand=True, padx=24)
        rod = ctk.CTkFrame(self, fg_color="transparent")
        rod.pack(fill="x", padx=24, pady=18)
        if sim:
            self.botao(rod, sim, self._sim, "perigo" if perigo else "primario").pack(side="right")
        self.botao(rod, nao, self.destroy, "secundario").pack(side="right", padx=(0, 10))

    def _sim(self):
        self.resposta = True
        self.destroy()


def perguntar(master, titulo, texto, sim="Sim", nao="Não", perigo=False) -> bool:
    d = _Pergunta(master, titulo, texto, sim, nao, perigo)
    master.wait_window(d)
    return d.resposta


def informar(master, titulo, texto):
    d = _Pergunta(master, titulo, texto, None, "OK", False)
    master.wait_window(d)


# ------------------------------------------------------------- confirmação
class _Confirmacao(_Modal):
    def __init__(self, master, mudancas, simular: bool):
        super().__init__(master, "Confirmar alterações", 760, 620)
        self.resposta = False
        n = len(mudancas)
        ctk.CTkLabel(self, text=f"Confirmar {n} alteração(ões)", font=tema.fonte(20, "bold"),
                     text_color=tema.TEXTO, anchor="w").pack(fill="x", padx=24, pady=(20, 2))
        sub = ("MODO SIMULAÇÃO — nada será alterado de verdade; tudo será apenas registrado no log."
               if simular else
               "Antes de aplicar será criado um ponto de restauração. O valor original de cada item "
               "é salvo em data/backup.json.")
        ctk.CTkLabel(self, text=sub, font=tema.fonte(12),
                     text_color=tema.AMBAR if simular else tema.TEXTO_SEC, anchor="w",
                     justify="left", wraplength=700).pack(fill="x", padx=24, pady=(0, 10))

        lista = ctk.CTkScrollableFrame(self, fg_color=tema.PAINEL, corner_radius=10,
                                       scrollbar_button_color=tema.BORDA)
        lista.pack(fill="both", expand=True, padx=24)
        backups = backup.listar()
        reinicio = False
        for tweak, aplicar in mudancas:
            self._item(lista, tweak, aplicar, backups.get(tweak.id))
            reinicio |= tweak.requer_reinicio

        if reinicio:
            ctk.CTkLabel(self, text="⟳  Algumas alterações só terão efeito depois de reiniciar o PC.",
                         font=tema.fonte(12, "bold"), text_color=tema.CIANO,
                         anchor="w").pack(fill="x", padx=24, pady=(10, 0))

        rod = ctk.CTkFrame(self, fg_color="transparent")
        rod.pack(fill="x", padx=24, pady=16)
        altos = [t for t, aplicar in mudancas if aplicar and t.risco == "alto"]
        self._btn_ok = self.botao(rod, "Simular alterações" if simular else "Confirmar e aplicar",
                                  self._ok, "perigo" if altos else "primario")
        self._btn_ok.pack(side="right")
        self.botao(rod, "Cancelar", self.destroy, "secundario").pack(side="right", padx=(0, 10))
        if altos:
            self._entendo = ctk.BooleanVar(value=False)
            ctk.CTkCheckBox(rod, text=f"Entendo os riscos ({len(altos)} item(ns) de RISCO ALTO)",
                            variable=self._entendo, command=self._atualizar_ok,
                            font=tema.fonte(12, "bold"), text_color=tema.VERMELHO,
                            fg_color=tema.VERMELHO, hover_color="#D93A4A",
                            border_color=tema.VERMELHO).pack(side="left")
            self._atualizar_ok()

    def _item(self, lista, tweak, aplicar, bkp):
        f = ctk.CTkFrame(lista, fg_color=tema.FUNDO, corner_radius=8)
        f.pack(fill="x", padx=8, pady=5)
        cab = ctk.CTkFrame(f, fg_color="transparent")
        cab.pack(fill="x", padx=12, pady=(10, 2))
        acao, cor_acao = ("APLICAR", tema.DESTAQUE) if aplicar else ("DESFAZER", tema.CIANO)
        ctk.CTkLabel(cab, text=f" {acao} ", font=tema.fonte(11, "bold"), text_color=tema.TEXTO,
                     fg_color=cor_acao, corner_radius=5).pack(side="left")
        ctk.CTkLabel(cab, text=tweak.nome, font=tema.fonte(14, "bold"),
                     text_color=tema.TEXTO).pack(side="left", padx=8)
        txt, cor, fundo = RISCO.get(tweak.risco, RISCO["baixo"])
        ctk.CTkLabel(cab, text=f" {txt} ", font=tema.fonte(11, "bold"), text_color=cor,
                     fg_color=fundo, corner_radius=5).pack(side="left")

        if aplicar:
            linhas = [("•  " + p, tema.TEXTO_SEC) for p in tweak.passos_aplicar()]
            linhas.append(("Consequência: " + tweak.o_que_acontece["efeito_colateral"],
                           tema.VERMELHO if tweak.risco == "alto" else tema.AMBAR))
        else:
            if bkp:
                linhas = [(f"Volta ao valor original salvo pelo app em {bkp['data'].replace('T', ' ')}.",
                           tema.TEXTO_SEC)]
            else:
                linhas = [("Sem backup deste item: volta ao PADRÃO DO WINDOWS.", tema.AMBAR)]
        for texto, cor in linhas:
            ctk.CTkLabel(f, text=texto, font=tema.fonte(12), text_color=cor, anchor="w",
                         justify="left", wraplength=640).pack(fill="x", padx=14, pady=1)
        ctk.CTkFrame(f, height=8, fg_color="transparent").pack()

    def _atualizar_ok(self):
        self._btn_ok.configure(state="normal" if self._entendo.get() else "disabled")

    def _ok(self):
        if hasattr(self, "_entendo") and not self._entendo.get():
            return
        self.resposta = True
        self.destroy()


def confirmar_alteracoes(master, mudancas, simular: bool) -> bool:
    d = _Confirmacao(master, mudancas, simular)
    master.wait_window(d)
    return d.resposta


# ------------------------------------------------------------------ progresso
class DialogoProgresso(_Modal):
    def __init__(self, master, simular: bool, titulo: str = "Aplicando alterações"):
        super().__init__(master, titulo, 640, 460)
        self.simular = simular
        self._rodando = True
        self._titulo = ctk.CTkLabel(self, text=titulo + "…", font=tema.fonte(18, "bold"),
                                    text_color=tema.TEXTO, anchor="w")
        self._titulo.pack(fill="x", padx=24, pady=(22, 10))
        self._barra = ctk.CTkProgressBar(self, height=10, fg_color=tema.BORDA,
                                         progress_color=tema.DESTAQUE)
        self._barra.set(0)
        self._barra.pack(fill="x", padx=24)
        self._lbl = ctk.CTkLabel(self, text="Preparando…", font=tema.fonte(12),
                                 text_color=tema.TEXTO_SEC, anchor="w")
        self._lbl.pack(fill="x", padx=24, pady=(6, 8))
        self._lista = ctk.CTkScrollableFrame(self, fg_color=tema.PAINEL, corner_radius=10)
        self._lista.pack(fill="both", expand=True, padx=24)
        self._rod = ctk.CTkFrame(self, fg_color="transparent")
        self._rod.pack(fill="x", padx=24, pady=16)

    def _fechar_x(self):
        if not self._rodando:  # não deixa fechar no meio
            self.destroy()

    def progresso(self, i: int, total: int, texto: str):
        self._barra.set(i / total if total else 1)
        self._lbl.configure(text=texto)

    def concluir(self, resultados, reiniciar_disponivel: bool):
        self._rodando = False
        if resultados is None:
            self._titulo.configure(text="Cancelado — nada foi alterado", text_color=tema.AMBAR)
            self._lbl.configure(text="")
        else:
            ok = sum(1 for r in resultados if r.resultado.ok)
            total = len(resultados)
            cor = tema.VERDE if ok == total else tema.AMBAR
            prefixo = "Simulação concluída" if self.simular else "Concluído"
            self._titulo.configure(text=f"{prefixo}: {ok} de {total} com sucesso", text_color=cor)
            self._barra.set(1)
            self._lbl.configure(text="Detalhes gravados em data/log.txt")
            for r in resultados:
                icone, c = ("✔", tema.VERDE) if r.resultado.ok else ("✖", tema.VERMELHO)
                verbo = "Aplicar" if r.acao == APLICAR else "Desfazer"
                ctk.CTkLabel(self._lista, text=f"{icone}  {verbo}: {r.tweak.nome}",
                             font=tema.fonte(13, "bold"), text_color=c, anchor="w"
                             ).pack(fill="x", padx=10, pady=(6, 0))
                ctk.CTkLabel(self._lista, text=r.resultado.mensagem, font=tema.fonte(12),
                             text_color=tema.TEXTO_SEC, anchor="w", justify="left",
                             wraplength=540).pack(fill="x", padx=30)
            if reiniciar_disponivel:
                ctk.CTkLabel(self._rod, text="⟳ Reinicie para concluir", font=tema.fonte(12, "bold"),
                             text_color=tema.CIANO).pack(side="left")
                self.botao(self._rod, "Reiniciar agora", self._reiniciar).pack(side="right", padx=(10, 0))
        self.botao(self._rod, "Fechar", self.destroy, "secundario").pack(side="right")

    def concluir_linhas(self, titulo: str, cor: str, linhas: list[tuple[bool, str, str]]):
        """Fim genérico (ex.: limpeza): linhas = [(ok, título, detalhe)]."""
        self._rodando = False
        self._titulo.configure(text=titulo, text_color=cor)
        self._barra.set(1)
        self._lbl.configure(text="Detalhes gravados em data/log.txt")
        for ok, tit, det in linhas:
            icone, c = ("✔", tema.VERDE) if ok else ("✖", tema.VERMELHO)
            ctk.CTkLabel(self._lista, text=f"{icone}  {tit}", font=tema.fonte(13, "bold"),
                         text_color=c, anchor="w").pack(fill="x", padx=10, pady=(6, 0))
            ctk.CTkLabel(self._lista, text=det, font=tema.fonte(12), text_color=tema.TEXTO_SEC,
                         anchor="w", justify="left", wraplength=540).pack(fill="x", padx=30)
        self.botao(self._rod, "Fechar", self.destroy, "secundario").pack(side="right")

    def _reiniciar(self):
        if perguntar(self, "Reiniciar agora?",
                     "O PC será reiniciado em 10 segundos. Salve o que estiver aberto antes.",
                     "Reiniciar", "Cancelar", perigo=True):
            executar(["shutdown", "/r", "/t", "10", "/c", "Otimizador Windows 11: reinício para concluir as alterações"])
            self.destroy()
