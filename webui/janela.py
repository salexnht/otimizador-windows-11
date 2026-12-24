"""Abre a janela da interface nova (WebView2) com a pasta web/ e a ponte webui.ponte.Api."""

import os
import sys

NOME_APP = "Otimizador Windows 11"


def pasta_web() -> str:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "web")


LARGURA, ALTURA = 1280, 820
MINIMO = (1040, 680)


def _area_util() -> tuple[float, float, float, float] | None:
    """Área útil do monitor principal (sem a barra de tarefas), em pixels lógicos: (x, y, largura, altura)."""
    try:
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
            return None
        try:
            escala = ctypes.windll.user32.GetDpiForSystem() / 96 or 1
        except AttributeError:
            escala = 1
        return r.left / escala, r.top / escala, (r.right - r.left) / escala, (r.bottom - r.top) / escala
    except Exception:
        return None


def geometria(area=None) -> dict:
    """Tamanho que cabe na tela (notebook com zoom de 125–150% não tem 820 px de altura livres) e posição no
    centro da área útil. Sem conseguir ler a tela: tamanho padrão e o Windows centraliza."""
    area = area if area is not None else _area_util()
    if not area:
        return {"width": LARGURA, "height": ALTURA, "min_size": MINIMO}
    ax, ay, aw, ah = area
    w = int(min(LARGURA, aw * 0.94))
    h = int(min(ALTURA, ah * 0.94))
    minimo = (min(MINIMO[0], w), min(MINIMO[1], h))
    return {"width": w, "height": h, "min_size": minimo,
            "x": int(ax + (aw - w) / 2), "y": int(ay + (ah - h) / 2)}


def abrir(simular: bool, admin: bool, aba_inicial: str | None = None, diagnostico: bool = True,
          depurar: bool = False) -> None:
    import webview
    from webview.platforms import winforms
    if not winforms.is_chromium:
        # Sem o WebView2 o pywebview usaria o motor do Internet Explorer, que não roda esta interface:
        # o chamador abre a interface clássica.
        raise RuntimeError("WebView2 não encontrado neste PC")
    from webui.ponte import Api

    api = Api(admin=admin, diagnostico=diagnostico)
    url = os.path.join(pasta_web(), "index.html")
    if aba_inicial:
        url += "#" + {"dashboard": "painel"}.get(aba_inicial, aba_inicial)
    janela = webview.create_window(
        NOME_APP + ("  —  MODO SIMULAÇÃO" if simular else ""), url=url, js_api=api,
        background_color="#070A16", text_select=False, **geometria())
    janela.events.closing += lambda: api._desligar()
    webview.start(api._ligar, janela, debug=depurar, private_mode=True)
