"""PresentMon: localizar · validar · instalar (download) · selecionar manualmente · remover.

Regras (docs/etapa5a_plano.md, seção 2):
• Nada é baixado sem o seu "Instalar" (instalar(confirmado=True)); nunca atualiza sozinho.
• Só versões da tabela VERSOES_VALIDADAS (versão, URL oficial, tamanho exato, SHA-256). Versão nova =
  mudança de código depois de validada.
• Download por HTTPS para um ".parcial", calculando o SHA-256 enquanto baixa; aborta se passar do
  tamanho esperado ou do tempo. Depois confere SHA-256 E assinatura digital válida da Intel. Qualquer
  divergência → apaga o parcial e NADA é executado.
• Pasta gerenciada: data/ferramentas/presentmon/ (executável, aviso de licença, manifesto.json).
  Remover apaga só o que o manifesto lista. Nada no PATH, nenhum serviço.
• Seleção manual: aceita se o SHA-256 estiver na lista validada; se não estiver, aceita um executável
  com assinatura válida da Intel, com o aviso "versão não validada por nós" (decisão do usuário,
  13/12/2026) — as colunas do CSV são conferidas em toda captura. O arquivo manual fica onde está e
  nunca é apagado pelo app.
• Antes de CADA captura o SHA-256 é conferido de novo (arquivo trocado/removido depois → não roda).

Verificação feita em 13/12/2026 com o arquivo oficial (baixado uma vez, com autorização, e apagado):
980.320 bytes; SHA-256 igual ao publicado pelo GitHub; Authenticode "Valid", assinante
"CN=Intel Corporation, O=Intel Corporation, S=California, C=US", emissor "Sectigo Public Code Signing
CA R36". O arquivo não tem informações de versão (VersionInfo vazio): a versão vem da tabela.
"""

import hashlib
import http.client
import json
import os
import re
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime

from core import contexto, logger, sistema
from core.banco_seguro import sha256_arquivo


@dataclass(frozen=True)
class VersaoValidada:
    versao: str
    url: str
    nome_arquivo: str
    tamanho: int
    sha256: str
    url_licenca: str


VERSOES_VALIDADAS = {
    "2.6.0": VersaoValidada(
        "2.6.0",
        "https://github.com/GameTechDev/PresentMon/releases/download/v2.6.0/PresentMon-2.6.0-x64.exe",
        "PresentMon-2.6.0-x64.exe", 980_320,
        "b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af",
        "https://raw.githubusercontent.com/GameTechDev/PresentMon/v2.6.0/LICENSE.txt"),
}
VERSAO_PADRAO = "2.6.0"
PAGINA_OFICIAL = "https://github.com/GameTechDev/PresentMon/releases/tag/v2.6.0"
FINALIDADE = "medir FPS, tempo de quadro e travadas dos jogos (captura sob demanda, 60 s)"
# Assinante exigido (campos do certificado). O emissor (autoridade) pode mudar quando a Intel renovar
# o certificado; o assinante, não.
ASSINANTE_ESPERADO = {"CN": "Intel Corporation", "O": "Intel Corporation"}

PASTA_REL = os.path.join("ferramentas", "presentmon")
MANIFESTO = "manifesto.json"
ARQ_LICENCA = "LICENSE-PresentMon.txt"
TAMANHO_MAX_MANUAL = 64 * 1024 * 1024
TAMANHO_MAX_LICENCA = 64 * 1024
TEMPO_TOTAL_S = 120
TEMPO_LEITURA_S = 20

_PERMITIR_HTTP_LOCAL = False      # só os testes ligam: servidor local 127.0.0.1 sem HTTPS


class PresentMonIndisponivel(Exception):
    """Não há PresentMon utilizável (o texto explica o motivo para o usuário)."""


@dataclass
class Assinatura:
    status: str = ""
    assinante: str = ""
    emissor: str = ""
    impressao: str = ""
    valida_intel: bool = False
    motivo: str = ""


