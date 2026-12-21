"""Verificação de privilégios de administrador e relançamento com elevação (UAC)."""

import ctypes
import os
import subprocess
import sys

# Código de retorno do ShellExecuteW: valores <= 32 indicam erro.
# 5 = SE_ERR_ACCESSDENIED (usuário recusou o UAC).
_SE_ERR_ACCESSDENIED = 5


def eh_admin() -> bool:
    """True se o processo atual está rodando como administrador."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relancar_como_admin() -> str:
    """Relança este script com 'runas' (pede UAC).

    Retorna:
        "ok"       -> nova instância elevada foi iniciada (o chamador deve encerrar)
        "recusado" -> usuário recusou o UAC
        "erro"     -> outra falha
    """
    if getattr(sys, "frozen", False):   # Otimizador.exe: relança o próprio .exe
        params = subprocess.list2cmdline(sys.argv[1:])
        pasta = os.path.dirname(os.path.abspath(sys.executable))
    else:
        script = os.path.abspath(sys.argv[0])
        params = subprocess.list2cmdline([script, *sys.argv[1:]])
        pasta = os.path.dirname(script)

    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, params, pasta, 1  # SW_SHOWNORMAL
    )
    if ret > 32:
        return "ok"
    if ret == _SE_ERR_ACCESSDENIED:
        return "recusado"
    return "erro"


def mostrar_erro(titulo: str, mensagem: str) -> None:
    """Caixa de mensagem nativa do Windows (funciona antes da UI existir)."""
    MB_ICONERROR = 0x10
    ctypes.windll.user32.MessageBoxW(None, mensagem, titulo, MB_ICONERROR)
