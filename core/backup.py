"""Backup dos valores ORIGINAIS — mesma interface da V1, agora apoiada no histórico SQLite.

Quem usa este módulo (tweaks, apps, diálogos, Histórico) não precisa saber onde os
dados ficam:

    tem(id) · obter(id) · salvar_original(id, nome, original) · remover(id) · listar()

ONDE OS DADOS FICAM
    • Normal: data/historico.db (core/historico.py). O backup.json continua existindo
      como espelho legível, regravado automaticamente.
    • MODO LEGADO: se o banco não puder ser usado (migração falhou, arquivo bloqueado...),
      tudo funciona exatamente como na V1, direto no backup.json. Nada se perde.

Regras (iguais à V1):
- O original é salvo uma única vez (na primeira aplicação); aplicar de novo não sobrescreve.
- Ao desfazer com sucesso o item deixa de estar ativo (no SQLite ele continua no
  histórico como "revertida"; no modo legado a entrada é removida).
- No modo simulação nada é gravado em disco.
"""

import copy
import json
import os
import threading
from datetime import datetime

from core import contexto, historico, logger

_lock = threading.RLock()
_sim_dados = None  # cópia em memória do modo legado em simulação


def caminho_backup() -> str:
    return os.path.join(contexto.pasta_dados(), "backup.json")


def _sqlite() -> bool:
    return historico.usando_sqlite()


def resetar_simulacao():
    """Descarta o estado em memória da simulação (usado pelos testes)."""
    global _sim_dados
    _sim_dados = None
    historico.fechar()


# =============================================================== API
def tem(id_funcao: str) -> bool:
    with _lock:
        if _sqlite():
            return historico.tem_original(id_funcao)
        return id_funcao in _carregar()["itens"]


def obter(id_funcao: str):
    """Valor original salvo, ou None se não houver backup ativo."""
    with _lock:
        if _sqlite():
            return historico.obter_original(id_funcao)
        item = _carregar()["itens"].get(id_funcao)
        return copy.deepcopy(item["original"]) if item else None


def salvar_original(id_funcao: str, nome: str, original) -> bool:
    """Salva o original se ainda não existir. Retorna True se gravou agora."""
    with _lock:
        if _sqlite():
            return historico.salvar_original(id_funcao, nome, original)
        dados = _carregar()
        if id_funcao in dados["itens"]:
            return False
        dados["itens"][id_funcao] = {
            "nome": nome,
            "data": datetime.now().isoformat(timespec="seconds"),
            "original": original,
        }
        _salvar(dados)
        return True


def remover(id_funcao: str, observacao: str | None = None) -> None:
    """O item deixa de ter algo a desfazer (revertido)."""
    with _lock:
        if _sqlite():
            historico.marcar_revertido(id_funcao, observacao)
            return
        dados = _carregar()
        if dados["itens"].pop(id_funcao, None) is not None:
            _salvar(dados)


def listar() -> dict:
    """{id: {"nome", "data", "original", ...}} dos itens ATIVOS — cópia."""
    with _lock:
        if _sqlite():
            return historico.itens_ativos()
        return copy.deepcopy(_carregar()["itens"])


# =============================================== modo legado (igual à V1)
def _vazio() -> dict:
    return {"versao": 1, "itens": {}}


def _ler_disco() -> dict:
    arq = caminho_backup()
    if not os.path.exists(arq):
        return _vazio()
    try:
        with open(arq, encoding="utf-8") as f:
            dados = json.load(f)
        if not isinstance(dados, dict) or not isinstance(dados.get("itens"), dict):
            raise ValueError("estrutura inválida")
        return dados
    except Exception as e:
        # Não apaga o arquivo problemático: guarda uma cópia para análise manual.
        destino = arq + f".corrompido-{datetime.now():%Y%m%d-%H%M%S}"
        try:
            os.replace(arq, destino)
        except OSError:
            pass
        logger.info("Backup", f"backup.json ilegível ({e}); movido para {os.path.basename(destino)}")
        return _vazio()


def _gravar_disco(dados: dict) -> None:
    arq = caminho_backup()
    tmp = arq + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, arq)


def _carregar() -> dict:
    global _sim_dados
    if contexto.simular():
        if _sim_dados is None:
            _sim_dados = copy.deepcopy(_ler_disco())
        return _sim_dados
    return _ler_disco()


def _salvar(dados: dict) -> None:
    if contexto.simular():
        return  # já está em _sim_dados
    _gravar_disco(dados)
