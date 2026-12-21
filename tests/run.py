"""Executor dos testes, por categoria.

    python -m tests.run                 → unidade + leitura + simulacao + interface
    python -m tests.run unidade         → só uma categoria
    python -m tests.run sistema         → escrita REAL, só na chave HKCU\\Software\\OtimizadorTeste
    python -m tests.run rapidos         → unidade + historico + simulacao (usado pelo gerar_exe.bat)
    python -m tests.run completo        → todas as categorias (antes de uma versão final)

Categorias:
    unidade    lógica pura; registro falso em memória; não lê nem altera o Windows
    leitura    lê o estado real do Windows; não altera nada
    simulacao  fluxos completos em modo simulação; confere que nada mudou
    jogos      captura de FPS: CSV, estatísticas, jogos.db, download local, PresentMon falso
    otimizar   botão Otimizar ao máximo + comparador antes × depois (simulação; abre a aba)
    historico  banco SQLite, migração (com falhas provocadas), recuperação, sessões, conflitos
    migracao   ensaio da migração numa CÓPIA dos dados reais (os reais só são lidos)
    interface  abre a janela em modo simulação e exercita as abas
    consumo    abre o app (simulação, pasta temporária) e mede CPU/RAM/disco do próprio app
    sistema    (opt-in) grava de verdade, mas só numa chave de teste própria

Em TODAS as categorias a trava de segurança (tests/base.py) fica ativa e bloqueia
qualquer alteração real do Windows; os dados do app (data/) nunca são usados.
"""

import os
import sys
import time
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.chdir(RAIZ)

CATEGORIAS = {
    "unidade": ["tests.test_unidade_core", "tests.test_atualizacao", "tests.test_monitor", "tests.test_alertas", "tests.test_hardware",
                "tests.test_detalhes"],
    "leitura": ["tests.test_leitura_sistema", "tests.test_jogos_leitura"],
    "simulacao": "tests.test_simulacao_fluxos",
    "historico": "tests.test_historico",
    "inteligencia": ["tests.test_inteligencia", "tests.test_inteligencia_registro",
                     "tests.test_inteligencia_servico"],
    "jogos": ["tests.test_jogos", "tests.test_jogos_aba"],
    "otimizar": ["tests.test_otimizar", "tests.test_reparos_extras", "tests.test_rotina", "tests.test_hardware_analyzer",
                 "tests.test_ajustes_unattend", "tests.test_programas"],
    "migracao": "tests.test_migracao_copia",
    "interface": ["tests.test_interface", "tests.test_webui"],
    "sistema": "tests.test_sistema_real",
    "consumo": "tests.test_consumo",
}
PADRAO = ["unidade", "historico", "inteligencia", "jogos", "otimizar", "leitura", "simulacao", "migracao", "interface"]
GRUPOS = {
    # Rápidos: rodam a cada geração do .exe (poucos segundos, sem abrir janela).
    "rapidos": ["unidade", "historico", "inteligencia", "jogos", "simulacao"],
    # Completo: tudo, inclusive a escrita real na chave de teste — antes de uma versão final.
    "completo": ["unidade", "historico", "inteligencia", "jogos", "otimizar", "leitura", "simulacao", "migracao", "interface", "consumo", "sistema"],
}


def main(argv):
    pedidas = []
    for a in argv:
        for c in GRUPOS.get(a, [a]):
            if c in CATEGORIAS and c not in pedidas:
                pedidas.append(c)
    pedidas = pedidas or PADRAO
    if "sistema" in pedidas:
        os.environ["OTIMIZADOR_TESTE_SISTEMA"] = "1"

    from tests.base import garantir_trava
    trava = garantir_trava()
    print(f"Trava de segurança ativa. Dados temporários em: {trava.pasta_temp}\n")

    resumo, falhou = [], False
    for cat in pedidas:
        print(f"===== {cat.upper()} =====")
        nomes = CATEGORIAS[cat] if isinstance(CATEGORIAS[cat], list) else [CATEGORIAS[cat]]
        suite = unittest.defaultTestLoader.loadTestsFromNames(nomes)
        t = time.perf_counter()
        r = unittest.TextTestRunner(verbosity=2).run(suite)
        dur = time.perf_counter() - t
        ok = r.testsRun - len(r.failures) - len(r.errors) - len(r.skipped)
        resumo.append((cat, r.testsRun, ok, len(r.failures) + len(r.errors), len(r.skipped), dur))
        falhou |= not r.wasSuccessful()

    print("\n================ RESUMO ================")
    print(f"{'categoria':<11}{'testes':>7}{'ok':>5}{'falhas':>8}{'pulados':>9}{'tempo':>8}")
    for cat, n, ok, f, s, d in resumo:
        print(f"{cat:<11}{n:>7}{ok:>5}{f:>8}{s:>9}{d:>7.1f}s")
    print(f"\nTentativas de alterar o sistema bloqueadas pela trava: {len(trava.tentativas)}")
    for x in trava.tentativas:
        print("   -", x)
    trava.remover()
    print("\nRESULTADO:", "FALHOU" if falhou else "TUDO OK")
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
