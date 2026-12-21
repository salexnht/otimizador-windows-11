"""Limpeza de disco. ATENÇÃO: não tem desfazer — por isso as regras são conservadoras.

- Só mexe dentro das pastas-alvo conhecidas (checagem de segurança no caminho).
- Não segue atalhos de pasta (junctions/links simbólicos).
- Temporários: só arquivos sem modificação há mais de 24 h (os novos podem estar em uso).
- Cache de shaders: só arquivos não atualizados há mais de 30 dias (evita recompilar
  shaders dos jogos que você está jogando = travadinhas na primeira partida).
- Arquivo em uso / sem permissão: é pulado, sem erro.
- Modo simulação: mede e registra o que FARIA, sem apagar nada.
- Cache de download do Windows Update: só arquivos com mais de 10 dias; o serviço NÃO é parado
  (arquivo em uso é pulado). O Windows baixa de novo o que ainda precisar.
- Miniaturas: só os thumbcache_*.db (os que o Explorer está usando são pulados); ele recria.
- Lixeira: pela própria função do Windows (SHEmptyRecycleBin), só com você marcando e confirmando.
- DISM /StartComponentCleanup: remove versões antigas de componentes do Windows Update.
"""

import ctypes
import fnmatch
import os
import stat
import time
from dataclasses import dataclass, field

from core import contexto, logger
from core.formato import formatar_bytes as formatar
from core.sistema import executar

DIA = 86400


@dataclass
class Alvo:
    id: str
    nome: str
    descricao: str
    pastas: list[str]
    idade_min_s: int
    usar_acesso: bool = False      # True = considera também a data do último acesso
    requer_admin: bool = False
    aviso: str = ""
    padroes: tuple = ()            # só arquivos com estes nomes (ex.: "thumbcache_*.db"); vazio = todos
    recursivo: bool = True         # False = só a pasta, sem subpastas
    tipo: str = "pastas"           # "pastas" | "lixeira"


@dataclass
class Medicao:
    arquivos: list[tuple[str, int]] = field(default_factory=list)   # (caminho, bytes)
    bytes_total: int = 0
    ignorados_recentes: int = 0
    bytes_recentes: int = 0
    sem_acesso: int = 0
    pastas_existentes: int = 0
    n_itens: int | None = None     # Lixeira: itens contados pelo Windows (não há lista de arquivos)

    @property
    def n(self) -> int:
        return self.n_itens if self.n_itens is not None else len(self.arquivos)


def _env(v: str) -> str:
    return os.path.expandvars(v)


ALVOS = [
    Alvo("temp_usuario", "Arquivos temporários do usuário (%TEMP%)",
         "Sobras de instaladores, atualizações e programas. Só arquivos com mais de 24 h.",
         [_env(r"%TEMP%")], DIA),
    Alvo("temp_windows", r"Temporários do Windows (C:\Windows\Temp)",
         "Sobras do próprio Windows e de instaladores do sistema. Só arquivos com mais de 24 h.",
         [_env(r"%SystemRoot%\Temp")], DIA, requer_admin=True),
    Alvo("update_download", "Cache de download do Windows Update",
         "Instaladores de atualizações que já foram baixados (costuma ter vários GB). Só arquivos com mais "
         "de 10 dias; o que estiver em uso é pulado.",
         [_env(r"%SystemRoot%\SoftwareDistribution\Download")], 10 * DIA, requer_admin=True,
         aviso="Se alguma atualização ainda estiver pendente, o Windows Update baixa de novo o que precisar."),
    Alvo("miniaturas", "Cache de miniaturas do Explorer",
         "Miniaturas de fotos e vídeos guardadas pelo Explorer (thumbcache). O Explorer recria conforme você "
         "abre as pastas.", [_env(r"%LOCALAPPDATA%\Microsoft\Windows\Explorer")], 0,
         padroes=("thumbcache_*.db",), recursivo=False,
         aviso="As miniaturas das pastas grandes demoram um pouco para aparecer na primeira vez."),
    Alvo("shader_nvidia", "Cache de shaders da NVIDIA (antigo)",
         "Shaders compilados pelos jogos (DXCache/GLCache). Só os não atualizados há mais de 30 dias.",
         [_env(r"%LOCALAPPDATA%\NVIDIA\DXCache"), _env(r"%LOCALAPPDATA%\NVIDIA\GLCache"),
          _env(r"%USERPROFILE%\AppData\LocalLow\NVIDIA\PerDriverVersion\DXCache")],
         30 * DIA, usar_acesso=True,
         aviso="Jogos que não geram shaders novos há mais de um mês podem recompilar na próxima "
               "vez (alguns segundos de carregamento ou pequenas travadas no começo)."),
    Alvo("shader_directx", "Cache de shaders do DirectX (antigo)",
         "Cache de shaders do Windows (D3DSCache). Só os não atualizados há mais de 30 dias.",
         [_env(r"%LOCALAPPDATA%\D3DSCache")], 30 * DIA, usar_acesso=True),
    Alvo("lixeira", "Lixeira", "Esvazia a Lixeira de todas as unidades pela função do próprio Windows.",
         [], 0, aviso="Confira se não há nada que você queira recuperar na Lixeira antes.", tipo="lixeira"),
]

