"""Componentes visuais do monitor, compartilhados pelo Dashboard e pelas abas de hardware.
Todos leves: textos são tk.Label, gráficos são uma linha num tk.Canvas."""

import math
import time
import tkinter as tk

import customtkinter as ctk

from ui import tema
from ui.card_tweak import caixa, texto

PREFIXO_SITUACAO = {"indisponivel": "indisponível", "suspenso": "suspenso", "erro": "erro",
                    "sem_leitura": "sem leitura"}
COR_SITUACAO = {"indisponivel": "#5F7196", "suspenso": tema.AMBAR, "erro": tema.VERMELHO, "sem_leitura": "#5F7196"}


def formatar(v, d) -> str:
    if isinstance(v, float):
        return f"{v:.{d.casas}f}".replace(".", ",")
    return str(v)


class CardVivo(ctk.CTkFrame):
    """Cartão genérico de um grupo de métricas (CPU, RAM, GPU, disco, rede...)."""

    def __init__(self, master, titulo: str, defs: list, largura: int):
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=12, border_width=1, border_color=tema.BORDA)
        self.defs = defs
        self.principal = next((d for d in defs if d.principal), defs[0])
        self.grafico = next((d for d in defs if d.grafico), None)
        self._textos: dict[str, tuple] = {}
        texto(self, titulo, 12, "bold", tema.CIANO, wraplength=max(160, largura - 30)).pack(
            fill="x", padx=14, pady=(12, 0))
        linha = caixa(self)
        linha.pack(fill="x", padx=14)
        self._lbl_val = texto(linha, "—", 24, "bold", tema.TEXTO)
        self._lbl_val.pack(side="left")
        texto(linha, self.principal.unidade, 13, "normal", tema.TEXTO_SEC).pack(side="left", padx=(4, 0), pady=(8, 0))
        self._lbl_tit = texto(self, self.principal.titulo, 11, wraplength=max(160, largura - 30))
        self._lbl_tit.pack(fill="x", padx=14)
        self._cv_grafico = None
        if self.grafico:
            self._cv_grafico = tk.Canvas(self, height=42, bg=tema.PAINEL, highlightthickness=0, bd=0)
            self._cv_grafico.pack(fill="x", padx=12, pady=(4, 2))
            self._linha = self._cv_grafico.create_line(0, 0, 0, 0, fill=tema.DESTAQUE, width=2)
            texto(self, f"últimos 60 s · {self.grafico.titulo.lower()}", 10).pack(fill="x", padx=14)
        self._sec: dict[str, tk.Label] = {}
        for d in defs:
            if d is self.principal:
                continue
            l = texto(self, "", 11, wraplength=max(160, largura - 30))
            l.pack(fill="x", padx=14)
            self._sec[d.id] = l
        tk.Frame(self, height=10, bg=tema.PAINEL).pack()

    def _set(self, lbl, chave, txt, cor):
        if self._textos.get(chave) != (txt, cor):
            lbl.configure(text=txt, fg=cor)
            self._textos[chave] = (txt, cor)

    def atualizar(self, valores, monitor):
        v = valores.get(self.principal.id)
        if v and v.disponivel and not isinstance(v.valor, list):
            self._set(self._lbl_val, "val", formatar(v.valor, self.principal), tema.TEXTO)
            self._set(self._lbl_tit, "tit", self.principal.titulo, tema.TEXTO_SEC)
        else:
            sit = v.situacao if v else "sem_leitura"
            self._set(self._lbl_val, "val", "—", tema.TEXTO_SEC)
            self._set(self._lbl_tit, "tit", f"{self.principal.titulo}: {PREFIXO_SITUACAO.get(sit, sit)} — "
                                            f"{v.motivo if v else '?'}", COR_SITUACAO.get(sit, tema.TEXTO_SEC))
        for d in self.defs:
            lbl = self._sec.get(d.id)
            if lbl is None:
                continue
            x = valores.get(d.id)
            if x is None or isinstance(x.valor, list):
                txt, cor = "", tema.TEXTO_SEC
            elif x.disponivel:
                txt, cor = f"{d.titulo}: {formatar(x.valor, d)} {d.unidade}".rstrip(), tema.TEXTO_SEC
            else:
                txt = f"{d.titulo}: {PREFIXO_SITUACAO.get(x.situacao, x.situacao)} ({x.motivo})"
                cor = COR_SITUACAO.get(x.situacao, "#5F7196")
            self._set(lbl, d.id, txt, cor)
        if self._cv_grafico is not None:
            desenhar_linha(self._cv_grafico, self._linha, [v for _t, v in monitor.serie(self.grafico.id)[-60:]],
                           self.grafico.escala_max, 60)


