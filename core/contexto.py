"""Estado global do aplicativo: modo simulação e pasta de dados."""

import os
import sys
import threading

if getattr(sys, "frozen", False):
    # Rodando como Otimizador.exe (PyInstaller): a pasta do app é a do .exe
    # (onde ficam data/backup.json e data/log.txt); os recursos embutidos
    # (DLLs do LibreHardwareMonitor) ficam na pasta temporária do PyInstaller.
    PASTA_APP = os.path.dirname(os.path.abspath(sys.executable))
    PASTA_RECURSOS = getattr(sys, "_MEIPASS", PASTA_APP)
else:
    PASTA_APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    PASTA_RECURSOS = PASTA_APP

# Variável de ambiente que redireciona a pasta de dados. Os testes a definem ao instalar a
# trava de segurança, então QUALQUER processo aberto por eles (inclusive o app inteiro)
# usa a pasta temporária automaticamente — sem depender de passar --pasta-dados.
VAR_PASTA_DADOS = "OTIMIZADOR_PASTA_DADOS"

NOME_PASTA = "Otimizador Windows 11"


def _instalado(pasta: str) -> bool:
    """True quando o exe está em Arquivos de Programas (instalado pelo instalador): ali o app não deve
    gravar nada, e cada usuário do PC precisa dos próprios dados."""
    p = os.path.normcase(os.path.abspath(pasta)) + os.sep
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        raiz = os.environ.get(var)
        if raiz and p.startswith(os.path.normcase(os.path.abspath(raiz)) + os.sep):
            return True
    return False


def _pasta_dados_padrao() -> str:
    """Instalado: %LOCALAPPDATA%\\Otimizador Windows 11\\data. Cópia avulsa (portátil) ou código-fonte: a
    pasta data ao lado do exe / do projeto, como sempre foi."""
    if getattr(sys, "frozen", False) and _instalado(PASTA_APP):
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(base, NOME_PASTA, "data")
    return os.path.join(PASTA_APP, "data")


_lock = threading.Lock()
_estado = {
    "simular": False,
    "pasta_dados": os.environ.get(VAR_PASTA_DADOS) or _pasta_dados_padrao(),
}


def simular() -> bool:
    return _estado["simular"]


def definir_simulacao(ativo: bool) -> None:
    with _lock:
        _estado["simular"] = bool(ativo)


def pasta_dados() -> str:
    pasta = _estado["pasta_dados"]
    os.makedirs(pasta, exist_ok=True)
    return pasta


def definir_pasta_dados(pasta: str) -> None:
    """Usado apenas em testes, para não misturar com os dados reais."""
    with _lock:
        _estado["pasta_dados"] = pasta
