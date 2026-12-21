"""Aba Recomendações (Etapa 4b): o que o diagnóstico encontrou, com as evidências.

Tela principal enxuta: resumo, o que merece atenção, preferências, o que AINDA NÃO foi verificado
(sempre visível) e a saúde dos discos. Detalhes técnicos, informações, verificações sem achados e
itens ignorados ficam recolhidos. Nada é alterado sem um clique seu; "Aplicar" usa o fluxo normal
(confirmação, ponto de restauração, backup do original, sessão no Histórico V2).
"""

import time

import customtkinter as ctk

from core.inteligencia import modelo as M
from core.inteligencia import resultados as RS
from ui import tema
from ui.base import Pagina
from ui.card_tweak import caixa, link, selo, texto

COR_NIVEL = {M.CONFIRMADO: (tema.VERMELHO, tema.VERMELHO_FUNDO), M.HIPOTESE: (tema.AMBAR, tema.AMBAR_FUNDO),
             M.OBSERVACAO: (tema.CIANO, "#0B2238")}
COR_TIPO = {M.PROBLEMA: tema.AMBAR, M.MANUTENCAO: tema.CIANO, M.PREFERENCIA: tema.TEXTO_SEC,
            M.INFORMATIVO: tema.TEXTO_SEC}
EXPLICA_NIVEL = {M.OBSERVACAO: "Observação: um fato medido, sem juízo de valor.",
                 M.HIPOTESE: "Hipótese: os dados são compatíveis com uma causa, mas há outra explicação possível "
                             "(escrita abaixo).",
                 M.CONFIRMADO: "Problema confirmado: o critério completo foi atendido e as explicações alternativas "
                               "conhecidas foram descartadas."}
ROTULO_ORIGEM = {M.DOCUMENTADO: "documentado", M.HEURISTICA: "limite nosso (heurística)",
                 M.DISPOSITIVO: "informado pelo dispositivo/Windows", M.CONTADORES: "interpretação de contadores",
                 M.MEDIDO: "medido neste PC"}
ROTULO_ESTADO = {RS.CORRIGIDO: ("Corrigido: o diagnóstico não encontra mais o problema", tema.VERDE),
                 RS.PERSISTE: ("O problema ainda aparece no diagnóstico", tema.AMBAR),
                 RS.DESFEITO: ("Desfeito pelo Histórico", tema.TEXTO_SEC),
                 RS.AGUARDANDO: ("Aguardando nova verificação", tema.TEXTO_SEC)}


def _hora(t):
    return time.strftime("%d/%m %H:%M", time.localtime(t)) if t else "?"


def pode_desfazer(r) -> str:
    if r.ajuste:
        return "Sim, pelo Histórico (com ponto de restauração e o valor original guardado)."
    if r.regra == "R1":
        return "Não se aplica: o app não altera a BIOS."
    return "Não se aplica: o app não altera nada; a ação, se houver, é sua."


