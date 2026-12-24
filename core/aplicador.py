"""Aplica um lote de alterações com a sequência de segurança obrigatória.

1. Cria ponto de restauração. Se falhar, chama confirmar_sem_ponto(mensagem);
   se a resposta for não, cancela sem alterar nada.
2. Aplica/desfaz cada função, em ordem, informando o progresso.

Feito para rodar em thread separada: os callbacks são chamados a partir dessa
thread, então a interface deve repassá-los para a thread principal.
"""

import threading
from dataclasses import dataclass
from typing import Callable

from core import historico, logger
from core import restore_point
from core.restore_point import criar_ponto
from core.tweaks import Resultado, Tweak

APLICAR = "aplicar"
DESFAZER = "desfazer"

_em_execucao = threading.Lock()

# Quem quer saber quando um lote termina (ex.: o motor de diagnóstico, para registrar a ação e
# reavaliar). Recebe {"sessao", "origem", "itens": [(tweak_id, acao, ok)]}. Roda na thread do lote;
# uma falha aqui NUNCA afeta o lote nem o histórico.
OUVINTES: list[Callable[[dict], None]] = []


def _avisar_ouvintes(info: dict):
    for f in list(OUVINTES):
        try:
            f(info)
        except Exception as e:
            logger.info("Lote", f"aviso a ouvinte falhou (ignorado): {e}")


@dataclass
class ItemResultado:
    tweak: Tweak
    acao: str
    resultado: Resultado


def executar_lote(
    acoes: list[tuple[Tweak, str]],
    progresso: Callable[[int, int, str], None] = lambda i, total, txt: None,
    confirmar_sem_ponto: Callable[[str], bool] = lambda msg: False,
    criar_ponto_restauracao: bool = True,
    origem: str = "Otimizador",
    forcar: bool = False,
    ligar_protecao: Callable[[str], bool] = lambda msg: False,
) -> list[ItemResultado] | None:
    """Retorna a lista de resultados, ou None se o usuário cancelou.

    Cada lote vira uma SESSÃO no histórico (origem, ponto de restauração, resultados).
    forcar=True só é usado pelo Histórico, depois de o usuário confirmar a restauração
    de um item alterado fora do app."""
    if not _em_execucao.acquire(blocking=False):
        raise RuntimeError("Já existe um lote de alterações em andamento.")
    sessao = None
    try:
        total = len(acoes)
        logger.info("Lote", f"Iniciando {total} alteração(ões)")
        n_apl = sum(1 for _t, a in acoes if a == APLICAR)
        descricao = f"{n_apl} aplicar, {total - n_apl} desfazer"
        sessao = historico.iniciar_sessao(origem, descricao, total)

        if criar_ponto_restauracao:
            progresso(0, total, "Criando ponto de restauração...")
            rp = criar_ponto(f"Otimizador Windows 11 - antes de {total} alteração(ões)")
            # Proteção do Sistema desligada (comum em notebooks): pergunta se liga e tenta de novo
            if rp.causa == "protecao_desligada" and ligar_protecao(rp.mensagem):
                progresso(0, total, "Ligando a Proteção do Sistema...")
                ok, msg_lig = restore_point.ligar_protecao()
                if ok:
                    progresso(0, total, "Criando ponto de restauração...")
                    rp = criar_ponto(f"Otimizador Windows 11 - antes de {total} alteração(ões)")
                else:
                    rp = restore_point.ResultadoPonto(rp.status, rp.mensagem + "\n" + msg_lig, rp.causa)
            if sessao:
                historico.registrar_ponto(sessao, rp.status, rp.mensagem)
            if not rp.protegido:
                if not confirmar_sem_ponto(rp.mensagem):
                    logger.info("Lote", "Cancelado pelo usuário (sem ponto de restauração)")
                    if sessao:
                        historico.finalizar_sessao(sessao, "cancelada")
                    sessao = None
                    return None
                logger.info("Lote", "Usuário optou por continuar SEM ponto de restauração")

        resultados = []
        for i, (tweak, acao) in enumerate(acoes, start=1):
            verbo = "Aplicando" if acao == APLICAR else "Desfazendo"
            progresso(i - 1, total, f"{verbo}: {tweak.nome}")
            try:
                r = tweak.aplicar() if acao == APLICAR else tweak.desfazer(forcar=forcar)
            except Exception as e:  # proteção extra: um item não derruba o lote
                logger.registrar(tweak.nome, "?", acao, False, f"exceção inesperada: {e}")
                r = Resultado(False, f"Erro inesperado: {e}")
            resultados.append(ItemResultado(tweak, acao, r))

        progresso(total, total, "Concluído")
        ok = sum(1 for r in resultados if r.resultado.ok)
        logger.info("Lote", f"Concluído: {ok}/{total} com sucesso")
        if sessao:
            historico.finalizar_sessao(sessao, "concluida" if ok == total else "concluida_com_falhas",
                                       ok, total - ok)
        info = {"sessao": sessao, "origem": origem,
                "itens": [(r.tweak.id, r.acao, r.resultado.ok) for r in resultados]}
        sessao = None
        _avisar_ouvintes(info)
        return resultados
    finally:
        if sessao:   # saiu por exceção no meio do lote
            historico.finalizar_sessao(sessao, "interrompida")
        _em_execucao.release()