def desenhar_linha(canvas, item, valores, escala_max, n_total):
    w, h = canvas.winfo_width(), int(canvas.cget("height"))
    if w < 10 or len(valores) < 2:
        canvas.coords(item, 0, 0, 0, 0)
        return
    topo = escala_max or max(1.0, max(valores) * 1.15)
    passo = (w - 2) / max(1, n_total - 1)
    desloc = (n_total - len(valores)) * passo
    coords = []
    for i, v in enumerate(valores):
        coords += [desloc + i * passo + 1, h - 2 - min(max(v, 0), topo) / topo * (h - 4)]
    canvas.coords(item, *coords)


class BarrasNucleos(tk.Canvas):
    """Uso de cada núcleo lógico em barras verticais."""

    def __init__(self, master, altura=70):
        super().__init__(master, height=altura, bg=tema.PAINEL, highlightthickness=0, bd=0)
        self._barras = []

    def atualizar(self, usos: list[float] | None):
        w, h = self.winfo_width(), int(self.cget("height"))
        if not usos or w < 20:
            return
        if len(self._barras) != len(usos):
            self.delete("all")
            self._barras = [(self.create_rectangle(0, 0, 0, 0, fill=tema.BORDA, width=0),
                             self.create_rectangle(0, 0, 0, 0, fill=tema.DESTAQUE, width=0)) for _ in usos]
        larg = w / len(usos)
        for i, (u, (fundo, barra)) in enumerate(zip(usos, self._barras)):
            x0, x1 = i * larg + 2, (i + 1) * larg - 2
            self.coords(fundo, x0, 2, x1, h - 2)
            topo = h - 2 - (h - 4) * min(max(u, 0), 100) / 100
            self.coords(barra, x0, topo, x1, h - 2)
            self.itemconfigure(barra, fill=tema.AMBAR if u >= 90 else tema.DESTAQUE)


def _teto_redondo(v: float) -> float:
    """Topo de escala "redondo" (1, 2, 2,5, 5 x 10^k) para os rótulos do eixo ficarem limpos."""
    if v <= 0:
        return 1.0
    pot = 10 ** math.floor(math.log10(v))
    return next(m * pot for m in (1, 2, 2.5, 5, 10) if m * pot >= v)


def _num_eixo(v: float) -> str:
    return (f"{v:.0f}" if v >= 10 or v == int(v) else f"{v:.1f}").replace(".", ",")