@dataclass
class Estado:
    disponivel: bool = False
    origem: str | None = None            # "download" | "manual"
    caminho: str | None = None
    versao: str | None = None            # None = não identificada (manual fora da lista)
    sha256: str | None = None
    validado: bool = False               # SHA na lista validada
    motivo: str = ""
    avisos: list = field(default_factory=list)
    depende: tuple = ("captura de FPS", "tempo de quadro", "travadas")


@dataclass
class Pronto:
    """PresentMon conferido e pronto para UMA captura."""
    comando: list
    versao: str | None
    sha256: str | None
    validado: bool
    caminho: str = ""
    avisos: list = field(default_factory=list)


@dataclass
class ResultadoOperacao:
    ok: bool
    motivo: str = ""
    estado: Estado | None = None
    detalhes: dict = field(default_factory=dict)


# ===================================================================== caminhos e manifesto
def pasta() -> str:
    return os.path.join(contexto.pasta_dados(), PASTA_REL)


def _caminho_manifesto() -> str:
    return os.path.join(pasta(), MANIFESTO)


def ler_manifesto() -> dict | None:
    try:
        with open(_caminho_manifesto(), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else None
    except (OSError, ValueError):
        return None


def _gravar_manifesto(m: dict):
    os.makedirs(pasta(), exist_ok=True)
    tmp = _caminho_manifesto() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _caminho_manifesto())


def _dentro_da_pasta(caminho: str) -> bool:
    base = os.path.normcase(os.path.abspath(pasta())) + os.sep
    return os.path.normcase(os.path.abspath(caminho)).startswith(base)


def versao_por_sha(sha: str) -> VersaoValidada | None:
    return next((v for v in VERSOES_VALIDADAS.values() if v.sha256 == sha.lower()), None)


# ===================================================================== assinatura digital
def _campos_dn(dn: str) -> dict:
    """'CN=Intel Corporation, O=Intel Corporation, S=California' -> {'CN': ..., 'O': ..., 'S': ...}"""
    saida = {}
    for m in re.finditer(r'(?:^|,)\s*([A-Za-z]+)=("(?:[^"]|"")*"|[^,]*)', dn or ""):
        v = m.group(2).strip()
        if v.startswith('"') and v.endswith('"'):
            v = v[1:-1].replace('""', '"')
        saida.setdefault(m.group(1).upper(), v)
    return saida


def avaliar_assinatura(status: str, assinante: str, emissor: str = "", impressao: str = "") -> Assinatura:
    """Regra pura (testável): assinatura válida E assinante = Intel Corporation."""
    a = Assinatura(status or "", assinante or "", emissor or "", impressao or "")
    campos = _campos_dn(a.assinante)
    if a.status != "Valid":
        a.motivo = {"NotSigned": "o arquivo não tem assinatura digital",
                    "HashMismatch": "a assinatura não confere com o conteúdo (arquivo alterado)",
                    "NotTrusted": "a assinatura não é de uma autoridade confiável"}.get(
            a.status, f"assinatura digital inválida ({a.status or 'sem resposta'})")
    elif any(campos.get(k) != v for k, v in ASSINANTE_ESPERADO.items()):
        a.motivo = f"assinado por outro emissor ({campos.get('CN') or a.assinante or 'desconhecido'}), não pela Intel"
    else:
        a.valida_intel = True
    return a


