"""Programas que VOCÊ marcou como "nunca mexer" (ex.: o programa de caixa que o analisador não reconheceu).

Um item protegido:
  • nunca é fechado pelo "Otimizar agora";
  • nunca é tirado da inicialização;
  • aparece como "Não desinstalar" na aba Programas (dá para desinstalar mesmo assim, com confirmação extra).

Fica em data/protegidos.json: [{"nome": "caixa.exe" | None, "programa": "Nome em Programas e Recursos" | None,
"rotulo": "Caixa", "exes": ["caixa.exe", ...]}]. "exes" são os executáveis da pasta do programa protegido
pela aba Programas (protege os processos dele também).

Os .exe também são copiados para o config do Hardware Analyzer (programas_protegidos), para a próxima
análise ligar as proteções de máquina de trabalho.
"""

from __future__ import annotations

import json
import os
import threading

from core import contexto, logger

_lock = threading.Lock()
ARQUIVO = "protegidos.json"


def _caminho() -> str:
    return os.path.join(contexto.pasta_dados(), ARQUIVO)


def _norm_exe(nome: str | None) -> str | None:
    n = (nome or "").strip().lower()
    if not n:
        return None
    return n if n.endswith(".exe") else n + ".exe"


def listar() -> list[dict]:
    try:
        with open(_caminho(), encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        return []
    saida = []
    for x in dados if isinstance(dados, list) else []:
        if not isinstance(x, dict) or not (x.get("nome") or x.get("programa")):
            continue
        saida.append({"nome": _norm_exe(x.get("nome")), "programa": (x.get("programa") or None),
                      "rotulo": str(x.get("rotulo") or x.get("programa") or x.get("nome")),
                      "exes": sorted({e for e in (_norm_exe(y) for y in x.get("exes") or []) if e})})
    return saida


def _gravar(itens: list[dict]) -> None:
    caminho = _caminho()
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False, indent=2)
    os.replace(tmp, caminho)
    _sincronizar_analisador(itens)


def _chave(item: dict) -> str:
    return (item.get("programa") or "").lower() if item.get("programa") else (item.get("nome") or "")


def adicionar(nome: str | None = None, rotulo: str | None = None, programa: str | None = None,
              exes: list[str] | None = None) -> dict:
    """Protege um .exe (nome) ou um programa instalado (programa = DisplayName). Devolve o item."""
    item = {"nome": _norm_exe(nome), "programa": (programa or "").strip() or None,
            "rotulo": (rotulo or programa or nome or "").strip(),
            "exes": sorted({e for e in (_norm_exe(y) for y in exes or []) if e})}
    if not item["nome"] and not item["programa"]:
        raise ValueError("nada para proteger")
    with _lock:
        itens = [x for x in listar() if _chave(x) != _chave(item)]
        itens.append(item)
        _gravar(itens)
    logger.info("Programas protegidos", f"protegido: {item['rotulo']}")
    return item


def remover(chave: str) -> None:
    """chave = nome do .exe ou nome do programa (como em listar())."""
    alvo = (chave or "").strip().lower()
    with _lock:
        itens = listar()
        novos = [x for x in itens if _chave(x) != alvo and (x.get("nome") or "") != alvo]
        if len(novos) != len(itens):
            _gravar(novos)
            logger.info("Programas protegidos", f"proteção retirada: {chave}")


def processo_protegido(nome_exe: str | None) -> bool:
    n = _norm_exe(nome_exe)
    if not n:
        return False
    return any(x["nome"] == n or n in x["exes"] for x in listar())


def programa_protegido(nome_programa: str | None) -> bool:
    n = (nome_programa or "").strip().lower()
    return bool(n) and any((x.get("programa") or "").lower() == n for x in listar())


def exes_protegidos() -> set[str]:
    s = set()
    for x in listar():
        if x["nome"]:
            s.add(x["nome"])
        s.update(x["exes"])
    return s


def _sincronizar_analisador(itens: list[dict]) -> None:
    """Copia os .exe para config/uso_trabalho.json do analisador (programas_protegidos). Sem analisador: nada."""
    try:
        from core import hardware_analyzer
        if hardware_analyzer._estado.get("desativado"):
            return
        pasta = hardware_analyzer.pasta()
        if not pasta:
            return
        arq = os.path.join(pasta, "config", "uso_trabalho.json")
        try:
            with open(arq, encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            cfg = {}
        meus = set()
        for x in itens:
            if x.get("nome"):
                meus.add(x["nome"])
            meus.update(x.get("exes") or [])
        antigos = set(cfg.get("_do_otimizador") or [])
        atuais = {str(p).lower() for p in cfg.get("programas_protegidos") or []}
        cfg["programas_protegidos"] = sorted((atuais - antigos) | meus)
        cfg["_do_otimizador"] = sorted(meus)     # o que veio daqui (para poder tirar depois sem apagar o seu)
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        tmp = arq + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, arq)
    except Exception as e:      # proteção local continua valendo mesmo se o analisador falhar
        logger.info("Programas protegidos", f"não foi possível avisar o Hardware Analyzer: {e}")