class CardRecomendacao(ctk.CTkFrame):
    def __init__(self, master, pagina, r, voltou: str | None = None, compacto: bool = False):
        cor_n, fundo_n = COR_NIVEL.get(r.nivel, (tema.TEXTO_SEC, tema.BORDA))
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=12, border_width=1,
                         border_color=cor_n if r.tipo == M.PROBLEMA else tema.BORDA)
        self.r, self.pagina = r, pagina
        topo = caixa(self)
        topo.pack(fill="x", padx=14, pady=(10, 2))
        selo(topo, M.ROTULO_TIPO.get(r.tipo, "?"), COR_TIPO.get(r.tipo, tema.TEXTO_SEC), tema.BORDA).pack(side="left")
        selo(topo, M.ROTULO_NIVEL.get(r.nivel, "?"), cor_n, fundo_n).pack(side="left", padx=6)
        texto(topo, r.titulo, 13, "bold", tema.TEXTO).pack(side="left", padx=4)
        larg = 880
        if voltou:
            texto(self, f"↻  Voltou porque a situação mudou: {voltou}", 11, "bold", tema.CIANO,
                  wraplength=larg).pack(fill="x", padx=14)
        if r.resumo:
            texto(self, r.resumo, 12, "normal", tema.TEXTO, wraplength=larg).pack(fill="x", padx=14, pady=(2, 2))
        if not compacto:
            if r.evidencias:
                texto(self, "Evidências:", 11, "bold").pack(fill="x", padx=14, pady=(4, 0))
                for e in r.evidencias[:3]:
                    texto(self, f"•  {e.texto}", 11, wraplength=larg).pack(fill="x", padx=22)
            for rot, val in (("Sugerido", r.acao), ("Risco", r.risco), ("Pode desfazer", pode_desfazer(r))):
                if val:
                    texto(self, f"{rot}: {val}", 11, "normal", tema.TEXTO_SEC, wraplength=larg).pack(
                        fill="x", padx=14, pady=(3, 0))
        else:
            for e in r.evidencias[:2]:
                texto(self, f"•  {e.texto}", 11, wraplength=larg).pack(fill="x", padx=22)
        barra = caixa(self)
        barra.pack(fill="x", padx=14, pady=(8, 10))
        if r.ajuste and not compacto:
            self.btn_aplicar = self._botao(barra, "Aplicar ajuste…", lambda: pagina.aplicar(r), tema.DESTAQUE)
        if r.situacao == M.ACHADO and r.tipo != M.INFORMATIVO:
            self._botao(barra, "Ignorar", lambda: pagina.pedir_ignorar(r))
            self._botao(barra, "Adiar 7 dias", lambda: pagina.decidir("adiar", r))
        if r.regra == "R13" and r.situacao == M.ACHADO:
            self._botao(barra, "Silenciar avisos", lambda: pagina.decidir("silenciar", r))
        self._lnk = link(barra, "Detalhes técnicos  ▸", self.alternar_detalhes)
        self._lnk.pack(side="right")
        self._det = None
        if r.chave in pagina.detalhes_abertos:
            self.alternar_detalhes()

    @staticmethod
    def _botao(pai, txt, cmd, cor=tema.BORDA):
        b = ctk.CTkButton(pai, text=txt, height=28, width=10, corner_radius=8, font=tema.fonte(11, "bold"),
                          fg_color=cor, hover_color=tema.PAINEL_HOVER, command=cmd)
        b.pack(side="left", padx=(0, 6))
        return b

    def alternar_detalhes(self):
        if self._det is not None:
            self._det.destroy()
            self._det = None
            self.pagina.detalhes_abertos.discard(self.r.chave)
            self._lnk.configure(text="Detalhes técnicos  ▸")
            return
        self.pagina.detalhes_abertos.add(self.r.chave)
        self._lnk.configure(text="Detalhes técnicos  ▾")
        r = self._det = caixa(self, tema.FUNDO)
        r.pack(fill="x", padx=14, pady=(0, 10))
        x = self.r
        linhas = [(EXPLICA_NIVEL.get(x.nivel, ""), tema.TEXTO_SEC)]
        linhas += [(f"•  {e.texto}  [{ROTULO_ORIGEM.get(e.origem, e.origem)}]", tema.TEXTO_SEC) for e in x.evidencias]
        if x.alternativa:
            linhas.append((f"Outra explicação possível: {x.alternativa}", tema.AMBAR))
        if x.nao_sabemos:
            linhas.append((f"O que não sabemos: {x.nao_sabemos}", tema.TEXTO_SEC))
        linhas.append((f"Regra {x.regra} · item {x.objeto}", "#5F7196"))
        for txt, cor in linhas:
            if txt:
                texto(r, txt, 11, "normal", cor, tema.FUNDO, wraplength=860).pack(fill="x", padx=10, pady=1)