def verificar_assinatura(caminho: str) -> Assinatura:
    """Authenticode pelo próprio Windows (Get-AuthenticodeSignature). Só leitura."""
    script = (f"$s = Get-AuthenticodeSignature -LiteralPath {sistema.aspas_ps(caminho)}; "
              "[pscustomobject]@{Status=[string]$s.Status; Assinante=[string]$s.SignerCertificate.Subject; "
              "Emissor=[string]$s.SignerCertificate.Issuer; Impressao=[string]$s.SignerCertificate.Thumbprint} "
              "| ConvertTo-Json -Compress")
    s = sistema.powershell(script, timeout=60)
    if not s.ok:
        return Assinatura(motivo=f"não foi possível verificar a assinatura: {s.texto()[:200]}")
    try:
        d = json.loads(s.out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return Assinatura(motivo="resposta inesperada ao verificar a assinatura")
    return avaliar_assinatura(d.get("Status"), d.get("Assinante"), d.get("Emissor"), d.get("Impressao"))


def _verificador(verificar):
    return verificar or verificar_assinatura


# ===================================================================== localizar / conferir
def localizar() -> Estado:
    """Estado atual (confere a existência e o SHA-256 do executável registrado)."""
    m = ler_manifesto()
    if not m or not m.get("executavel"):
        return Estado(motivo="PresentMon não instalado")
    caminho = m["executavel"]
    e = Estado(origem=m.get("origem"), caminho=caminho, versao=m.get("versao"), sha256=m.get("sha256"),
               validado=bool(m.get("validado")))
    if not os.path.isfile(caminho):
        e.motivo = ("o executável do PresentMon não foi encontrado (pode ter sido removido ou bloqueado por um "
                    f"antivírus): {caminho}")
        return e
    try:
        atual = sha256_arquivo(caminho)
    except OSError as ex:
        e.motivo = f"não foi possível ler o executável (antivírus bloqueando?): {ex}"
        return e
    if atual != (m.get("sha256") or "").lower():
        e.motivo = ("o executável do PresentMon mudou desde a instalação/seleção (SHA-256 diferente); por "
                    "segurança ele não será executado")
        return e
    if not e.validado:
        e.avisos.append("versão não validada por nós (assinada pela Intel); as colunas do CSV serão conferidas")
    e.disponivel = True
    return e


def preparar_para_captura() -> Pronto:
    """Confere de novo (SHA-256) e devolve o comando. Lança PresentMonIndisponivel com o motivo."""
    e = localizar()
    if not e.disponivel:
        raise PresentMonIndisponivel(e.motivo)
    return Pronto([e.caminho], e.versao, e.sha256, e.validado, e.caminho, list(e.avisos))


# ===================================================================== download
class _ErroDownload(Exception):
    pass


def _conferir_url(url: str):
    u = urllib.parse.urlparse(url)
    if u.scheme == "https":
        return
    if _PERMITIR_HTTP_LOCAL and u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"):
        return
    raise _ErroDownload(f"endereço recusado (só HTTPS): {url}")


def baixar(url: str, destino: str, tamanho_esperado: int | None, tamanho_max: int,
           tempo_total: float = TEMPO_TOTAL_S, tempo_leitura: float = TEMPO_LEITURA_S, progresso=None) -> str:
    """Baixa para `destino` calculando o SHA-256. Aborta (e apaga) se passar do tamanho ou do tempo.
    Devolve o SHA-256. Lança _ErroDownload com o motivo."""
    _conferir_url(url)
    h = hashlib.sha256()
    recebido = 0
    inicio = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "OtimizadorW11"})
        with urllib.request.urlopen(req, timeout=tempo_leitura) as r:
            _conferir_url(r.geturl())                         # redirecionamentos também só por HTTPS
            declarado = r.headers.get("Content-Length")
            if declarado and declarado.isdigit() and int(declarado) > tamanho_max:
                raise _ErroDownload(f"o servidor anunciou {int(declarado)} bytes, mais que o esperado ({tamanho_max})")
            with open(destino, "wb") as f:
                while True:
                    if time.monotonic() - inicio > tempo_total:
                        raise _ErroDownload(f"tempo esgotado ({tempo_total:.0f} s)")
                    bloco = r.read(64 * 1024)
                    if not bloco:
                        break
                    recebido += len(bloco)
                    if recebido > tamanho_max:
                        raise _ErroDownload(f"o arquivo passou do tamanho esperado ({tamanho_max} bytes)")
                    h.update(bloco)
                    f.write(bloco)
                    if progresso:
                        progresso(recebido, tamanho_esperado)
    except _ErroDownload:
        _apagar(destino)
        raise
    except (OSError, ValueError, http.client.HTTPException) as e:   # URLError, HTTPError, timeout,
        # conexão recusada, IncompleteRead (servidor cortou antes do tamanho anunciado)
        _apagar(destino)
        motivo = "tempo esgotado" if "timed out" in str(e).lower() else str(getattr(e, "reason", e))
        raise _ErroDownload(f"falha no download: {motivo}") from e
    if tamanho_esperado is not None and recebido != tamanho_esperado:
        _apagar(destino)
        raise _ErroDownload(f"download incompleto ou diferente: {recebido} bytes (esperado {tamanho_esperado})")
    return h.hexdigest()


