"""Aba Otimizar: botão "Otimizar ao máximo (seguro)" + comparação ANTES × DEPOIS.

Fluxo: clicar → confirmar (lista do que muda) → medir o antes (10 s, PC parado) → ponto de restauração
+ ajustes seguros → limpeza dos temporários → reiniciar → medir o depois → ganhos.
Nada roda sozinho; ao abrir a aba só é lido o estado dos ajustes (mesma leitura da aba Segura).
"""

import threading

import customtkinter as ctk

from core import comparador, contexto, otimizacao_maxima
from core.formato import formatar_bytes
from ui import tema
from ui.base import Pagina
from ui.card_tweak import texto
from ui.dialogos import DialogoProgresso, _Modal, informar, perguntar

COR_VEREDITO = {"melhor": ("✔ ganho", tema.VERDE), "pior": ("✖ piorou", tema.VERMELHO),
                "igual": ("= sem diferença mensurável", tema.TEXTO_SEC), "indisponivel": ("— indisponível", tema.TEXTO_SEC)}


def _diferenca(l: dict) -> str:
    d = l.get("diferenca")
    if d is None or l["veredito"] == "indisponivel":
        return "—"
    if l["id"] == "limpeza":
        return formatar_bytes(d)
    if abs(d) < 0.05:
        return "0"
    sinal = "+" if d > 0 else "−" if d < 0 else ""
    txt = sinal + comparador.formatar_valor(abs(d), l["unidade"])
    if l.get("diferenca_pct") is not None and d:
        txt += f"  ({sinal}{abs(l['diferenca_pct']):.0f}%)"
    return txt


class _ConfirmarMax(_Modal):
    def __init__(self, master, plano: otimizacao_maxima.Plano, simular: bool):
        super().__init__(master, "Otimizar ao máximo", 680, 560)
        self.resposta = None
        ctk.CTkLabel(self, text="⚡  Otimizar ao máximo (ajustes seguros)", font=tema.fonte(18, "bold"),
                     text_color=tema.CIANO, anchor="w").pack(fill="x", padx=24, pady=(22, 4))
        sub = ("MODO SIMULAÇÃO: nada será alterado nem apagado." if simular else
               "Um ponto de restauração é criado antes. Os ajustes voltam pelo Histórico.")
        ctk.CTkLabel(self, text=sub, font=tema.fonte(12), text_color=tema.AMBAR if simular else tema.TEXTO_SEC,
                     anchor="w").pack(fill="x", padx=24)
        lista = ctk.CTkScrollableFrame(self, fg_color=tema.PAINEL, corner_radius=10)
        lista.pack(fill="both", expand=True, padx=24, pady=10)
        if plano.pendentes:
            self._titulo(lista, f"Ajustes que serão aplicados ({len(plano.pendentes)})")
            for t in plano.pendentes:
                extra = "   ⟳ requer reinício" if t.requer_reinicio else ""
                self._linha(lista, f"•  {t.nome}{extra}")
        if plano.ja_aplicados:
            self._linha(lista, f"✔  {len(plano.ja_aplicados)} ajuste(s) seguro(s) já estavam aplicados", tema.VERDE)
        if plano.limpeza_arquivos:
            self._titulo(lista, "Limpeza (SEM desfazer)")
            for a, m in plano.limpeza:
                if m.n:
                    self._linha(lista, f"•  {a.nome}: {formatar_bytes(m.bytes_total)} em {m.n} arquivo(s)")
        for aviso in plano.avisos:
            self._linha(lista, "⚠  " + aviso, tema.AMBAR)
        self.var_medir = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(self, text=f"Medir o ANTES para comparar ({comparador.DURACAO_PADRAO_S} s — deixe o PC "
                                   "parado e feche jogos/vídeos)", variable=self.var_medir,
                        font=tema.fonte(12), text_color=tema.TEXTO, fg_color=tema.DESTAQUE,
                        hover_color=tema.DESTAQUE_HOVER).pack(fill="x", padx=24)
        rod = ctk.CTkFrame(self, fg_color="transparent")
        rod.pack(fill="x", padx=24, pady=16)
        self.botao(rod, "Otimizar", self._ok).pack(side="right")
        self.botao(rod, "Cancelar", self.destroy, "secundario").pack(side="right", padx=(0, 10))

    def _titulo(self, m, t):
        ctk.CTkLabel(m, text=t, font=tema.fonte(13, "bold"), text_color=tema.TEXTO, anchor="w"
                     ).pack(fill="x", padx=10, pady=(8, 2))

    def _linha(self, m, t, cor=tema.TEXTO_SEC):
        ctk.CTkLabel(m, text=t, font=tema.fonte(12), text_color=cor, anchor="w", justify="left",
                     wraplength=580).pack(fill="x", padx=18)

    def _ok(self):
        self.resposta = {"medir": bool(self.var_medir.get())}
        self.destroy()


