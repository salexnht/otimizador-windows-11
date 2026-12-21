"""Paleta e fontes do aplicativo (tema escuro azul-marinho com destaque índigo/violeta)."""

# Cores base
FUNDO = "#0B0F1E"
LATERAL = "#121831"
PAINEL = "#141A30"
PAINEL_HOVER = "#1C2442"
PAINEL_ESCURO = "#0F1428"
BORDA = "#252E50"
DESTAQUE = "#6A5CF6"
DESTAQUE_HOVER = "#5A4BE3"
CIANO = "#86A4FF"
TEXTO = "#EEF1FF"
TEXTO_SEC = "#8E97BA"

# Degradê dos destaques (azul -> violeta)
GRAD_INICIO = "#4C8DFF"
GRAD_FIM = "#A64DF5"

# Estados
AMBAR = "#FFB020"
AMBAR_FUNDO = "#3A2A08"
VERMELHO = "#FF4D5E"
VERMELHO_FUNDO = "#3A0E16"
VERDE = "#2ECC71"

FONTE_FAMILIA = "Segoe UI"


def fonte(tamanho: int = 13, peso: str = "normal"):
    """Tupla de fonte compatível com CustomTkinter."""
    return (FONTE_FAMILIA, tamanho, peso)


# Escala de pixels usada pelos widgets tk puros (o CustomTkinter
# aplica a sua sozinho); a janela atualiza este valor ao abrir.
ESCALA = 1.0


def fonte_tk(tamanho: int = 13, peso: str = "normal"):
    """Fonte para widgets tk puros, no mesmo tamanho visual dos widgets CustomTkinter."""
    return (FONTE_FAMILIA, -abs(round(tamanho * ESCALA)), peso)


# Fontes prontas
FONTE_TITULO = (FONTE_FAMILIA, 26, "bold")
FONTE_SUBTITULO = (FONTE_FAMILIA, 13, "normal")
FONTE_NAV = (FONTE_FAMILIA, 13, "normal")
FONTE_NAV_ATIVA = (FONTE_FAMILIA, 13, "bold")
FONTE_PEQUENA = (FONTE_FAMILIA, 11, "normal")
