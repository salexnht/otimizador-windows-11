"""Janela principal: barra lateral + área de conteúdo trocável."""

import platform
import queue
import traceback

import tkinter as tk

import customtkinter as ctk

from ui import tema, visual
from ui.paginas import GRUPO_DE, GRUPOS, PAGINAS

NOME_APP = "Otimizador Windows 11"
from core.versao import VERSAO  # noqa: E402,F401


class App(ctk.CTk):
    def __init__(self, simular: bool, admin: bool, aba_inicial: str | None = None, diagnostico: bool = True):
        super().__init__()
        self.simular = simular
        self.admin = admin
        # Motor de diagnóstico: criado já (as abas o consultam), mas só AVALIA alguns segundos depois de
        # abrir, numa thread — nunca atrasa a abertura nem trava a tela.
        self.diagnostico = None
        if diagnostico:
            from core.inteligencia.servico import Servico
            self.diagnostico = Servico()

        ctk.set_appearance_mode("dark")
        tema.ESCALA = ctk.ScalingTracker.get_widget_scaling(self)
        self.title(NOME_APP + ("  —  MODO SIMULAÇÃO" if simular else ""))
        self.geometry("1180x760")
        self.minsize(980, 620)
        self.configure(fg_color=tema.FUNDO)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._paginas = {}        # chave -> instância (criadas sob demanda)
        self._botoes_nav = {}     # chave -> botão
        self._pagina_atual = None

        self._montar_faixa_simulacao()
        self._montar_barra_lateral()
        self._montar_area_conteudo()
        self._montar_rodape()

        # Fila para threads de trabalho pedirem atualizações de tela com segurança
        # (o Tkinter só pode ser usado pela thread principal).
        self._fila_ui: queue.Queue = queue.Queue()
        self._processar_fila()
        if self.diagnostico is not None:
            self.diagnostico.assinar(lambda _s: self.na_ui(self._atualizar_contagem))
            self.diagnostico.iniciar()

        chaves = [k for k, *_ in PAGINAS]
        if aba_inicial not in chaves:
            aba_inicial = self._aba_ao_abrir(chaves)
        self.mostrar_pagina(aba_inicial)

    @staticmethod
    def _aba_ao_abrir(chaves) -> str:
        """Depois do reinício de uma otimização, abre direto na aba Otimizar (medir o depois).
        Custo: ler um JSON pequeno."""
        try:
            from core import comparador
            s = comparador.situacao()
            if s["fase"] == comparador.FASE_APLICADA and s.get("reiniciou") and s.get("pode_medir"):
                return "otimizar"
        except Exception:
            pass
        return chaves[0]

    def destroy(self):
        """Ao fechar: encerra o monitor (fontes liberam drivers/contadores) e o diagnóstico."""
        try:
            if self.diagnostico is not None:
                self.diagnostico.parar()
            from core.inteligencia import registro as registro_diag
            registro_diag.fechar_todos()
        except Exception:
            pass
        try:
            from core import monitor
            if monitor._MONITOR is not None:
                monitor._MONITOR.encerrar()      # fontes fechadas: não pode ser reaproveitado
                monitor._MONITOR = None
        except Exception:
            pass
        try:   # cancela agendamentos pendentes (evita "invalid command name" depois de fechar)
            for ident in self.tk.splitlist(self.tk.call("after", "info")):
                self.tk.call("after", "cancel", ident)   # só desagenda; o destroy limpa os comandos
        except Exception:
            pass
        super().destroy()

    # ------------------------------------------------------- ponte de threads
    def na_ui(self, fn, *args):
        """Pode ser chamado de QUALQUER thread: executa fn(*args) na thread da interface."""
        self._fila_ui.put((fn, args))

    def _processar_fila(self):
        # Agenda a próxima rodada ANTES de processar: se um item abrir um diálogo
        # modal (loop aninhado), continua existindo uma única cadeia de verificação.
        # Fila vazia por um tempo → verifica com menos frequência (economia em repouso);
        # chegou trabalho → volta a 50 ms.
        vazias = getattr(self, "_filas_vazias", 0)
        self.after(50 if vazias < 40 else 250, self._processar_fila)
        processou = False
        try:
            while True:
                fn, args = self._fila_ui.get_nowait()
                processou = True
                try:
                    fn(*args)
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        self._filas_vazias = 0 if processou else vazias + 1

    # ------------------------------------------------------------------ layout
    def _montar_faixa_simulacao(self):
        if not self.simular:
            return
        faixa = ctk.CTkFrame(self, fg_color=tema.AMBAR_FUNDO, corner_radius=0, height=34)
        faixa.grid(row=0, column=0, columnspan=2, sticky="ew")
        ctk.CTkLabel(
            faixa,
            text="⚠  MODO SIMULAÇÃO — nada será alterado no sistema; as ações apenas serão registradas.",
            font=tema.fonte(13, "bold"), text_color=tema.AMBAR,
        ).pack(pady=6)

    def _montar_barra_lateral(self):
        lateral = ctk.CTkFrame(self, width=236, fg_color=tema.LATERAL, corner_radius=18, border_width=1,
                               border_color=tema.BORDA)
        lateral.grid(row=1, column=0, sticky="nsw", padx=(12, 0), pady=12)
        lateral.grid_propagate(False)
        lateral.pack_propagate(False)

        topo = tk.Frame(lateral, bg=tema.LATERAL)
        topo.pack(fill="x", padx=18, pady=(20, 4))
        visual.logo(topo, tema.LATERAL).pack(side="left")
        nomes = tk.Frame(topo, bg=tema.LATERAL)
        nomes.pack(side="left", padx=(12, 0))
        tk.Label(nomes, text="Otimizador", font=tema.fonte_tk(16, "bold"), fg=tema.TEXTO, bg=tema.LATERAL,
                 anchor="w").pack(fill="x")
        tk.Label(nomes, text="Windows 11", font=tema.fonte_tk(11), fg=tema.TEXTO_SEC, bg=tema.LATERAL,
                 anchor="w").pack(fill="x")

        tk.Frame(lateral, height=1, bg=tema.BORDA).pack(fill="x", padx=16, pady=(14, 10))

        self._ultima_do_grupo = {}
        vistos = set()
        for chave, rotulo, icone, _cls in PAGINAS:
            grupo = GRUPO_DE.get(chave)
            if grupo in vistos:
                continue
            if grupo:
                vistos.add(grupo)
                rotulo, icone, _ch = GRUPOS[grupo]
            if chave == "segura":               # separa "ver/medir" de "mudar o PC"
                tk.Frame(lateral, height=1, bg=tema.BORDA).pack(fill="x", padx=16, pady=6)
            alvo = grupo or chave
            btn = ctk.CTkButton(
                lateral,
                text=f"  {icone}    {rotulo}",
                anchor="w",
                height=36,
                corner_radius=10,
                font=tema.FONTE_NAV,
                fg_color="transparent",
                bg_color=tema.LATERAL,
                hover_color=tema.PAINEL_HOVER,
                text_color=tema.TEXTO_SEC,
                command=(lambda g=grupo: self.mostrar_pagina(self._ultima_do_grupo.get(g, GRUPOS[g][2][0])))
                if grupo else (lambda c=chave: self.mostrar_pagina(c)),
            )
            btn.pack(fill="x", padx=12, pady=2)
            self._botoes_nav[alvo] = btn

        tk.Label(lateral, text=f"v{VERSAO}", font=tema.fonte_tk(10), fg=tema.TEXTO_SEC, bg=tema.LATERAL,
                 anchor="w").pack(side="bottom", fill="x", padx=20, pady=14)

    def _montar_area_conteudo(self):
        self.area = ctk.CTkFrame(self, fg_color=tema.FUNDO, corner_radius=0)
        self.area.grid(row=1, column=1, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.area.grid_rowconfigure(0, weight=1)

    def _montar_rodape(self):
        rodape = tk.Frame(self, bg=tema.FUNDO, height=30)
        rodape.grid(row=2, column=0, columnspan=2, sticky="ew", padx=12)
        tk.Frame(rodape, height=1, bg=tema.BORDA).pack(fill="x", side="top")

        def item(rot, val, cor=tema.TEXTO, lado="left"):
            f = tk.Frame(rodape, bg=tema.FUNDO)
            f.pack(side=lado, padx=(12, 12), pady=6)
            if rot:
                tk.Label(f, text=rot, font=tema.fonte_tk(11), fg=tema.TEXTO_SEC, bg=tema.FUNDO).pack(side="left")
            tk.Label(f, text=val, font=tema.fonte_tk(11, "bold" if rot else "normal"), fg=cor,
                     bg=tema.FUNDO).pack(side="left", padx=(6 if rot else 0, 0))

        if self.admin:
            item("", "●  Administrador", tema.VERDE)
        else:
            item("", "●  Sem privilégios de administrador", tema.AMBAR)
        item("Modo", "Simulação" if self.simular else "Real", tema.AMBAR if self.simular else tema.TEXTO)
        item("Windows", platform.version())
        try:                                    # leituras de 1 vez, instantâneas
            import os
            import shutil
            import psutil
            ram = psutil.virtual_memory().total / 1024 ** 3
            item("Memória", f"{ram:.0f} GB".replace(".", ","))
            item("Processador", f"{os.cpu_count()} núcleos lógicos")
            livre = shutil.disk_usage("C:\\").free / 1024 ** 3
            item("C:", f"{livre:.0f} GB livres".replace(".", ","))
        except Exception:
            pass

    def _atualizar_contagem(self):
        """Mostra na barra lateral quantas recomendações merecem atenção (nada quando não há)."""
        btn = self._botoes_nav.get("recomendacoes")
        rel = self.diagnostico.relatorio if self.diagnostico else None
        if btn is None or rel is None:
            return
        rotulo, icone = next((r, i) for k, r, i, _c in PAGINAS if k == "recomendacoes")
        n = len(rel.recomendacoes)
        btn.configure(text=f"  {icone}   {rotulo}" + (f"  ({n})" if n else ""))

    # -------------------------------------------------------------- navegação
    def _criar_pagina(self, chave: str):
        """Cria a página (atrás da atual) e a mantém: voltar a ela é só 'trazer para a frente'."""
        cls = next(c for k, _r, _i, c in PAGINAS if k == chave)
        pg = cls(self.area, self)
        pg.grid(row=0, column=0, sticky="nsew")
        if self._pagina_atual is not None:
            pg.lower(self._paginas[self._pagina_atual])
        self._paginas[chave] = pg
        return pg

    def abas_do_grupo(self, cls):
        """(chave desta aba, [(chave, rótulo)] do grupo dela) — ou None se ela não é de um grupo."""
        chave = next((k for k, _r, _i, c in PAGINAS if c is cls), None)
        grupo = GRUPO_DE.get(chave)
        if not grupo:
            return None
        rot = {k: r for k, r, _i, _c in PAGINAS}
        return chave, [(k, rot[k]) for k in GRUPOS[grupo][2]]

    @property
    def pagina_atual(self):
        return self._pagina_atual

    def mostrar_pagina(self, chave: str):
        """Cada aba é criada na PRIMEIRA vez que é aberta (sem pré-montagem: pré-montar as 11 abas
        causava travamentos de 1,3–2,6 s logo após abrir o app). Ela aparece na hora com
        "Carregando…" e o conteúdo entra no ciclo seguinte; depois fica montada (troca instantânea)."""
        if chave == self._pagina_atual:
            return
        if self._pagina_atual is not None:
            anterior = self._paginas[self._pagina_atual]
            anterior._mostrar_quando_pronta = False
            if anterior.pronta:
                anterior.ao_ocultar()
        pg = self._paginas.get(chave) or self._criar_pagina(chave)
        pg.tkraise()
        pg._reposicionar_grupo()
        self._pagina_atual = chave
        if pg.pronta:
            pg.ao_mostrar()
        else:                                    # montagem logo em seguida: mostra quando terminar
            pg._mostrar_quando_pronta = True

        grupo = GRUPO_DE.get(chave)
        if grupo:
            self._ultima_do_grupo[grupo] = chave
        for k, btn in self._botoes_nav.items():
            if k == (grupo or chave):
                btn.configure(fg_color=tema.DESTAQUE, hover_color=tema.DESTAQUE_HOVER,
                              text_color=tema.TEXTO, font=tema.FONTE_NAV_ATIVA)
            else:
                btn.configure(fg_color="transparent", hover_color=tema.PAINEL_HOVER,
                              text_color=tema.TEXTO_SEC, font=tema.FONTE_NAV)
