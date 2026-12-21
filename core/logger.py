"""Log em data/log.txt.

Formato de cada linha:
    2026-11-17 14:03:22 | REAL      | Modo de Jogo | antigo → novo | OK | detalhe opcional
"""

import json
import os
import threading
from datetime import datetime

from core import contexto

_lock = threading.Lock()


def caminho_log() -> str:
    return os.path.join(contexto.pasta_dados(), "log.txt")


def _agora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _tag() -> str:
    return "SIMULAÇÃO" if contexto.simular() else "REAL     "


def _fmt(valor) -> str:
    if valor is None:
        return "(não existe)"
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False)
    # Uma linha por registro: quebras de linha (\r\n) e espaços repetidos viram um espaço
    return " ".join(str(valor).split())


def _escrever(linha: str) -> None:
    with _lock:
        with open(caminho_log(), "a", encoding="utf-8") as f:
            f.write(linha + "\n")


def registrar(funcao: str, antigo, novo, ok: bool, detalhe: str = "") -> None:
    """Registra uma alteração (valor antigo → novo, sucesso/erro)."""
    status = "OK" if ok else "ERRO"
    linha = f"{_agora()} | {_tag()} | {funcao} | {_fmt(antigo)} → {_fmt(novo)} | {status}"
    if detalhe:
        linha += f" | {_fmt(detalhe)}"
    _escrever(linha)


def info(funcao: str, mensagem: str) -> None:
    """Registra um evento que não é uma alteração (início do app, ponto de restauração...)."""
    _escrever(f"{_agora()} | {_tag()} | {funcao} | {_fmt(mensagem)}")


def ler_linhas(ultimas: int | None = None) -> list[str]:
    arq = caminho_log()
    if not os.path.exists(arq):
        return []
    with _lock:
        with open(arq, encoding="utf-8", errors="replace") as f:
            linhas = [l.rstrip("\n") for l in f]
    return linhas[-ultimas:] if ultimas else linhas