class GraficoHistorico(ctk.CTkFrame):
    """Histórico de uma métrica num período, feito para ser lido de relance:

    • eixo do tempo real (início → agora) e escala com valores;
    • linha forte = média do intervalo; linha clara = PICO do intervalo (picos nunca somem);
    • o maior pico do período é marcado com valor e horário;
    • trechos sem dados (app fechado) ficam em branco, sem ligar pontos distantes;
    • passar o mouse mostra horário, média e pico daquele ponto.
    """
    ALTURA, ESQ, DIR, TOPO, BASE = 150, 46, 10, 18, 20
    COR_PICO = "#3D6FA8"

    def __init__(self, master, titulo: str, unidade: str = "%", escala_max=None, casas: int = 1):
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=10)
        self._unidade, self._escala, self._casas = unidade, escala_max, casas
        topo = caixa(self, tema.PAINEL)
        topo.pack(fill="x", padx=14, pady=(10, 0))
        texto(topo, titulo + (f"  ({unidade})" if unidade else ""), 12, "bold", tema.TEXTO).pack(side="left")
        for txt, cor in (("●  maior pico", tema.AMBAR), ("━  pico do intervalo", self.COR_PICO), ("━  média", tema.CIANO)):
            texto(topo, txt, 10, "bold", cor).pack(side="right", padx=(12, 0))
        self._cv = tk.Canvas(self, height=self.ALTURA, bg=tema.PAINEL, highlightthickness=0, bd=0)
        self._cv.pack(fill="x", padx=8, pady=(4, 2))
        self._rodape = texto(self, "Carregando…", 10, wraplength=900)
        self._rodape.pack(fill="x", padx=14, pady=(0, 10))
        self._dados: tuple | None = None
        self._pontos: list[tuple[float, tuple]] = []
        self._cv.bind("<Configure>", lambda _e: self._desenhar())
        self._cv.bind("<Motion>", self._mouse)
        self._cv.bind("<Leave>", self._sair)

    # ------------------------------------------------------------ formatação
    def _fmt(self, v: float) -> str:
        return f"{v:.{self._casas}f}".replace(".", ",") + (f" {self._unidade}" if self._unidade else "")

    @staticmethod
    def _hora(t: float, periodo_s: int) -> str:
        return time.strftime("%d/%m %H:%M" if periodo_s > 86400 else "%H:%M", time.localtime(t))

    # ------------------------------------------------------------ dados
    def mostrar(self, linhas: list[tuple], periodo_s: int, balde_s: int = 60, agora: float | None = None):
        self._dados = (list(linhas), periodo_s, balde_s, agora or time.time())
        if not linhas:
            self._rodape.configure(text="Ainda sem dados neste período: o histórico é gravado por minuto enquanto "
                                        "o Dashboard ou uma aba de hardware está aberta.", fg=tema.TEXTO_SEC)
        else:
            n = len(linhas)
            media = sum(m for _t, m, _mi, _ma in linhas) / n
            t_pico, _m, _mi, pico = max(linhas, key=lambda x: x[3])
            cobertura = min(100.0, n * balde_s / periodo_s * 100)
            self._rodape.configure(
                text=f"Média do período {self._fmt(media)} · maior pico {self._fmt(pico)} em "
                     f"{self._hora(t_pico, 2 * 86400)} · dados em {cobertura:.0f}% do período "
                     "(só grava com o monitor aberto; trechos vazios = app fechado).",
                fg=tema.TEXTO_SEC)
        self._desenhar()

    def mensagem(self, txt: str):
        self._rodape.configure(text=txt, fg=tema.AMBAR)

    # ------------------------------------------------------------ desenho
    def _desenhar(self):
        cv = self._cv
        cv.delete("all")
        w, h = cv.winfo_width(), self.ALTURA
        if w < 120 or self._dados is None:
            return
        linhas, periodo_s, balde_s, agora = self._dados
        x0, x1, y0, y1 = self.ESQ, w - self.DIR, self.TOPO, h - self.BASE
        inicio = agora - periodo_s
        escala = self._escala or _teto_redondo(max((ma for *_r, ma in linhas), default=1.0) * 1.1)

        def X(t):
            return x0 + (t + balde_s / 2 - inicio) / periodo_s * (x1 - x0)

        def Y(v):
            return y1 - min(max(v, 0), escala) / escala * (y1 - y0)

        fonte = (tema.FONTE_FAMILIA, 8)
        for frac in (0, 0.5, 1):                                     # escala
            y = Y(escala * frac)
            cv.create_line(x0, y, x1, y, fill=tema.BORDA, dash=(2, 3) if frac else ())
            cv.create_text(x0 - 6, y, text=_num_eixo(escala * frac), anchor="e", fill=tema.TEXTO_SEC, font=fonte)
        for i in range(5):                                           # tempo
            t = inicio + periodo_s * i / 4
            x = x0 + (x1 - x0) * i / 4
            cv.create_line(x, y1, x, y1 + 3, fill=tema.BORDA)
            cv.create_text(x, y1 + 11, text="agora" if i == 4 else self._hora(t, periodo_s),
                           anchor="e" if i == 4 else ("w" if i == 0 else "center"), fill=tema.TEXTO_SEC, font=fonte)
        self._pontos = []
        if not linhas:
            cv.create_text((x0 + x1) / 2, (y0 + y1) / 2, text="sem dados neste período", fill=tema.TEXTO_SEC,
                           font=(tema.FONTE_FAMILIA, 10))
            return
        # trechos contínuos (um buraco maior que 2 intervalos = app fechado: não liga os pontos)
        trechos, atual = [], [linhas[0]]
        for a, b in zip(linhas, linhas[1:]):
            if b[0] - a[0] > 2 * balde_s:
                trechos.append(atual)
                atual = []
            atual.append(b)
        trechos.append(atual)
        for tr in trechos:
            for indice, cor, larg in ((3, self.COR_PICO, 1), (1, tema.CIANO, 2)):
                if len(tr) == 1:
                    x, y = X(tr[0][0]), Y(tr[0][indice])
                    cv.create_oval(x - 2, y - 2, x + 2, y + 2, fill=cor, outline="")
                else:
                    coords = [c for p in tr for c in (X(p[0]), Y(p[indice]))]
                    cv.create_line(*coords, fill=cor, width=larg)
        self._pontos = [(X(p[0]), p) for p in linhas]
        t_pico, _m, _mi, pico = max(linhas, key=lambda x: x[3])     # maior pico do período
        xp, yp = X(t_pico), Y(pico)
        cv.create_oval(xp - 4, yp - 4, xp + 4, yp + 4, fill=tema.AMBAR, outline="")
        rotulo = f"pico {self._fmt(pico)} · {self._hora(t_pico, periodo_s)}"
        ancora = "sw" if xp < (x0 + x1) / 2 else "se"
        cv.create_text(xp + (6 if ancora == "sw" else -6), max(yp - 4, y0 + 8), text=rotulo, anchor=ancora,
                       fill=tema.AMBAR, font=(tema.FONTE_FAMILIA, 9, "bold"), tags="rotulo_pico")

    def _sair(self, _e=None):
        self._cv.delete("dica")
        self._cv.itemconfigure("rotulo_pico", state="normal")

    def _mouse(self, e):
        self._cv.delete("dica")
        self._cv.itemconfigure("rotulo_pico", state="normal")
        if not self._pontos or self._dados is None:
            return
        x, p = min(self._pontos, key=lambda xp: abs(xp[0] - e.x))
        if abs(x - e.x) > 25:
            return
        self._cv.itemconfigure("rotulo_pico", state="hidden")     # a dica ocupa o mesmo espaço
        _l, periodo_s, balde_s, _a = self._dados
        y0, y1 = self.TOPO, self.ALTURA - self.BASE
        self._cv.create_line(x, y0, x, y1, fill=tema.TEXTO_SEC, dash=(1, 2), tags="dica")
        fim = p[0] + balde_s
        txt = (f"{self._hora(p[0], periodo_s)}–{time.strftime('%H:%M', time.localtime(fim))}  "
               f"média {self._fmt(p[1])} · pico {self._fmt(p[3])} · mín {self._fmt(p[2])}")
        w = self._cv.winfo_width()
        item = self._cv.create_text(min(max(x, 8), w - 8), y0 - 2, text=txt, anchor="n" if 160 < x < w - 160 else
                                    ("nw" if x <= 160 else "ne"), fill=tema.TEXTO, font=(tema.FONTE_FAMILIA, 9),
                                    tags="dica")
        bx = self._cv.bbox(item)
        if bx:
            fundo = self._cv.create_rectangle(bx[0] - 4, bx[1] - 2, bx[2] + 4, bx[3] + 2, fill=tema.FUNDO,
                                              outline=tema.BORDA, tags="dica")
            self._cv.tag_lower(fundo, item)

class Tabela(tk.Frame):
    """Tabela simples e leve (tk.Label em grade)."""

    def __init__(self, master, colunas: list[str], larguras: list[int] | None = None, fundo=tema.PAINEL):
        super().__init__(master, bg=fundo)
        self._fundo, self._linhas = fundo, []
        for c, nome in enumerate(colunas):
            texto(self, nome, 11, "bold", tema.CIANO, fundo).grid(row=0, column=c, sticky="w", padx=(8, 12), pady=(6, 2))
            if larguras:
                self.grid_columnconfigure(c, minsize=larguras[c])

    def preencher(self, linhas: list[list], cores: list[str | None] | None = None):
        for w in self._linhas:
            w.destroy()
        self._linhas = []
        for r, linha in enumerate(linhas, start=1):
            for c, valor in enumerate(linha):
                cor = (cores[r - 1] if cores and cores[r - 1] else tema.TEXTO_SEC) if c else tema.TEXTO
                l = texto(self, str(valor), 11, "normal", cor, self._fundo, wraplength=420)
                l.grid(row=r, column=c, sticky="w", padx=(8, 12), pady=1)
                self._linhas.append(l)