# Trechos que o caminho de uma pasta-alvo PRECISA conter (proteção contra %TEMP% estranho).
_PALAVRAS_SEGURAS = ("\\temp", "\\dxcache", "\\glcache", "\\d3dscache",
                     "\\softwaredistribution\\download", "\\microsoft\\windows\\explorer")


def _pasta_segura(p: str) -> bool:
    p = os.path.normcase(os.path.abspath(p))
    partes = [x for x in p.split(os.sep) if x]
    return len(partes) >= 3 and any(w in p for w in _PALAVRAS_SEGURAS)


def _e_link(entry: os.DirEntry) -> bool:
    try:
        if entry.is_symlink():
            return True
        st = entry.stat(follow_symlinks=False)
        return bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return True


def medir(alvo: Alvo) -> Medicao:
    if alvo.tipo == "lixeira":
        return _medir_lixeira()
    m = Medicao()
    limite = time.time() - alvo.idade_min_s
    for raiz in alvo.pastas:
        if not os.path.isdir(raiz) or not _pasta_segura(raiz):
            continue
        m.pastas_existentes += 1
        pilha = [raiz]
        while pilha:
            atual = pilha.pop()
            try:
                it = os.scandir(atual)
            except OSError:
                m.sem_acesso += 1
                continue
            with it:
                for e in it:
                    try:
                        if _e_link(e):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if alvo.recursivo:
                                pilha.append(e.path)
                            continue
                        if alvo.padroes and not any(fnmatch.fnmatch(e.name.lower(), p) for p in alvo.padroes):
                            continue
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        m.sem_acesso += 1
                        continue
                    uso = max(st.st_mtime, st.st_atime) if alvo.usar_acesso else st.st_mtime
                    if uso > limite:
                        m.ignorados_recentes += 1
                        m.bytes_recentes += st.st_size
                        continue
                    m.arquivos.append((e.path, st.st_size))
                    m.bytes_total += st.st_size
    return m


def _remover_pastas_vazias(raiz: str) -> None:
    for atual, dirs, arqs in os.walk(raiz, topdown=False):
        if os.path.normcase(atual) == os.path.normcase(raiz):
            continue
        try:
            if not os.listdir(atual):
                os.rmdir(atual)
        except OSError:
            pass


@dataclass
class ResultadoLimpeza:
    alvo: Alvo
    apagados: int
    bytes_liberados: int
    falhas: int
    mensagem: str

    @property
    def ok(self) -> bool:
        return True  # falhas = arquivos em uso, esperadas


def limpar(alvo: Alvo, med: Medicao, progresso=lambda f: None) -> ResultadoLimpeza:
    antes = f"{formatar(med.bytes_total)} em {med.n} arquivo(s)"
    if contexto.simular():
        logger.info(alvo.nome, f"[SIMULAÇÃO] faria: apagar {med.n} arquivo(s) ({formatar(med.bytes_total)})")
        logger.registrar(alvo.nome, antes, "nada apagado", True, "simulação")
        return ResultadoLimpeza(alvo, 0, 0, 0, f"Simulado: apagaria {med.n} arquivo(s), "
                                               f"{formatar(med.bytes_total)}. Nada foi apagado.")
    if alvo.tipo == "lixeira":
        return _limpar_lixeira(alvo, med, antes)
    raizes = [os.path.normcase(os.path.abspath(r)) for r in alvo.pastas
              if os.path.isdir(r) and _pasta_segura(r)]
    apagados = liberados = falhas = 0
    total = max(1, med.n)
    for i, (caminho, tam) in enumerate(med.arquivos):
        c = os.path.normcase(os.path.abspath(caminho))
        if not any(c.startswith(r + os.sep) for r in raizes):   # nunca fora da pasta-alvo
            falhas += 1
            continue
        try:
            os.remove(caminho)
            apagados += 1
            liberados += tam
        except OSError:
            try:  # somente leitura → tira o atributo e tenta de novo
                os.chmod(caminho, stat.S_IWRITE)
                os.remove(caminho)
                apagados += 1
                liberados += tam
            except OSError:
                falhas += 1
        if i % 200 == 0:
            progresso(i / total)
    for r in alvo.pastas:
        if alvo.recursivo and os.path.isdir(r) and _pasta_segura(r):
            _remover_pastas_vazias(r)
    msg = f"Liberado {formatar(liberados)} ({apagados} arquivo(s))."
    if falhas:
        msg += f" {falhas} arquivo(s) em uso foram pulados."
    logger.registrar(alvo.nome, antes, f"liberado {formatar(liberados)}", True,
                     f"{apagados} apagados, {falhas} pulados (em uso)")
    return ResultadoLimpeza(alvo, apagados, liberados, falhas, msg)


