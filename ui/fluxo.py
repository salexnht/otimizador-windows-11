"""Fluxo comum de aplicar/desfazer (usado pelas abas de otimização e pelo Histórico):
checa admin → confirmação → janela de progresso → thread com ponto de restauração
+ lote → resultado.
"""

import threading

from core import contexto
from core.aplicador import APLICAR, DESFAZER, executar_lote
from ui.dialogos import DialogoProgresso, confirmar_alteracoes, informar, perguntar


def executar_mudancas(pagina, mudancas, ao_terminar, origem: str | None = None,
                      forcar: bool = False) -> bool:
    """mudancas = [(tweak, aplicar: bool)]. ao_terminar(resultados|None, erro|None) roda na
    thread da interface. Retorna True se o lote foi iniciado (usuário confirmou)."""
    app = pagina.app
    simular = contexto.simular()
    if not simular and not app.admin:
        informar(pagina, "Administrador necessário",
                 "Para alterar o sistema o app precisa estar rodando como administrador. "
                 "Feche e abra novamente pelo iniciar.bat (aceite o pedido do Windows).")
        return False
    if not confirmar_alteracoes(pagina, mudancas, simular):
        return False

    dlg = DialogoProgresso(pagina, simular)
    acoes = [(t, APLICAR if aplicar else DESFAZER) for t, aplicar in mudancas]
    em_ui = app.na_ui

    def confirmar_sem_ponto(msg: str) -> bool:
        evento, resp = threading.Event(), {"v": False}

        def perguntar_ui():
            resp["v"] = perguntar(dlg, "Ponto de restauração não foi criado",
                                  msg + "\n\nDeseja continuar mesmo assim, SEM ponto de restauração? "
                                  "(O backup individual de cada item continua sendo feito.)",
                                  "Continuar sem ponto", "Cancelar tudo", perigo=True)
            evento.set()
        em_ui(perguntar_ui)
        evento.wait()
        return resp["v"]

    def fim(res, erro):
        if erro is not None:
            dlg.concluir(None, False)
            informar(pagina, "Erro", f"Erro inesperado: {erro}")
        else:
            reiniciar = (not contexto.simular() and res is not None and
                         any(r.resultado.ok and r.tweak.requer_reinicio for r in res))
            dlg.concluir(res, reiniciar)
        ao_terminar(res, erro)

    def trabalho():
        try:
            res = executar_lote(acoes, progresso=lambda i, n, t: em_ui(dlg.progresso, i, n, t),
                                confirmar_sem_ponto=confirmar_sem_ponto,
                                origem=origem or getattr(pagina, "titulo", "Otimizador"),
                                forcar=forcar)
            erro = None
        except Exception as e:
            res, erro = None, e
        em_ui(fim, res, erro)

    threading.Thread(target=trabalho, daemon=True).start()
    return True