def _apagar(caminho: str):
    try:
        if os.path.exists(caminho):
            os.remove(caminho)
    except OSError:
        pass


def info_instalacao(versao: str = VERSAO_PADRAO) -> dict:
    """O que mostrar ANTES do 'Instalar' (versão, tamanho, origem e finalidade)."""
    v = VERSOES_VALIDADAS[versao]
    return {"versao": v.versao, "arquivo": v.nome_arquivo, "tamanho_bytes": v.tamanho,
            "tamanho_texto": f"{v.tamanho / 2**20:.1f} MB".replace(".", ","), "origem": v.url,
            "pagina": PAGINA_OFICIAL, "finalidade": FINALIDADE, "sha256": v.sha256,
            "licenca": "MIT (Copyright Intel Corporation)"}


def instalar(confirmado: bool, versao: str = VERSAO_PADRAO, progresso=None, verificar=None,
             tempo_total: float = TEMPO_TOTAL_S, tempo_leitura: float = TEMPO_LEITURA_S) -> ResultadoOperacao:
    """Baixa e instala a versão validada. Só roda com confirmado=True (o "Instalar" do usuário)."""
    if not confirmado:
        raise ValueError("a instalação do PresentMon precisa da confirmação do usuário")
    v = VERSOES_VALIDADAS[versao]
    if contexto.simular():
        logger.registrar("PresentMon (instalar)", None, v.versao, True, "modo simulação: nada foi baixado")
        return ResultadoOperacao(False, "modo simulação: nada foi baixado", localizar())
    atual = localizar()
    if atual.disponivel and atual.origem == "download" and atual.sha256 == v.sha256:
        return ResultadoOperacao(True, "já instalado", atual)
    os.makedirs(pasta(), exist_ok=True)
    final = os.path.join(pasta(), v.nome_arquivo)
    parcial = final + ".parcial"
    _apagar(parcial)
    try:
        sha = baixar(v.url, parcial, v.tamanho, v.tamanho, tempo_total, tempo_leitura, progresso)
    except _ErroDownload as e:
        logger.registrar("PresentMon (instalar)", None, v.versao, False, str(e))
        return ResultadoOperacao(False, f"{e}. Nada foi instalado; tente de novo ou selecione o arquivo "
                                        "manualmente.", localizar())
    if sha != v.sha256:
        _apagar(parcial)
        motivo = ("o arquivo baixado não confere com o validado (SHA-256 diferente; possível arquivo adulterado). "
                  "Ele foi apagado e nada foi executado.")
        logger.registrar("PresentMon (instalar)", None, v.versao, False, motivo)
        return ResultadoOperacao(False, motivo, localizar(), {"sha_recebido": sha})
    a = _verificador(verificar)(parcial)
    if not a.valida_intel:
        _apagar(parcial)
        motivo = f"assinatura digital recusada: {a.motivo}. O arquivo foi apagado e nada foi executado."
        logger.registrar("PresentMon (instalar)", None, v.versao, False, motivo)
        return ResultadoOperacao(False, motivo, localizar(), {"assinatura": asdict(a)})
    os.replace(parcial, final)
    lic, aviso_lic = _baixar_licenca(v, tempo_leitura)
    _gravar_manifesto({"gerenciado_pelo_otimizador": True, "origem": "download", "versao": v.versao,
                       "executavel": final, "sha256": v.sha256, "validado": True, "url": v.url,
                       "data": datetime.now().isoformat(timespec="seconds"), "assinatura": asdict(a),
                       "arquivos": [os.path.basename(final), os.path.basename(lic)]})
    logger.registrar("PresentMon (instalar)", None, v.versao, True, f"SHA-256 e assinatura conferidos; {final}")
    estado = localizar()
    if aviso_lic:
        estado.avisos.append(aviso_lic)
    return ResultadoOperacao(True, "instalado e conferido", estado)


