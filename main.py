"""Otimizador Windows 11 — ponto de entrada.

Uso:
    python main.py              -> modo real (pede administrador)
    python main.py --simular    -> mostra o que faria, sem alterar nada
    python main.py --sem-elevar -> (desenvolvimento) abre sem pedir UAC; nada que exija admin funcionará
"""

import argparse
import os
import sys

# Garante que imports "core." e "ui." funcionem de qualquer diretório
if getattr(sys, "frozen", False):          # Otimizador.exe
    PASTA_APP = os.path.dirname(os.path.abspath(sys.executable))
else:
    PASTA_APP = os.path.dirname(os.path.abspath(__file__))
if PASTA_APP not in sys.path:
    sys.path.insert(0, PASTA_APP)
os.chdir(PASTA_APP)

from core.admin import eh_admin, mostrar_erro, relancar_como_admin  # noqa: E402


def ler_argumentos():
    p = argparse.ArgumentParser(description="Otimizador Windows 11")
    p.add_argument("--simular", action="store_true",
                   help="Modo simulação: não altera nada no sistema.")
    p.add_argument("--sem-elevar", action="store_true",
                   help="Desenvolvimento: não pede UAC.")
    p.add_argument("--aba-inicial", metavar="ABA",
                   help="Desenvolvimento/testes: abre direto nesta aba (ex.: segura).")
    p.add_argument("--sem-diagnostico", action="store_true",
                   help="Testes/medição: não liga o motor de diagnóstico (aba Recomendações fica vazia).")
    p.add_argument("--trocar-aba", metavar="ABA@SEGUNDOS",
                   help="Medição de consumo: troca para ABA depois de SEGUNDOS (ex.: segura@25).")
    p.add_argument("--pasta-dados", metavar="PASTA",
                   help="Testes: usa outra pasta de dados (o data/ real não é lido nem gravado).")
    p.add_argument("--classico", action="store_true",
                   help="Abre a interface clássica (CustomTkinter) em vez da nova (WebView2).")
    p.add_argument("--web", action="store_true", help=argparse.SUPPRESS)   # compatibilidade: a nova já é o padrão
    p.add_argument("--depurar", action="store_true", help="Interface nova: abre as ferramentas de desenvolvedor.")
    return p.parse_args()


def main():
    args = ler_argumentos()
    admin = eh_admin()

    if not admin and not args.sem_elevar:
        resultado = relancar_como_admin()
        if resultado == "ok":
            return  # a instância elevada assume daqui
        if resultado == "recusado":
            mostrar_erro("Otimizador Windows 11",
                         "O aplicativo precisa de permissão de administrador para funcionar.\n"
                         "Nenhuma alteração foi feita.")
        else:
            mostrar_erro("Otimizador Windows 11",
                         "Não foi possível reiniciar como administrador.\n"
                         "Nenhuma alteração foi feita.")
        sys.exit(1)

    from core import contexto, logger
    if args.pasta_dados:
        contexto.definir_pasta_dados(os.path.abspath(args.pasta_dados))
    contexto.definir_simulacao(args.simular)
    if not args.pasta_dados and not args.trocar_aba:
        # Hardware Analyzer (só lê o PC): se o perfil não existe ou tem mais de 7 dias, refaz em segundo plano
        from core import hardware_analyzer
        hardware_analyzer.atualizar_em_segundo_plano()
    # Interface nova (WebView2) é o padrão. A clássica abre com --classico, com --trocar-aba (medição de
    # consumo) ou sozinha se a nova não puder abrir neste PC (ex.: WebView2 ausente).
    usar_web = not args.classico and not args.trocar_aba
    logger.info("App", f"Iniciado (admin={admin}, interface {'nova' if usar_web else 'clássica'})")
    if usar_web:
        try:
            from webui.janela import abrir
            abrir(simular=args.simular, admin=admin, aba_inicial=args.aba_inicial,
                  diagnostico=not args.sem_diagnostico, depurar=args.depurar)
            return
        except Exception as e:     # nada foi alterado: só a janela nova não abriu
            logger.info("App", f"Interface nova indisponível ({type(e).__name__}: {e}); abrindo a clássica")

    from ui.janela import App
    app = App(simular=args.simular, admin=admin, aba_inicial=args.aba_inicial,
              diagnostico=not args.sem_diagnostico)
    if args.trocar_aba:
        aba, _, seg = args.trocar_aba.partition("@")
        app.after(int(float(seg or 0) * 1000), lambda: app.mostrar_pagina(aba))
    app.mainloop()


if __name__ == "__main__":
    main()
