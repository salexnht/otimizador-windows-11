"""Aba Limpeza: Analisar (só mede) → marcar → confirmar → limpar. Sem desfazer."""

import shutil
import threading

import customtkinter as ctk

from core import contexto, limpeza
from core.admin import eh_admin
from core.formato import formatar_bytes
from ui import tema
from ui.base import Pagina
from ui.card_tweak import caixa, selo, texto
from ui.dialogos import DialogoProgresso, informar, perguntar

_MARCADOS_PADRAO = {"temp_usuario", "temp_windows"}


class _CardLimpeza(ctk.CTkFrame):
    def __init__(self, master, titulo, descricao, aviso, marcado, ao_mudar):
        super().__init__(master, fg_color=tema.PAINEL, corner_radius=12,
                         border_width=1, border_color=tema.BORDA)
        self.grid_columnconfigure(1, weight=1)
        self.var = ctk.BooleanVar(value=marcado)
        self.check = ctk.CTkCheckBox(self, text="", width=24, variable=self.var, command=ao_mudar,
                                     fg_color=tema.DESTAQUE, hover_color=tema.DESTAQUE_HOVER,
                                     border_color=tema.TEXTO_SEC)
        self.check.grid(row=0, column=0, rowspan=4, sticky="n", padx=(16, 4), pady=16)
        topo = caixa(self)
        topo.grid(row=0, column=1, sticky="ew", padx=(4, 16), pady=(14, 0))
        texto(topo, titulo, 15, "bold", tema.TEXTO).pack(side="left")
        selo(topo, "Sem desfazer", tema.AMBAR, tema.AMBAR_FUNDO).pack(side="left", padx=(10, 0))
        self._desc = texto(self, descricao)
        self._desc.grid(row=1, column=1, sticky="ew", padx=(4, 16), pady=(4, 0))
        linha = 2
        self._aviso = None
        if aviso:
            self._aviso = texto(self, "⚠ " + aviso, 12, "normal", tema.AMBAR)
            self._aviso.grid(row=2, column=1, sticky="ew", padx=(4, 16), pady=(4, 0))
            linha = 3
        self.resultado = texto(self, "Clique em Analisar para medir.", 13, "bold")
        self.resultado.grid(row=linha, column=1, sticky="ew", padx=(4, 16), pady=(8, 14))
        self._largura = 0
        self.bind("<Configure>", self._ajustar, add="+")

    def _ajustar(self, ev):
        if abs(ev.width - self._largura) < 8:
            return
        self._largura = ev.width
        w = max(200, ev.width - 90)
        for l in (self._desc, self._aviso, self.resultado):
            if l is not None:
                l.configure(wraplength=w)

    def mostrar(self, txt, cor=tema.TEXTO):
        self.resultado.configure(text=txt, fg=cor)


