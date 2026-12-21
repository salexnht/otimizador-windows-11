"""Formatação de valores para exibição (padrão brasileiro: vírgula decimal)."""


def formatar_bytes(n: float) -> str:
    """1536 → '1,5 KB'... B e KB sem casas decimais; MB, GB e TB com uma casa."""
    n = float(n or 0)
    for un in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or un == "TB":
            txt = f"{n:.0f} {un}" if un in ("B", "KB") else f"{n:.1f} {un}"
            return txt.replace(".", ",")
        n /= 1024
    return str(n)  # inalcançável
