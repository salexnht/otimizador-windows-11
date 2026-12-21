"""Execução de comandos externos (sc, powercfg, PowerShell) sem abrir janelas."""

import subprocess
from dataclasses import dataclass

CREATE_NO_WINDOW = 0x08000000


@dataclass
class Saida:
    rc: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.rc == 0

    def texto(self) -> str:
        return (self.out.strip() + "\n" + self.err.strip()).strip()


def executar(args: list[str], timeout: int = 120, encoding: str = "oem") -> Saida:
    """Roda um executável. Programas de console do Windows usam a codepage OEM."""
    try:
        p = subprocess.run(
            args, capture_output=True, timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return Saida(p.returncode,
                     p.stdout.decode(encoding, errors="replace"),
                     p.stderr.decode(encoding, errors="replace"))
    except subprocess.TimeoutExpired:
        return Saida(-1, "", f"Tempo esgotado ({timeout}s): {' '.join(args)}")
    except OSError as e:
        return Saida(-1, "", f"Falha ao executar {args[0]}: {e}")


def powershell(script: str, timeout: int = 180) -> Saida:
    """Roda um script no Windows PowerShell 5.1 com saída em UTF-8."""
    prefixo = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$ProgressPreference = 'SilentlyContinue'; "
        "$ErrorActionPreference = 'Stop'; "
    )
    return executar(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-Command", prefixo + script],
        timeout=timeout, encoding="utf-8",
    )


def aspas_ps(texto: str) -> str:
    """Escapa um texto para uso entre aspas simples no PowerShell."""
    return "'" + texto.replace("'", "''") + "'"
