"""Abre a janela da interface nova (WebView2) com a pasta web/ e a ponte webui.ponte.Api."""

import os
import sys

NOME_APP = "Otimizador Windows 11"


def pasta_web() -> str:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "web")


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
        width=1280, height=820, min_size=(1040, 680), background_color="#070A16", text_select=False)
    janela.events.closing += lambda: api._desligar()
    webview.start(api._ligar, janela, debug=depurar, private_mode=True)
