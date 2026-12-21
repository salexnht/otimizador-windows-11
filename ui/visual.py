"""Desenhos com degradê feitos UMA vez num tk.Canvas (sem imagens, sem animação, sem custo em repouso):
logo, ícones redondos e o anel do painel."""

import math
import tkinter as tk

from ui import tema


def _rgb(c: str):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def misturar(a: str, b: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


def grad(t: float) -> str:
    return misturar(tema.GRAD_INICIO, tema.GRAD_FIM, t)


def _px(v: float) -> int:
    return max(1, round(v * tema.ESCALA))


def _forma(cv, w, h, raio, circulo=False):
    """Preenche um quadrado arredondado (ou círculo) com degradê diagonal, linha a linha."""
    for y in range(h):
        if circulo:
            r = w / 2
            dy = abs(y + 0.5 - r)
            dx = r - math.sqrt(max(0.0, r * r - dy * dy))
        else:
            dy = max(0.0, raio - y - 0.5, y + 0.5 - (h - raio))
            dx = raio - math.sqrt(max(0.0, raio * raio - dy * dy)) if dy else 0.0
        x0, x1 = dx, w - dx
        if x1 > x0:
            cv.create_line(x0, y, x1, y, fill=grad((y / h) * 0.7 + 0.15))


def logo(master, fundo: str, tamanho: int = 42) -> tk.Canvas:
    t = _px(tamanho)
    cv = tk.Canvas(master, width=t, height=t, bg=fundo, highlightthickness=0, bd=0)
    _forma(cv, t, t, t * 0.26)
    cv.create_text(t / 2, t / 2, text="⚡", fill="#FFFFFF", font=tema.fonte_tk(round(tamanho * 0.45), "bold"))
    return cv


def icone(master, simbolo: str, fundo: str, tamanho: int = 46) -> tk.Canvas:
    t = _px(tamanho)
    cv = tk.Canvas(master, width=t, height=t, bg=fundo, highlightthickness=0, bd=0)
    _forma(cv, t, t, 0, circulo=True)
    cv.create_text(t / 2, t / 2, text=simbolo, fill="#FFFFFF", font=tema.fonte_tk(round(tamanho * 0.38), "bold"))
    return cv


def _cor_anel(pos: float, fase: float) -> str:
    return grad(0.5 - 0.5 * math.cos(2 * math.pi * (pos + fase)))


def girar(cv: tk.Canvas, fase: float, brilho: float = 0.0) -> None:
    """Um quadro da animação: o degradê dá a volta no anel (fase 0..1). brilho clareia (0..1).
    Só recolore os arcos que já existem — nada é criado nem apagado."""
    n = len(cv._arcos)
    for i, item in enumerate(cv._arcos):
        cor = _cor_anel(i / n, fase)
        cv.itemconfigure(item, outline=misturar(cor, "#FFFFFF", brilho) if brilho else cor)


def anel(master, fundo: str, tamanho: int = 300) -> tk.Canvas:
    """Anel em degradê com halo suave; o centro fica livre para texto e botão."""
    t = _px(tamanho)
    cv = tk.Canvas(master, width=t, height=t, bg=fundo, highlightthickness=0, bd=0)
    c = t / 2
    # halo: círculos concêntricos do fundo até um azul-marinho um pouco mais claro
    for i in range(14):
        r = c - i * t * 0.006
        cv.create_oval(c - r, c - r, c + r, c + r, outline="",
                       fill=misturar(fundo, "#18204A", (i + 1) / 14))
    esp = t * 0.075
    r = c - t * 0.12
    passos = 144
    cv._arcos = []
    for i in range(passos):
        ini = 90 - i * 360 / passos            # começa no topo, sentido horário
        cv._arcos.append(cv.create_arc(c - r, c - r, c + r, c + r, start=ini, extent=-(360 / passos + 0.8),
                                       style="arc", outline=_cor_anel(i / passos, 0.0), width=esp))
    ri = r - esp / 2 - t * 0.02
    cv.create_oval(c - ri, c - ri, c + ri, c + ri, outline="", fill=fundo)
    ri2 = ri - t * 0.045
    cv.create_oval(c - ri2, c - ri2, c + ri2, c + ri2, outline=misturar(fundo, tema.BORDA, 0.8), width=1)
    return cv