class PaginaLimpeza(Pagina):
    titulo = "Limpeza"
    subtitulo = "Libera espaço em disco. Atenção: limpeza NÃO tem desfazer."

    def montar(self):
        self._medicoes: dict[str, limpeza.Medicao] = {}
        self._dism = None
        self._ocupado = False
        self._analisando = False        # medição dos arquivos (rápida)
        self._dism_analisando = False   # análise do DISM (lenta; não trava o resto)

        self._btn_limpar = self.botao_acao("Limpar selecionados", self.limpar)
        self._btn_analisar = self.botao_acao("Analisar", self.analisar, primario=False)
        self.conteudo.grid_columnconfigure(0, weight=1)

        aviso = ctk.CTkFrame(self.conteudo, fg_color=tema.AMBAR_FUNDO, corner_radius=10,
                             border_width=1, border_color=tema.AMBAR)
        aviso.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 8))
        ctk.CTkLabel(aviso, text="⚠  Limpeza NÃO tem desfazer: o que for apagado some de vez. "
                                 "\"Analisar\" só mede — nada é apagado até você confirmar.",
                     font=tema.fonte(13, "bold"), text_color=tema.AMBAR, anchor="w", justify="left",
                     wraplength=800).pack(fill="x", padx=16, pady=12)

        self._lbl_disco = ctk.CTkLabel(self.conteudo, text="", font=tema.fonte(13),
                                       text_color=tema.TEXTO_SEC, anchor="w")
        self._lbl_disco.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))

        self._cards: dict[str, _CardLimpeza] = {}
        linha = 2
        for a in limpeza.ALVOS:
            c = _CardLimpeza(self.conteudo, a.nome, a.descricao, a.aviso,
                             a.id in _MARCADOS_PADRAO, self._atualizar_botoes)
            c.grid(row=linha, column=0, sticky="ew", padx=8, pady=6)
            self._cards[a.id] = c
            linha += 1

        self.secao("Componentes do Windows").grid(row=linha, column=0, sticky="w", padx=12, pady=(14, 4))
        linha += 1
        self._card_dism = _CardLimpeza(
            self.conteudo, "Limpeza de componentes do Windows (DISM)",
            "Roda DISM /StartComponentCleanup: apaga versões antigas de componentes que o Windows "
            "Update deixou guardadas na pasta WinSxS. Pode levar de 5 a 20 minutos.",
            "Depois disso não dá mais para DESINSTALAR as atualizações do Windows que já estão "
            "instaladas. O Windows continua funcionando e atualizando normalmente.",
            False, self._atualizar_botoes)
        self._card_dism.grid(row=linha, column=0, sticky="ew", padx=8, pady=6)

        self._atualizar_disco()
        self._atualizar_botoes()
        self.analisar()

    # ------------------------------------------------------------- análise
    def _atualizar_disco(self):
        try:
            u = shutil.disk_usage("C:\\")
            pct = u.free / u.total * 100
            txt = f"Disco C: {formatar_bytes(u.free)} livres de {formatar_bytes(u.total)} ({pct:.0f}%)"
            ganho = getattr(self, "_livre_antes", None)
            if ganho is not None:
                txt += (f"   ·   Última limpeza: {formatar_bytes(ganho)} → "
                        f"{formatar_bytes(u.free)} livres (reanalisado automaticamente)")
            self._lbl_disco.configure(text=txt, text_color=tema.AMBAR if pct < 15 else tema.TEXTO_SEC)
        except OSError:
            pass

    def analisar(self, incluir_dism: bool = True):
        if self._ocupado or self._analisando:
            return
        self._analisando = True
        self._medicoes.clear()
        for c in self._cards.values():
            c.mostrar("Analisando…", tema.TEXTO_SEC)
        threading.Thread(target=self._medir_tudo, daemon=True).start()

        if incluir_dism and not self._dism_analisando:
            if eh_admin():
                self._dism_analisando = True
                self._card_dism.var.set(False)
                self._card_dism.mostrar("Analisando com o DISM (só leitura; leva 1 a 3 minutos)… "
                                        "Enquanto isso você já pode limpar os outros itens.",
                                        tema.TEXTO_SEC)
                threading.Thread(target=self._medir_dism, daemon=True).start()
            else:
                self._dism = None
                self._card_dism.mostrar("A análise do DISM precisa do app aberto como administrador.",
                                        tema.AMBAR)
        self._atualizar_botoes()

    def _medir_tudo(self):
        res = {}
        for a in limpeza.ALVOS:
            try:
                res[a.id] = limpeza.medir(a)
            except Exception as e:  # nunca deixa a página travada em "Analisando…"
                res[a.id] = e
        self.app.na_ui(self._mostrar_medicoes, res)

    def _mostrar_medicoes(self, res):
        admin = eh_admin()
        for a in limpeza.ALVOS:
            m, card = res[a.id], self._cards[a.id]
            if isinstance(m, Exception):
                card.mostrar(f"Erro ao medir: {m}", tema.VERMELHO)
                continue
            self._medicoes[a.id] = m
            if m.pastas_existentes == 0:
                card.mostrar("Pasta não existe neste PC — nada a limpar.", tema.TEXTO_SEC)
            elif a.requer_admin and not admin and m.n == 0:
                card.mostrar("Precisa do app aberto como administrador para ler esta pasta.", tema.AMBAR)
            else:
                txt = f"{formatar_bytes(m.bytes_total)} para liberar ({m.n} arquivo(s))"
                if m.ignorados_recentes:
                    txt += (f"  ·  {m.ignorados_recentes} recente(s) mantido(s) "
                            f"({formatar_bytes(m.bytes_recentes)})")
                card.mostrar(txt, tema.CIANO if m.bytes_total else tema.TEXTO_SEC)
        self._atualizar_disco()
        self._analisando = False
        self._atualizar_botoes()

    def _medir_dism(self):
        try:
            r = limpeza.analisar_dism()
        except Exception as e:
            r = limpeza.AnaliseDism(False, None, [], str(e))
        self.app.na_ui(self._mostrar_dism, r)

    def _mostrar_dism(self, r):
        self._dism = r
        if not r.ok:
            self._card_dism.mostrar(f"Não foi possível analisar: {r.erro}", tema.AMBAR)
        else:
            cab = {True: "O Windows RECOMENDA a limpeza.", False: "O Windows diz que a limpeza "
                   "não é necessária agora.", None: ""}[r.recomendada]
            cor = tema.CIANO if r.recomendada else tema.TEXTO_SEC
            self._card_dism.mostrar((cab + "\n" if cab else "") + "\n".join(r.linhas), cor)
        self._dism_analisando = False
        self._atualizar_botoes()

    # ------------------------------------------------------------- limpar
    def _selecionados(self):
        alvos = [a for a in limpeza.ALVOS if self._cards[a.id].var.get()
                 and a.id in self._medicoes and self._medicoes[a.id].n > 0]
        return alvos, self._card_dism.var.get()

    def _atualizar_botoes(self):
        alvos, dism = self._selecionados()
        total = sum(self._medicoes[a.id].bytes_total for a in alvos)
        txt = "Limpar selecionados"
        if alvos or dism:
            txt += f" ({formatar_bytes(total)}{' + DISM' if dism else ''})"
        livre = not self._ocupado and not self._analisando
        self._btn_limpar.configure(text=txt, state="normal" if livre and (alvos or dism) else "disabled")
        self._btn_analisar.configure(state="normal" if livre and not self._dism_analisando else "disabled")
        # Não deixa marcar o DISM enquanto a análise dele roda (dois DISM ao mesmo tempo conflitam).
        self._card_dism.check.configure(state="disabled" if self._dism_analisando or self._ocupado
                                        else "normal")

    def limpar(self):
        alvos, dism = self._selecionados()
        if self._ocupado or not (alvos or dism):
            return
        simular = contexto.simular()
        if dism and not simular and not self.app.admin:
            informar(self, "Administrador necessário",
                     "O DISM só roda com o app aberto como administrador (pelo iniciar.bat).")
            return
        linhas = [f"•  {a.nome}: {formatar_bytes(self._medicoes[a.id].bytes_total)}" for a in alvos]
        if dism:
            linhas.append("•  DISM: limpeza de componentes (pode levar até 20 min)")
        total = sum(self._medicoes[a.id].bytes_total for a in alvos)
        texto = "\n".join(linhas) + f"\n\nTotal estimado: {formatar_bytes(total)}"
        if simular:
            texto += "\n\nMODO SIMULAÇÃO: nada será apagado, só registrado no log."
        else:
            texto += "\n\nIsto NÃO tem desfazer. Arquivos em uso serão pulados."
        if not perguntar(self, "Confirmar limpeza", texto,
                         "Simular limpeza" if simular else "Apagar (sem desfazer)", "Cancelar",
                         perigo=not simular):
            return

        self._ocupado = True
        self._atualizar_botoes()
        self._livre_inicio = shutil.disk_usage("C:\\").free
        dlg = DialogoProgresso(self, simular, "Limpando")
        medicoes = {a.id: self._medicoes[a.id] for a in alvos}
        em_ui = self.app.na_ui
        n = len(alvos) + (1 if dism else 0)

        def trabalho():
            linhas_res, liberado = [], 0
            try:
                for i, a in enumerate(alvos):
                    em_ui(dlg.progresso, i, n, f"Limpando: {a.nome}")
                    r = limpeza.limpar(a, medicoes[a.id],
                                       lambda f, i=i: em_ui(dlg.progresso, i + f, n, f"Limpando: {a.nome}"))
                    liberado += r.bytes_liberados
                    linhas_res.append((True, a.nome, r.mensagem))
                if dism:
                    em_ui(dlg.progresso, len(alvos), n,
                          "DISM: limpando componentes… (pode levar vários minutos, não feche o app)")
                    ok, msg = limpeza.limpar_dism()
                    linhas_res.append((ok, "DISM: limpeza de componentes", msg))
            except Exception as e:
                linhas_res.append((False, "Erro inesperado", str(e)))
            em_ui(self._terminou, dlg, linhas_res, liberado, simular, dism)

        threading.Thread(target=trabalho, daemon=True).start()

    def _terminou(self, dlg, linhas, liberado, simular, dism_rodou):
        self._ocupado = False
        if simular:
            titulo, cor = "Simulação concluída — nada foi apagado", tema.AMBAR
        else:
            titulo, cor = f"Concluído: {formatar_bytes(liberado)} liberados", tema.VERDE
        if any(not ok for ok, *_ in linhas):
            cor = tema.AMBAR
        livre = shutil.disk_usage("C:\\").free
        linhas.append((True, "Espaço livre no C:",
                       f"Antes: {formatar_bytes(self._livre_inicio)}  →  Agora: {formatar_bytes(livre)}. "
                       "A página foi reanalisada automaticamente: os números atrás desta janela "
                       "já mostram o que sobrou."))
        if not simular:
            self._livre_antes = self._livre_inicio
        dlg.concluir_linhas(titulo, cor, linhas)
        self._atualizar_botoes()
        # Só reanalisa o DISM (lento) se ele acabou de rodar de verdade.
        self.analisar(incluir_dism=dism_rodou and not simular)