class PaginaOtimizar(Pagina):
    titulo = "Otimizar"
    subtitulo = "Um clique: todos os ajustes seguros + limpeza dos temporários, com comparação antes × depois."
    DURACAO_S = comparador.DURACAO_PADRAO_S

    def montar(self):
        self._plano: otimizacao_maxima.Plano | None = None
        self._ocupado = False
        self._carregando = False
        self._btn = self.botao_acao("⚡  Otimizar ao máximo", self.otimizar)
        self.conteudo.grid_columnconfigure(0, weight=1)
        self._card_plano = self._card(0)
        self._lbl_plano = texto(self._card_plano, "Lendo o estado dos ajustes…", 13, "normal", tema.TEXTO)
        self._lbl_plano.pack(fill="x", padx=18, pady=14)
        self._card_cmp = self._card(1)
        self._mostrar_comparacao()

    def _card(self, linha):
        c = ctk.CTkFrame(self.conteudo, fg_color=tema.PAINEL, corner_radius=12, border_width=1,
                         border_color=tema.BORDA)
        c.grid(row=linha, column=0, sticky="ew", padx=8, pady=6)
        return c

    def ao_mostrar(self):
        if not self._ocupado:
            self._carregar_plano()
            self._mostrar_comparacao()

    # ------------------------------------------------------------- o que será feito
    def _carregar_plano(self):
        if self._carregando:
            return
        self._carregando = True
        admin = self.app.admin

        def trabalho():
            try:
                p, erro = otimizacao_maxima.planejar(admin), None
            except Exception as e:
                p, erro = None, e
            self.app.na_ui(self._plano_pronto, p, erro)
        threading.Thread(target=trabalho, daemon=True).start()

    def _plano_pronto(self, p, erro):
        self._carregando = False
        self._plano = p
        if erro is not None or p is None:
            self._lbl_plano.configure(text=f"Não foi possível ler o estado dos ajustes: {erro}", fg=tema.VERMELHO)
            return
        partes = []
        if p.pendentes:
            reinicio = sum(1 for t in p.pendentes if t.requer_reinicio)
            partes.append(f"{len(p.pendentes)} ajuste(s) seguro(s) para aplicar"
                          + (f" ({reinicio} pedem reinício)" if reinicio else ""))
        else:
            partes.append("todos os ajustes seguros já estão aplicados")
        if p.ja_aplicados:
            partes.append(f"{len(p.ja_aplicados)} já aplicado(s)")
        partes.append(f"{formatar_bytes(p.limpeza_bytes)} de temporários para limpar"
                      if p.limpeza_arquivos else "nenhum temporário antigo para limpar")
        txt = "O que o botão faz agora:  " + " · ".join(partes)
        for a in p.avisos:
            txt += "\n⚠  " + a
        self._lbl_plano.configure(text=txt, fg=tema.TEXTO, wraplength=max(400, self.conteudo.winfo_width() - 80))

    # ------------------------------------------------------------- otimizar
    def otimizar(self):
        if self._ocupado:
            return
        simular = contexto.simular()
        if not simular and not self.app.admin:
            informar(self, "Administrador necessário",
                     "Para alterar o sistema o app precisa estar rodando como administrador. "
                     "Feche e abra novamente pelo Otimizador.exe (aceite o pedido do Windows).")
            return
        if self._plano is None:
            informar(self, "Aguarde", "Ainda estou lendo o estado dos ajustes; tente de novo em alguns segundos.")
            self._carregar_plano()
            return
        if self._plano.vazio:
            informar(self, "Já está otimizado",
                     "Todos os ajustes seguros já estão aplicados e não há temporários antigos para limpar.")
            return
        d = _ConfirmarMax(self, self._plano, simular)
        self.wait_window(d)
        if not d.resposta:
            return
        self._executar(self._plano, d.resposta["medir"])

    def _executar(self, plano, medir_antes: bool):
        self._ocupado = True
        self._btn.configure(state="disabled")
        dlg = DialogoProgresso(self, contexto.simular(), "Otimizando")
        em_ui = self.app.na_ui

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

        def trabalho():
            try:
                antes = None
                if medir_antes:
                    n = self.DURACAO_S
                    antes = comparador.medir(n, progresso=lambda i, tot: em_ui(
                        dlg.progresso, i, tot, f"Medindo o ANTES — deixe o PC parado ({i} de {tot} s)"))
                res = otimizacao_maxima.executar(plano, lambda i, tot, t: em_ui(dlg.progresso, i, tot, t),
                                                 confirmar_sem_ponto)
                if res is not None:
                    comparador.registrar_aplicacao(antes, res["ajustes"], res["limpeza_bytes"],
                                                   res["limpeza_arquivos"])
                erro = None
            except Exception as e:
                res, erro = None, e
            em_ui(self._otimizado, dlg, res, erro)
        threading.Thread(target=trabalho, daemon=True).start()

    def _otimizado(self, dlg, res, erro):
        self._ocupado = False
        self._btn.configure(state="normal")
        if erro is not None:
            dlg.concluir_linhas("Erro inesperado", tema.VERMELHO, [(False, "Nada mais foi feito", str(erro))])
        elif res is None:
            dlg.concluir(None, False)
        else:
            linhas = [(a["ok"], a["nome"], a["mensagem"]) for a in res["ajustes"]]
            linhas += [(True, r.alvo.nome, r.mensagem) for r in res["limpeza"]]
            ok = sum(1 for a in res["ajustes"] if a["ok"])
            titulo = (f"{'Simulação concluída' if contexto.simular() else 'Pronto'}: {ok} de {len(res['ajustes'])} "
                      f"ajuste(s) · {formatar_bytes(res['limpeza_bytes'])} liberados")
            if res["requer_reinicio"] and not contexto.simular():
                ctk.CTkLabel(dlg._rod, text="⟳ Reinicie para ver todos os ganhos", font=tema.fonte(12, "bold"),
                             text_color=tema.CIANO).pack(side="left")
                dlg.botao(dlg._rod, "Reiniciar agora", dlg._reiniciar).pack(side="right", padx=(10, 0))
            cor = tema.VERDE if ok == len(res["ajustes"]) else tema.AMBAR
            dlg.concluir_linhas(titulo, cor, linhas or [(True, "Nada a aplicar", "")])
        self._carregar_plano()
        self._mostrar_comparacao()

    # ------------------------------------------------------------- comparação
    def _limpar_card(self):
        for w in self._card_cmp.winfo_children():
            w.destroy()

    def _mostrar_comparacao(self):
        self._limpar_card()
        c = self._card_cmp
        texto(c, "COMPARAÇÃO ANTES × DEPOIS", 12, "bold", tema.CIANO).pack(fill="x", padx=18, pady=(14, 6))
        s = comparador.situacao()
        fase = s["fase"]
        if fase == comparador.FASE_NENHUMA:
            texto(c, "Ainda não há comparação. Clique em \"Otimizar ao máximo\": o app mede o PC parado por "
                     f"{self.DURACAO_S} s, aplica, e depois do reinício mede de novo para mostrar os ganhos.\n"
                     "Dica: para a comparação mais justa, reinicie o PC antes e feche jogos e vídeos.",
                  wraplength=820).pack(fill="x", padx=18, pady=(0, 14))
            return
        if fase == comparador.FASE_APLICADA:
            if s["sem_antes"]:
                texto(c, "A última otimização foi feita sem medir o antes, então não há o que comparar. "
                         "Na próxima, deixe marcado \"Medir o ANTES\".", wraplength=820
                      ).pack(fill="x", padx=18, pady=(0, 8))
                self._botoes(c, [("Ok, esquecer", self._descartar, False)])
                return
            if s["precisa_reiniciar"]:
                texto(c, "Antes medido e ajustes aplicados. Reinicie o PC; quando voltar, abra o otimizador e "
                         "clique em \"Medir o depois\".", 13, "bold", tema.TEXTO, wraplength=820
                      ).pack(fill="x", padx=18, pady=(0, 8))
                botoes = [("Medir agora mesmo assim", self.medir_depois, False)]
                if not contexto.simular():
                    botoes.insert(0, ("Reiniciar agora", self._reiniciar, True))
                self._botoes(c, botoes)
                return
            msg = "Pronto para medir o depois."
            if s["esperar_s"] > 0:
                msg += (f" O PC ligou há pouco: espere uns {int(s['esperar_s'] // 60) + 1} min para o Windows "
                        "terminar de abrir tudo (senão o depois fica mais pesado do que é).")
            texto(c, msg + f" Deixe o PC parado por {self.DURACAO_S} s.", 13, "bold", tema.TEXTO, wraplength=820
                  ).pack(fill="x", padx=18, pady=(0, 8))
            self._botoes(c, [("Medir o depois", self.medir_depois, True), ("Descartar", self._descartar, False)])
            return
        self._tabela(c, s["dados"]["comparacao"])
        self._botoes(c, [("Limpar comparação", self._descartar, False)])

    def _botoes(self, c, botoes):
        f = ctk.CTkFrame(c, fg_color="transparent")
        f.pack(fill="x", padx=18, pady=(0, 14))
        for txt, cmd, prim in botoes:
            ctk.CTkButton(f, text=txt, command=cmd, height=34, corner_radius=8, font=tema.fonte(12, "bold"),
                          fg_color=tema.DESTAQUE if prim else tema.PAINEL,
                          hover_color=tema.DESTAQUE_HOVER if prim else tema.PAINEL_HOVER,
                          border_width=0 if prim else 1, border_color=tema.BORDA).pack(side="left", padx=(0, 8))

    def _tabela(self, c, cmp):
        texto(c, cmp["resumo"], 15, "bold", tema.VERDE if "nenhum ganho" not in cmp["resumo"] else tema.TEXTO,
              wraplength=820).pack(fill="x", padx=18, pady=(0, 10))
        g = ctk.CTkFrame(c, fg_color="transparent")
        g.pack(fill="x", padx=18, pady=(0, 8))
        for col, (tit, peso) in enumerate((("Métrica", 3), ("Antes", 1), ("Depois", 1), ("Diferença", 2),
                                           ("Resultado", 2))):
            g.grid_columnconfigure(col, weight=peso)
            texto(g, tit, 12, "bold", tema.TEXTO_SEC).grid(row=0, column=col, sticky="w", pady=(0, 4))
        for i, l in enumerate(cmp["linhas"], start=1):
            rot, cor = COR_VEREDITO[l["veredito"]]
            texto(g, l["nome"], 13, "normal", tema.TEXTO).grid(row=i, column=0, sticky="w", pady=3)
            texto(g, comparador.formatar_valor(l.get("antes"), l["unidade"]) if l["id"] != "limpeza" else "—",
                  13).grid(row=i, column=1, sticky="w")
            texto(g, comparador.formatar_valor(l.get("depois"), l["unidade"]), 13).grid(row=i, column=2, sticky="w")
            texto(g, _diferenca(l), 13, "bold", cor).grid(row=i, column=3, sticky="w")
            texto(g, rot, 12, "bold", cor).grid(row=i, column=4, sticky="w")
        notas = [l["nota"] for l in cmp["linhas"] if l.get("nota") and l["veredito"] != "indisponivel"]
        rodape = ("\"Sem diferença mensurável\" = a mudança ficou dentro da variação normal da própria medição "
                  "(não conta como ganho).")
        for n in notas + cmp["avisos"]:
            rodape += "\n•  " + n
        texto(c, rodape, 11, wraplength=820).pack(fill="x", padx=18, pady=(4, 10))

    def medir_depois(self):
        if self._ocupado:
            return
        self._ocupado = True
        self._btn.configure(state="disabled")
        dlg = DialogoProgresso(self, contexto.simular(), "Medindo o depois")
        em_ui = self.app.na_ui

        def trabalho():
            try:
                depois = comparador.medir(self.DURACAO_S, progresso=lambda i, tot: em_ui(
                    dlg.progresso, i, tot, f"Medindo o DEPOIS — deixe o PC parado ({i} de {tot} s)"))
                d, erro = comparador.registrar_depois(depois), None
            except Exception as e:
                d, erro = None, e
            em_ui(self._medido, dlg, d, erro)
        threading.Thread(target=trabalho, daemon=True).start()

    def _medido(self, dlg, d, erro):
        self._ocupado = False
        self._btn.configure(state="normal")
        if erro is not None:
            dlg.concluir_linhas("Não foi possível comparar", tema.VERMELHO, [(False, "Erro", str(erro))])
        else:
            cmp = d["comparacao"]
            # no diálogo só o que mudou de verdade; a tabela completa fica na aba
            linhas = [(l["veredito"] == "melhor", l["nome"], _diferenca(l))
                      for l in cmp["linhas"] if l["veredito"] in ("melhor", "pior")]
            linhas.append((True, "Tabela completa na aba Otimizar",
                           "inclui o que ficou sem diferença mensurável e os avisos da medição"))
            ganhou = any(l["veredito"] == "melhor" for l in cmp["linhas"])
            dlg.concluir_linhas(cmp["resumo"], tema.VERDE if ganhou else tema.TEXTO, linhas)
        self._mostrar_comparacao()

    def _descartar(self):
        comparador.descartar()
        self._mostrar_comparacao()

    def _reiniciar(self):
        if perguntar(self, "Reiniciar agora?", "O PC será reiniciado em 10 segundos. Salve o que estiver aberto antes.",
                     "Reiniciar", "Cancelar", perigo=True):
            from core.sistema import executar
            executar(["shutdown", "/r", "/t", "10", "/c", "Otimizador Windows 11: reinício para medir o depois"])