def _baixar_licenca(v: VersaoValidada, tempo_leitura: float) -> tuple[str, str]:
    """Guarda o aviso de licença ao lado do executável. Falhar aqui não impede o uso."""
    destino = os.path.join(pasta(), ARQ_LICENCA)
    try:
        baixar(v.url_licenca, destino, None, TAMANHO_MAX_LICENCA, 30, tempo_leitura)
        return destino, ""
    except _ErroDownload as e:
        with open(destino, "w", encoding="utf-8") as f:
            f.write(f"PresentMon {v.versao} — Licença MIT, Copyright Intel Corporation.\n"
                    f"O texto completo não pôde ser baixado ({e}).\nVeja: {v.url_licenca}\n")
        return destino, "o texto da licença não pôde ser baixado; ficou um aviso com o endereço"


# ===================================================================== seleção manual e remoção
def selecionar_manual(caminho: str, verificar=None) -> ResultadoOperacao:
    """Usa um executável que você já tem. Ele fica onde está e nunca é apagado pelo app."""
    caminho = os.path.abspath(caminho)
    if not os.path.isfile(caminho):
        return ResultadoOperacao(False, f"arquivo não encontrado: {caminho}", localizar())
    if not caminho.lower().endswith(".exe"):
        return ResultadoOperacao(False, "escolha o executável de console do PresentMon (.exe)", localizar())
    if os.path.getsize(caminho) > TAMANHO_MAX_MANUAL:
        return ResultadoOperacao(False, "arquivo grande demais para ser o PresentMon de console", localizar())
    sha = sha256_arquivo(caminho)
    v = versao_por_sha(sha)
    a = _verificador(verificar)(caminho)
    avisos = []
    if v is None:
        if not a.valida_intel:
            return ResultadoOperacao(False, f"recusado: não está na lista validada e {a.motivo}", localizar(),
                                     {"assinatura": asdict(a)})
        avisos.append("versão não validada por nós (assinada pela Intel); as colunas do CSV serão conferidas")
    _gravar_manifesto({"gerenciado_pelo_otimizador": False, "origem": "manual",
                       "versao": v.versao if v else None, "executavel": caminho, "sha256": sha,
                       "validado": v is not None, "data": datetime.now().isoformat(timespec="seconds"),
                       "assinatura": asdict(a), "arquivos": []})
    logger.registrar("PresentMon (seleção manual)", None, caminho, True,
                     f"versão {v.versao if v else 'não validada'}; SHA-256 {sha}")
    return ResultadoOperacao(True, "selecionado", localizar(), {"avisos": avisos})


def remover() -> ResultadoOperacao:
    """Apaga SÓ os arquivos listados no manifesto (dentro da pasta gerenciada) e o manifesto."""
    m = ler_manifesto()
    if not m:
        return ResultadoOperacao(True, "nada instalado", localizar())
    apagados, mantidos = [], []
    for nome in m.get("arquivos") or []:
        p = os.path.join(pasta(), os.path.basename(str(nome)))
        if not _dentro_da_pasta(p):
            mantidos.append(p)
            continue
        if os.path.isfile(p):
            os.remove(p)
            apagados.append(p)
    os.remove(_caminho_manifesto())
    if m.get("origem") == "manual":
        motivo = "seleção esquecida; o arquivo escolhido não foi tocado"
    else:
        motivo = "removido"
    logger.registrar("PresentMon (remover)", m.get("versao"), None, True, f"{motivo}; apagados: {apagados}")
    return ResultadoOperacao(True, motivo, localizar(), {"apagados": apagados, "mantidos": mantidos})