class PaginaRecomendacoes(Pagina):
    titulo = "Recomendações"
    subtitulo = "O que o diagnóstico encontrou neste PC e por quê. Nada é alterado sem você clicar."

    def montar(self):
        self.servico = getattr(self.app, "diagnostico", None)
        self.detalhes_abertos: set[str] = set()
        self._abertas: set[str] = set()
        self._mostrado = None
        self._btn = ctk.CTkButton(self.acoes, text="Verificar agora", width=140, height=36, corner_radius=8,
                                  font=tema.fonte(12, "bold"), fg_color=tema.DESTAQUE,
                                  hover_color=tema.DESTAQUE_HOVER, command=self.verificar_agora)
        self._btn.pack(side="right")
        self._status = texto(self.conteudo, "", 11, "normal", tema.TEXTO_SEC, tema.FUNDO, wraplength=900)
        self._status.pack(fill="x", padx=12, pady=(0, 6))
        self._corpo = caixa(self.conteudo, tema.FUNDO)
        self._corpo.pack(fill="x")
        if self.servico is not None:
            self.servico.assinar(self._ao_mudar)
        self.atualizar()

    def destroy(self):
        if getattr(self, "servico", None) is not None:      # pode ser destruída antes de montar
            self.servico.cancelar(self._ao_mudar)
        super().destroy()

    def _ao_mudar(self, _servico):
        try:
            self.app.na_ui(self.atualizar)
        except Exception:
            pass

    def ao_mostrar(self):
        self.atualizar()

    # ------------------------------------------------------------ atualizar
    def atualizar(self, forcar: bool = False):
        s = self.servico
        if s is None:
            self._status.configure(text="Diagnóstico desativado nesta janela.")
            return
        estado = s.estado
        if estado == "avaliando":
            txt = "Verificando… (a tela continua livre para uso)"
        elif estado == "aguardando":
            txt = "A primeira verificação começa alguns segundos depois de abrir o app, em segundo plano."
        elif estado == "erro":
            txt = f"A última verificação falhou: {s.erro}. As outras abas não são afetadas."
        else:
            dur = s.custo["ultima_s"] or 0
            dur = "menos de 0,1 s" if dur < 0.1 else f"{dur:.1f} s".replace(".", ",")
            txt = f"Última verificação: {_hora(s.ultima)} (levou {dur}, em segundo plano)." if s.ultima else ""
        self._status.configure(text=txt, fg=tema.AMBAR if estado == "erro" else tema.TEXTO_SEC)
        self._btn.configure(state="disabled" if estado == "avaliando" else "normal")
        rel = s.relatorio
        if rel is not None and (forcar or rel is not self._mostrado):
            self._mostrado = rel
            self._reconstruir(rel)
        # Durante uma reavaliação a recomendação pode estar desatualizada: não deixa aplicar.
        for c in getattr(self, "cards", {}).values():
            if hasattr(c, "btn_aplicar"):
                c.btn_aplicar.configure(state="disabled" if estado != "pronto" else "normal",
                                        text="Verificando…" if estado == "avaliando" else "Aplicar ajuste…")

    def verificar_agora(self):
        if self.servico is not None:
            self.servico.verificar_agora()
            self.atualizar()

    # ------------------------------------------------------------ montar a tela
    def _secao(self, titulo):
        # dentro de _corpo (é limpo a cada atualização); mesmo visual de Pagina.secao
        texto(self._corpo, titulo.upper(), 12, "bold", tema.CIANO, tema.FUNDO).pack(anchor="w", padx=12, pady=(14, 4))

    def _recolhivel(self, chave, titulo, n, montar):
        if not n:
            return
        aberta = chave in self._abertas
        lnk = texto(self._corpo, f"{'▾' if aberta else '▸'}  {titulo} ({n})", 12, "bold", tema.CIANO, tema.FUNDO,
                    cursor="hand2")
        lnk.pack(anchor="w", padx=12, pady=(12, 2))
        lnk.bind("<Button-1>", lambda _e: self._alternar(chave))
        if aberta:
            montar()

    def _alternar(self, chave):
        self._abertas.symmetric_difference_update({chave})
        self.atualizar(forcar=True)

    def _reconstruir(self, rel):
        for w in self._corpo.winfo_children():
            w.destroy()
        self.cards = {}
        avisos = list(rel.registro.get("avisos") or [])
        if rel.registro.get("modo") == "indisponivel":
            avisos.insert(0, "Registro de diagnósticos indisponível: as recomendações aparecem normalmente, mas suas "
                             "decisões (ignorar, adiar) não serão lembradas nesta sessão.")
        for a in avisos:
            texto(self._corpo, f"⚠  {a}", 11, "normal", tema.AMBAR, tema.FUNDO, wraplength=900).pack(
                fill="x", padx=12, pady=1)
        # resumo
        concluidas = {r.regra for r in rel.todos() if r.situacao in (M.NADA, M.ACHADO)}
        pendentes = rel.nao_avaliadas + rel.observando
        if rel.recomendacoes:
            cor, fundo = tema.AMBAR, tema.AMBAR_FUNDO
            txt = f"⚠  {len(rel.recomendacoes)} recomendação(ões) merece(m) atenção"
        else:
            cor, fundo = tema.VERDE, "#0E2A1B"
            txt = f"✔  Nenhum problema identificado nas {len(concluidas)} verificações concluídas"
        banner = ctk.CTkFrame(self._corpo, fg_color=fundo, corner_radius=12, border_width=1, border_color=cor)
        banner.pack(fill="x", padx=8, pady=(4, 2))
        texto(banner, txt, 15, "bold", cor, fundo).pack(anchor="w", padx=16, pady=(10, 0))
        sub = []
        if pendentes:
            sub.append(f"{len({r.regra for r in pendentes})} verificação(ões) ainda não puderam ser concluídas "
                       "(veja abaixo o motivo de cada uma).")
        if not rel.recomendacoes:
            sub.append("O programa não inventa sugestões: só aparece aqui o que tem evidência.")
        texto(banner, " ".join(sub), 11, "normal", tema.TEXTO_SEC, fundo, wraplength=880).pack(
            anchor="w", padx=16, pady=(2, 10))
        # o que merece atenção
        if rel.recomendacoes:
            self._secao("Merece atenção")
            for r in rel.recomendacoes:
                self._card(r, rel.voltaram.get(r.chave))
        if rel.preferencias:
            self._secao("Preferências (não são problemas)")
            for r in rel.preferencias:
                self._card(r)
        if pendentes:
            self._secao("Ainda não verificado")
            for r in pendentes:
                pref = "Em observação" if r.situacao == M.OBSERVANDO else "Não avaliado"
                texto(self._corpo, f"•  {r.titulo} — {pref}: {r.motivo}", 11, "normal", tema.TEXTO_SEC, tema.FUNDO,
                      wraplength=900).pack(fill="x", padx=20, pady=1)
        if rel.saude_armazenamento:
            self._secao("Saúde dos discos")
            for a in rel.saude_armazenamento:
                estado = a["estado"]
                cor = (tema.AMBAR if a.get("sinais") else tema.VERDE if estado.startswith("Saudável") else
                       tema.TEXTO_SEC if estado.startswith("Desconhecida") else tema.AMBAR)
                extra = []
                if a.get("sinais"):
                    extra.append(f"{a.get('origem')}: " + "; ".join(a["sinais"]))
                if a.get("silenciado"):
                    extra.append("avisos silenciados por você (continua aparecendo aqui)")
                if not str(a.get("contadores", "")).startswith("disponíveis"):
                    extra.append("contadores detalhados: exigem administrador")
                texto(self._corpo, f"●  {a['nome']} — {estado}" + (f"  ·  {' · '.join(extra)}" if extra else ""),
                      11, "normal", cor, tema.FUNDO, wraplength=900).pack(fill="x", padx=20, pady=1)
        acomp = self.servico.acompanhamento() if self.servico else []
        if acomp:
            self._secao("Ações aplicadas a partir de recomendações")
            for a in reversed(acomp):
                self._linha_acao(a)
        self._recolhivel("info", "Informações", len(rel.informacoes),
                         lambda: [self._card(r, compacto=True) for r in rel.informacoes])
        self._recolhivel("ok", "Verificações concluídas sem achados", len(rel.sem_achados), lambda: [
            texto(self._corpo, f"✔  {r.titulo}", 11, "normal", tema.TEXTO_SEC, tema.FUNDO).pack(anchor="w", padx=24)
            for r in rel.sem_achados])
        ocultas = rel.ignoradas + rel.adiadas + rel.silenciadas + rel.bloqueadas
        self._recolhivel("ocultas", "Ignoradas, adiadas e silenciadas", len(ocultas), lambda: [
            self._linha_oculta(r, rel) for r in ocultas])

    def _card(self, r, voltou=None, compacto=False):
        c = CardRecomendacao(self._corpo, self, r, voltou, compacto)
        c.pack(fill="x", padx=8, pady=4)
        self.cards[r.chave] = c

    def _linha_oculta(self, r, rel):
        linha = caixa(self._corpo, tema.FUNDO)
        linha.pack(fill="x", padx=20, pady=1)
        tipo = ("ignorada" if r in rel.ignoradas else "adiada" if r in rel.adiadas else
                "avisos silenciados" if r in rel.silenciadas else "não recomendada de novo")
        texto(linha, f"•  {r.titulo} — {tipo}" + (f" ({r.motivo})" if r.motivo else ""), 11, "normal",
              tema.TEXTO_SEC, tema.FUNDO).pack(side="left")
        if r not in rel.bloqueadas:
            link(linha, "Reativar", lambda: self.decidir("reativar", r), tema.FUNDO).pack(side="left", padx=10)

    def _linha_acao(self, a):
        m = a.get("motivo_original") or {}
        f = ctk.CTkFrame(self._corpo, fg_color=tema.PAINEL, corner_radius=10)
        f.pack(fill="x", padx=8, pady=3)
        texto(f, f"{_hora(a['t'])} · {m.get('titulo', a['regra'])} · sessão #{a.get('sessao') or '?'} no Histórico",
              12, "bold", tema.TEXTO).pack(fill="x", padx=14, pady=(8, 0))
        ev = "; ".join(e["texto"] for e in (m.get("evidencias") or [])[:2])
        if ev:
            texto(f, f"Motivo original: {ev}", 11, wraplength=880).pack(fill="x", padx=14)
        est = a.get("estado") or {}
        rot, cor = ROTULO_ESTADO.get(est.get("veredito"), ("Ainda não verificado depois da ação", tema.TEXTO_SEC))
        texto(f, f"Estado: {rot}", 11, "normal", cor).pack(fill="x", padx=14)
        des = a.get("desempenho") or {}
        if des:
            texto(f, f"Desempenho: {(des.get('detalhe') or {}).get('texto', des.get('veredito'))}", 11,
                  wraplength=880).pack(fill="x", padx=14, pady=(0, 8))

    # ------------------------------------------------------------ ações
    def decidir(self, tipo, r, motivo=None):
        if self.servico is None:
            return
        try:
            self.servico.decidir(tipo, r.chave, motivo) if tipo == "ignorar" else self.servico.decidir(tipo, r.chave)
        except Exception as e:
            from ui.dialogos import informar
            informar(self, "Não foi possível registrar", f"{e}\n\nO resto do app continua funcionando.")

    def pedir_ignorar(self, r):
        d = ctk.CTkInputDialog(title="Ignorar recomendação",
                               text="Por que ignorar? (opcional — fica registrado e você pode reativar depois)")
        motivo = d.get_input()
        if motivo is None:          # cancelou
            return
        self.decidir("ignorar", r, motivo.strip() or None)

    def aplicar(self, r):
        from core import catalogo
        from ui.dialogos import informar
        from ui.fluxo import executar_mudancas
        if self.servico is None or self.servico.estado != "pronto":   # informação incompleta: não aplica
            return
        tweak = catalogo.todos().get(r.ajuste)
        if tweak is None:
            informar(self, "Ajuste indisponível", "O ajuste ligado a esta recomendação não está disponível.")
            return
        self.servico.preparar_acao(r)
        if not executar_mudancas(self, [(tweak, True)], lambda *_a: self.atualizar(),
                                 origem=f"Recomendação: {r.titulo}"):
            self.servico.cancelar_acao(r.ajuste)
