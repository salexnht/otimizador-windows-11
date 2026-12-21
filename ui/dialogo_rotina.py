"""Configuração do botão "Otimizar agora": o que ele fecha, limpa e aplica. Salvar = o botão passa a
fazer exatamente isso, sem perguntar de novo."""

import tkinter as tk

import customtkinter as ctk

from core import limpeza, rotina
from core.formato import formatar_bytes
from ui import tema
from ui.dialogos import _Modal


class DialogoRotina(_Modal):
    def __init__(self, master, cfg: dict, abertos: list[dict], ao_salvar, instalados: list[dict] | None = None):
        super().__init__(master, "Configurar o botão Otimizar agora", 760, 680)
        self._ao_salvar = ao_salvar
        self._cfg = cfg
        ctk.CTkLabel(self, text="O que o botão faz", font=tema.fonte(18, "bold"), text_color=tema.TEXTO,
                     anchor="w").pack(fill="x", padx=24, pady=(20, 2))
        ctk.CTkLabel(self, text="Escolha uma vez. Depois, um clique em \"Otimizar agora\" faz tudo sozinho.",
                     font=tema.fonte(12), text_color=tema.TEXTO_SEC, anchor="w").pack(fill="x", padx=24)

        corpo = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=tema.BORDA)
        corpo.pack(fill="both", expand=True, padx=14, pady=10)

        # ---------------------------------------------------------- programas
        self._titulo(corpo, "1. Fechar estes programas")
        self._nota(corpo, "Normal: o programa recebe o pedido de fechar (como clicar no X); se tiver algo sem salvar, "
                          "ele pergunta e fica aberto. O que só se esconde perto do relógio é fechado mesmo assim. "
                          "\"Finalizar tarefa\": encerra na hora, como no Gerenciador de Tarefas — o que não foi "
                          "salvo se perde. Programas do Windows, drivers, o antivírus, anti-cheats e o Xbox não "
                          "aparecem aqui. Cuidado: fechar Claude, Codex ou node encerra esses assistentes no meio do "
                          "que estiverem fazendo.")
        escolhidos = {x["nome"]: x for x in cfg["fechar"]}
        self._escolhidos = escolhidos
        busca = ctk.CTkFrame(corpo, fg_color="transparent")
        busca.pack(fill="x", padx=8, pady=(0, 6))
        self._busca = ctk.CTkEntry(busca, placeholder_text="🔍  Procurar programa…", height=32, font=tema.fonte(12),
                                   fg_color=tema.PAINEL, border_color=tema.BORDA)
        self._busca.pack(side="left", fill="x", expand=True)
        self._busca.bind("<KeyRelease>", lambda _e: self._filtrar())
        todos = tk.Frame(corpo, bg=tema.FUNDO)
        todos.pack(fill="x", padx=8, pady=(0, 4))
        self._var_todos = tk.BooleanVar(value=False)
        self._var_fin_todos = tk.BooleanVar(value=False)
        opc = dict(bg=tema.FUNDO, activebackground=tema.FUNDO, selectcolor=tema.PAINEL, bd=0, highlightthickness=0,
                   cursor="hand2", font=tema.fonte_tk(12, "bold"))
        tk.Checkbutton(todos, text=" Selecionar todos", variable=self._var_todos, fg=tema.TEXTO,
                       activeforeground=tema.TEXTO, command=self._marcar_todos, **opc).pack(side="left", padx=(8, 0))
        tk.Checkbutton(todos, text=" Finalizar tarefa em todos", variable=self._var_fin_todos, fg=tema.VERMELHO,
                       activeforeground=tema.VERMELHO, command=self._finalizar_todos, **opc).pack(side="right", padx=4)
        ctk.CTkButton(busca, text="+ Adicionar outro programa…", height=32, corner_radius=8, font=tema.fonte(12, "bold"),
                      fg_color=tema.PAINEL, hover_color=tema.PAINEL_HOVER, border_width=1, border_color=tema.BORDA,
                      command=self._adicionar).pack(side="left", padx=(8, 0))

        self._progs = {}
        self._linhas = []                      # (seção, frame, texto para busca)
        nomes_abertos = {a["nome"] for a in abertos}
        instalados = [i for i in (instalados or []) if i["nome"] not in nomes_abertos]
        nomes_inst = {i["nome"] for i in instalados}
        extras = [{"nome": x["nome"], "rotulo": x["rotulo"], "extra": True} for x in cfg["fechar"]
                  if x["nome"] not in nomes_abertos and x["nome"] not in nomes_inst]

        self._sec_abertos = self._secao(corpo, f"Abertos agora ({len(abertos)})")
        for a in abertos:
            info = f"{formatar_bytes(a['ram'])} de RAM" + (" · com janela" if a["janela"] else " · em segundo plano")
            self._linha(self._sec_abertos, a["nome"], a["rotulo"], info, a.get("sugerido"))
        if not abertos:
            self._nota(self._sec_abertos, "Nenhum programa seu aberto agora.")
        self._sec_inst = self._secao(corpo, f"Instalados — fecha quando estiverem abertos ({len(instalados) + len(extras)})")
        for a in extras + instalados:
            self._linha(self._sec_inst, a["nome"], a["rotulo"],
                        "adicionado por você" if a.get("extra") else "não está aberto agora",
                        a["nome"] in rotina.SUGERIDOS)

        # ---------------------------------------------------------- limpeza
        self._titulo(corpo, "2. Limpar")
        self._limpar = {}
        for a in limpeza.ALVOS:
            f = ctk.CTkFrame(corpo, fg_color=tema.PAINEL, corner_radius=10)
            f.pack(fill="x", padx=8, pady=2)
            v = ctk.BooleanVar(value=a.id in cfg["limpar"])
            ctk.CTkCheckBox(f, text=a.nome, variable=v, font=tema.fonte(13, "bold"), fg_color=tema.DESTAQUE
                            ).pack(side="left", padx=10, pady=8)
            aviso = rotina.AVISO_LIMPEZA.get(a.id)
            if aviso:
                ctk.CTkLabel(f, text="⚠ " + aviso, font=tema.fonte(11), text_color=tema.AMBAR).pack(side="left")
            elif a.requer_admin:
                ctk.CTkLabel(f, text="precisa de administrador", font=tema.fonte(11),
                             text_color=tema.TEXTO_SEC).pack(side="left")
            self._limpar[a.id] = v

        # ---------------------------------------------------------- extras
        self._titulo(corpo, "3. Também")
        self._comparar = ctk.BooleanVar(value=cfg.get("comparar", True))
        ctk.CTkCheckBox(corpo, text="Comparar o antes e o depois (mede 10 s antes e 10 s depois e mostra no Painel)",
                        variable=self._comparar, font=tema.fonte(12), fg_color=tema.DESTAQUE
                        ).pack(anchor="w", padx=16, pady=4)
        self._dns = ctk.BooleanVar(value=cfg["dns"])
        self._ajustes = ctk.BooleanVar(value=cfg["ajustes"])
        for var, txt in ((self._dns, "Limpar o cache de DNS"),
                         (self._ajustes, "Aplicar os ajustes da Otimização Segura que faltarem (com ponto de "
                                         "restauração; desfazíveis pelo Histórico)")):
            ctk.CTkCheckBox(corpo, text=txt, variable=var, font=tema.fonte(12), fg_color=tema.DESTAQUE
                            ).pack(anchor="w", padx=16, pady=4)

        rod = ctk.CTkFrame(self, fg_color="transparent")
        rod.pack(fill="x", padx=24, pady=(0, 18))
        self.botao(rod, "Salvar e otimizar agora", lambda: self._salvar(True)).pack(side="right")
        self.botao(rod, "Só salvar", lambda: self._salvar(False), "secundario").pack(side="right", padx=8)
        self.botao(rod, "Cancelar", self.destroy, "secundario").pack(side="left")

    def _secao(self, master, titulo):
        tk.Label(master, text=titulo, font=tema.fonte_tk(12, "bold"), fg=tema.TEXTO, bg=tema.FUNDO, anchor="w"
                 ).pack(fill="x", padx=10, pady=(8, 2))
        f = tk.Frame(master, bg=tema.FUNDO)
        f.pack(fill="x", padx=8)
        return f

    def _linha(self, secao, nome, rotulo, info, sugerido=False, marcado=None):
        """Linha leve (widgets tk): com dezenas de programas, CTk deixaria a janela lenta para abrir."""
        if nome in self._progs:
            return
        esc = self._escolhidos.get(nome, {})
        f = tk.Frame(secao, bg=tema.PAINEL, highlightthickness=0)
        f.pack(fill="x", pady=1)
        v = tk.BooleanVar(value=(nome in self._escolhidos) if marcado is None else marcado)
        vf = tk.BooleanVar(value=bool(esc.get("forcar")))
        opc = dict(bg=tema.PAINEL, activebackground=tema.PAINEL, selectcolor=tema.FUNDO, bd=0, highlightthickness=0,
                   cursor="hand2")
        tk.Checkbutton(f, text=" " + rotulo, variable=v, fg=tema.TEXTO, activeforeground=tema.TEXTO,
                       font=tema.fonte_tk(12, "bold"), width=28, anchor="w", **opc).pack(side="left", padx=(8, 4), pady=5)
        tk.Label(f, text=info, font=tema.fonte_tk(10), fg=tema.TEXTO_SEC, bg=tema.PAINEL).pack(side="left")
        if sugerido:
            tk.Label(f, text=" comum fechar antes de jogar ", font=tema.fonte_tk(9, "bold"), fg=tema.CIANO,
                     bg=tema.PAINEL_ESCURO).pack(side="left", padx=8)
        tk.Checkbutton(f, text="Finalizar tarefa", variable=vf, fg=tema.VERMELHO, activeforeground=tema.VERMELHO,
                       font=tema.fonte_tk(10), command=lambda: vf.get() and v.set(True), **opc
                       ).pack(side="right", padx=10)
        self._progs[nome] = (rotulo, v, vf)
        self._linhas.append((secao, f, f"{rotulo} {nome}".lower()))

    def _visiveis(self):
        """Nomes das linhas que aparecem agora (com a busca, "todos" vale só para o que foi filtrado)."""
        q = self._busca.get().strip().lower()
        return [n for n, (_sec, _f, t) in zip(self._progs, self._linhas) if not q or q in t]

    def _marcar_todos(self):
        marcar = self._var_todos.get()
        for n in self._visiveis():
            self._progs[n][1].set(marcar)
            if not marcar:
                self._progs[n][2].set(False)
        if not marcar:
            self._var_fin_todos.set(False)

    def _finalizar_todos(self):
        fin = self._var_fin_todos.get()
        for n in self._visiveis():
            self._progs[n][2].set(fin)
            if fin:
                self._progs[n][1].set(True)
        if fin:
            self._var_todos.set(True)

    def _filtrar(self):
        q = self._busca.get().strip().lower()
        for _sec, f, _t in self._linhas:
            f.pack_forget()
        visiveis = set()
        for sec, f, t in self._linhas:
            if not q or q in t:
                f.pack(fill="x", pady=1)
                visiveis.add(sec)
        for sec in (self._sec_abertos, self._sec_inst):
            if sec not in visiveis and not [w for w in sec.winfo_children() if w.winfo_manager()]:
                sec.configure(height=1)        # sem linhas visíveis, o Tk manteria a altura antiga

    def _adicionar(self):
        from tkinter import filedialog, messagebox
        caminho = filedialog.askopenfilename(parent=self, title="Escolha o programa (.exe)",
                                             filetypes=[("Programa", "*.exe")])
        if not caminho:
            return
        import os
        exe = os.path.basename(caminho).lower()
        if rotina.protegido(exe, caminho):
            messagebox.showinfo("Programa protegido", "Esse programa é do Windows, de um driver ou do próprio "
                                "Otimizador e não pode ser fechado pelo botão.", parent=self)
            return
        if exe in self._progs:
            self._progs[exe][1].set(True)
        else:
            self._linha(self._sec_inst, exe, os.path.splitext(os.path.basename(caminho))[0], "adicionado por você",
                        marcado=True)
        self._busca.delete(0, "end")
        self._filtrar()

    def _titulo(self, master, txt):
        ctk.CTkLabel(master, text=txt, font=tema.fonte(14, "bold"), text_color=tema.CIANO, anchor="w"
                     ).pack(fill="x", padx=8, pady=(14, 4))

    def _nota(self, master, txt):
        ctk.CTkLabel(master, text=txt, font=tema.fonte(11), text_color=tema.TEXTO_SEC, anchor="w", justify="left",
                     wraplength=660).pack(fill="x", padx=10, pady=(0, 6))

    def config(self) -> dict:
        cfg = dict(self._cfg)
        cfg["fechar"] = [{"nome": n, "rotulo": r, "forcar": bool(vf.get())}
                         for n, (r, v, vf) in self._progs.items() if v.get()]
        cfg["limpar"] = [i for i, v in self._limpar.items() if v.get()]
        cfg["dns"] = bool(self._dns.get())
        cfg["ajustes"] = bool(self._ajustes.get())
        cfg["comparar"] = bool(self._comparar.get())
        return cfg

    def _salvar(self, rodar: bool):
        cfg = self.config()
        rotina.salvar(cfg)
        self.destroy()
        self._ao_salvar(cfg, rodar)
