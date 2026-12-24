"""Atualizar o Otimizador a partir das releases do GitHub (botão "Procurar atualização").

Só age quando a pessoa clica: nada roda sozinho em segundo plano.
  1. verificar() ... lê a release mais nova (API pública do GitHub) e compara com core.versao.VERSAO;
  2. baixar() ...... baixa o instalador da release para a pasta temporária e confere o arquivo
                     (tamanho, cabeçalho de executável e o SHA-256 que o GitHub publica);
  3. instalar() .... abre o instalador em modo silencioso. Ele fecha o Otimizador, atualiza a instalação
                     (mesmo AppId, então substitui a versão antiga) e abre o app de novo.

Cópia portátil ou código-fonte: o instalador iria para Arquivos de Programas, então o botão só abre a página
da release para baixar à mão. Modo simulação: verifica de verdade, mas não baixa nem instala.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

from core import contexto, logger
from core.versao import VERSAO

REPOSITORIO = "salexnht/otimizador-windows-11"
API_ULTIMA = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
PAGINA_RELEASES = f"https://github.com/{REPOSITORIO}/releases/latest"
AGENTE = f"Otimizador-Windows-11/{VERSAO}"
TIMEOUT_S = 20
# /NOCLOSEAPPLICATIONS: o próprio instalador espera o app sair (o fechamento automático do Windows travava).
PARAMETROS_INSTALADOR = ["/SILENT", "/SP-", "/NOCANCEL", "/NOCLOSEAPPLICATIONS", "/ATUALIZAR"]


class ErroAtualizacao(Exception):
    pass


# ------------------------------------------------------------------ versões
def _numeros(versao: str) -> tuple[int, ...]:
    """'v2.10' → (2, 10). Texto sem número → ()."""
    return tuple(int(x) for x in re.findall(r"\d+", str(versao or "")))


def e_mais_nova(remota: str, local: str = VERSAO) -> bool:
    a, b = _numeros(remota), _numeros(local)
    if not a:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def instalado() -> bool:
    """Só a cópia instalada (exe em Arquivos de Programas) se atualiza sozinha."""
    return bool(getattr(sys, "frozen", False)) and contexto._instalado(contexto.PASTA_APP)


# ------------------------------------------------------------------ 1. verificar
def _ler_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read().decode("utf-8"))


def _instalador(assets: list) -> dict | None:
    for a in assets or []:
        nome = str(a.get("name") or "")
        if nome.lower().endswith(".exe") and "instalar" in nome.lower():
            return a
    return None


def verificar() -> dict:
    """Release mais nova do GitHub × versão aberta. Nunca lança: erro vira {'erro': texto}."""
    base = {"atual": VERSAO, "instalado": instalado(), "simular": contexto.simular(), "pagina": PAGINA_RELEASES}
    try:
        rel = _ler_json(API_ULTIMA)
    except Exception as e:
        logger.info("Atualização", f"não foi possível consultar o GitHub: {e}")
        return {**base, "erro": "Não consegui falar com o GitHub. Confira a internet e tente de novo."}
    versao = str(rel.get("tag_name") or rel.get("name") or "").lstrip("vV")
    asset = _instalador(rel.get("assets"))
    digest = str((asset or {}).get("digest") or "")
    out = {**base, "versao": versao, "nova": e_mais_nova(versao), "titulo": rel.get("name") or f"Versão {versao}",
           "notas": (rel.get("body") or "").strip()[:4000], "publicada": rel.get("published_at"),
           "pagina": rel.get("html_url") or PAGINA_RELEASES}
    if asset:
        out["arquivo"] = {"nome": asset.get("name"), "url": asset.get("browser_download_url"),
                          "tamanho": asset.get("size"),
                          "sha256": digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else None}
    logger.info("Atualização", f"GitHub: versão {versao or '?'} (aberta: {VERSAO})"
                               + (" — há uma versão nova" if out["nova"] else ""))
    return out


# ------------------------------------------------------------------ 2. baixar
def pasta_download() -> str:
    return os.path.join(tempfile.gettempdir(), "Otimizador-atualizacao")


def baixar(arquivo: dict, progresso=None) -> str:
    """Baixa o instalador e confere. Devolve o caminho do .exe. Lança ErroAtualizacao se algo não bater."""
    url, nome = arquivo.get("url"), os.path.basename(str(arquivo.get("nome") or "instalador.exe"))
    if not url or not str(url).startswith("https://github.com/"):
        raise ErroAtualizacao("Endereço de download inesperado.")
    tamanho = int(arquivo.get("tamanho") or 0)
    destino_pasta = pasta_download()
    os.makedirs(destino_pasta, exist_ok=True)
    destino = os.path.join(destino_pasta, nome)
    parcial = destino + ".baixando"
    h = hashlib.sha256()
    lidos = 0
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r, open(parcial, "wb") as f:
            total = tamanho or int(r.headers.get("Content-Length") or 0)
            while True:
                bloco = r.read(256 * 1024)
                if not bloco:
                    break
                f.write(bloco)
                h.update(bloco)
                lidos += len(bloco)
                if progresso and total:
                    progresso(min(lidos / total, 1.0))
    except OSError as e:
        raise ErroAtualizacao(f"O download falhou: {e}") from e
    if tamanho and lidos != tamanho:
        raise ErroAtualizacao(f"O arquivo veio incompleto ({lidos} de {tamanho} bytes).")
    with open(parcial, "rb") as f:
        if f.read(2) != b"MZ":
            raise ErroAtualizacao("O arquivo baixado não é um instalador do Windows.")
    esperado = arquivo.get("sha256")
    if esperado and h.hexdigest() != esperado:
        raise ErroAtualizacao("O arquivo baixado não confere com o publicado no GitHub (SHA-256 diferente).")
    os.replace(parcial, destino)
    logger.info("Atualização", f"instalador baixado e conferido: {nome} ({lidos} bytes"
                               + (", SHA-256 confere)" if esperado else ")"))
    return destino


# ------------------------------------------------------------------ 3. instalar
def ambiente_limpo() -> dict:
    """Ambiente sem as variáveis do PyInstaller: herdadas, fariam o Otimizador novo usar a pasta temporária
    (já apagada) deste."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("_PYI_")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def instalar(caminho: str) -> None:
    """Abre o instalador (ele fecha o Otimizador, atualiza e abre de novo). Quem chama fecha a janela."""
    if not os.path.isfile(caminho):
        raise ErroAtualizacao("Instalador não encontrado.")
    logger.info("Atualização", f"abrindo o instalador: {os.path.basename(caminho)}")
    try:
        subprocess.Popen([caminho, *PARAMETROS_INSTALADOR], close_fds=True, env=ambiente_limpo())
    except OSError as e:
        if getattr(e, "winerror", None) != 740:        # 740 = precisa de administrador: pede pelo UAC
            raise ErroAtualizacao(f"Não consegui abrir o instalador: {e}") from e
        import ctypes
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", caminho, " ".join(PARAMETROS_INSTALADOR), None, 1)
        if r <= 32:
            raise ErroAtualizacao("O Windows não deixou abrir o instalador (permissão de administrador negada).")