# ------------------------------------------------------------------ Lixeira
class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]


SHERB_NOCONFIRMATION, SHERB_NOPROGRESSUI, SHERB_NOSOUND = 0x1, 0x2, 0x4


def _consultar_lixeira() -> tuple[int, int]:
    """(bytes, itens) de todas as unidades. Só leitura."""
    info = _SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    hr = ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
    if hr != 0:
        raise OSError(f"o Windows não informou o tamanho da Lixeira (código {hr & 0xFFFFFFFF:#x})")
    return int(info.i64Size), int(info.i64NumItems)


def _esvaziar_lixeira() -> None:
    hr = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI |
                                                  SHERB_NOSOUND)
    if hr != 0 and _consultar_lixeira()[1] != 0:          # já vazia também devolve erro: só conta se sobrou algo
        raise OSError(f"o Windows não esvaziou a Lixeira (código {hr & 0xFFFFFFFF:#x})")


def _medir_lixeira() -> Medicao:
    tam, itens = _consultar_lixeira()
    return Medicao(bytes_total=tam, pastas_existentes=1, n_itens=itens)


def _limpar_lixeira(alvo: Alvo, med: Medicao, antes: str) -> ResultadoLimpeza:
    _esvaziar_lixeira()
    try:
        sobrou = _consultar_lixeira()[0]
    except OSError:
        sobrou = 0
    liberado = max(0, med.bytes_total - sobrou)
    logger.registrar(alvo.nome, antes, f"liberado {formatar(liberado)}", True, f"{med.n} item(ns)")
    return ResultadoLimpeza(alvo, med.n, liberado, 0, f"Lixeira esvaziada: {formatar(liberado)} liberados.")


# ------------------------------------------------------------------ DISM
@dataclass
class AnaliseDism:
    ok: bool
    recomendada: bool | None
    linhas: list[str]
    erro: str = ""


def analisar_dism() -> AnaliseDism:
    """Só leitura: dism /AnalyzeComponentStore (exige admin; leva 1–3 min)."""
    s = executar(["dism.exe", "/Online", "/Cleanup-Image", "/AnalyzeComponentStore",
                  "/English"], timeout=900)
    if not s.ok:
        return AnaliseDism(False, None, [], (s.texto().strip().splitlines() or ["erro"])[-1])
    linhas, recomendada = [], None
    for l in s.out.splitlines():
        if ":" not in l or l.strip().startswith(("Deployment", "Version", "Image Version", "[")):
            continue
        chave, _, valor = l.partition(":")
        chave, valor = chave.strip(), valor.strip()
        if not chave or not valor:
            continue
        if chave.startswith("Component Store Cleanup Recommended"):
            recomendada = valor.lower().startswith("yes")
        traducao = {
            "Windows Explorer Reported Size of Component Store": "Tamanho do repositório (Explorer)",
            "Actual Size of Component Store": "Tamanho real do repositório",
            "Shared with Windows": "Compartilhado com o Windows",
            "Backups and Disabled Features": "Backups e recursos desativados",
            "Cache and Temporary Data": "Cache e dados temporários",
            "Date of Last Cleanup": "Última limpeza",
            "Number of Reclaimable Packages": "Pacotes antigos que podem sair",
            "Component Store Cleanup Recommended": "Limpeza recomendada",
        }
        if chave in traducao:
            valor = {"Yes": "Sim", "No": "Não"}.get(valor, valor)
            linhas.append(f"{traducao[chave]}: {valor}")
    return AnaliseDism(True, recomendada, linhas)


def espaco_livre(unidade: str = "C:\\") -> int:
    livre = ctypes.c_ulonglong()
    ctypes.windll.kernel32.GetDiskFreeSpaceExW(unidade, ctypes.byref(livre), None, None)
    return livre.value


def limpar_dism() -> tuple[bool, str]:
    nome = "DISM: limpeza de componentes"
    if contexto.simular():
        logger.info(nome, "[SIMULAÇÃO] faria: dism /Online /Cleanup-Image /StartComponentCleanup")
        logger.registrar(nome, "componentes antigos", "nada alterado", True, "simulação")
        return True, "Simulado: rodaria o DISM /StartComponentCleanup. Nada foi alterado."
    antes = espaco_livre()
    s = executar(["dism.exe", "/Online", "/Cleanup-Image", "/StartComponentCleanup", "/English"],
                 timeout=3600)
    ganho = max(0, espaco_livre() - antes)
    if not s.ok:
        ult = (s.texto().strip().splitlines() or ["erro"])[-1]
        logger.registrar(nome, "componentes antigos", "falhou", False, ult)
        return False, f"O DISM terminou com erro: {ult}"
    logger.registrar(nome, "componentes antigos", f"liberado ~{formatar(ganho)}", True)
    return True, f"Concluído. Espaço livre no C: aumentou ~{formatar(ganho)}."
