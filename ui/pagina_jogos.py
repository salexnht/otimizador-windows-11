"""Aba Jogos (Etapa 5b): PresentMon (instalar/selecionar/remover), escolher o jogo, medir o FPS, ver o
resultado (números, gráfico do tempo de quadro com as travadas, hipótese do limite), histórico por jogo e
comparação antes × depois de uma otimização (só quando é honesta).

Peso: nada roda com a aba fechada. Ao abrir: confere o PresentMon (SHA-256 de 1 MB), lista os processos
que usam a GPU (1 amostra de 1 s) e lê o jogos.db — tudo numa thread. A captura só começa no "Medir".
"""

import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog

import customtkinter as ctk

from core import contexto
from core.formato import formatar_bytes
from core.jogos import captura, comparacao, presentmon
from core.jogos import registro as reg_jogos
from ui import tema
from ui.base import Pagina
from ui.card_tweak import caixa, texto
from ui.dialogos import DialogoProgresso, informar, perguntar

ATRASO_S = 10                       # tempo para você voltar ao jogo depois de clicar em Medir
LARGURA_GRAFICO, ALTURA_GRAFICO = 860, 170
COR_SIT = {"completa": tema.VERDE, "parcial": tema.AMBAR, "falhou": tema.VERMELHO, "inconclusiva": tema.TEXTO_SEC}
COR_VER = {"melhor": tema.VERDE, "pior": tema.VERMELHO, "igual": tema.TEXTO_SEC, "inconclusivo": tema.TEXTO_SEC}
TXT_VER = {"melhor": "✔ melhorou", "pior": "✖ piorou", "igual": "= sem diferença mensurável",
           "inconclusivo": "— inconclusivo"}


def _n(v, casas=1, sufixo=""):
    return "—" if v is None else f"{v:.{casas}f}{sufixo}".replace(".", ",")


class PaginaJogos(Pagina):
    titulo = "Jogos"
    subtitulo = "FPS, 1% low e travadas medidos com o PresentMon (Intel). Só mede quando você clica."

    def montar(self):
        self._estado_pm = None
        self._processos = []
        self._capturas = []
        self._sessoes = []
        self._jogo_sel = None
        self._cancelar = None
        self._medindo = False
        self._carregando = False
        self.conteudo.grid_columnconfigure(0, weight=1)
        self._montar_presentmon(0)
        self._montar_medir(1)
        self._card_res = self._card(2)
        texto(self._card_res, "RESULTADO", 12, "bold", tema.CIANO).pack(fill="x", padx=18, pady=(14, 4))
        self._res_corpo = caixa(self._card_res)
        self._res_corpo.pack(fill="x", padx=18, pady=(0, 14))
        texto(self._res_corpo, "Nenhuma captura escolhida ainda.").pack(fill="x")
        self._montar_historico(3)
        self._montar_comparacao(4)

    def _card(self, linha):
        c = ctk.CTkFrame(self.conteudo, fg_color=tema.PAINEL, corner_radius=12, border_width=1,
                         border_color=tema.BORDA)
        c.grid(row=linha, column=0, sticky="ew", padx=8, pady=6)
        return c

    def _botao(self, master, txt, cmd, prim=True, largura=0):
        return ctk.CTkButton(master, text=txt, command=cmd, height=32, corner_radius=8, width=largura or 140,
                             font=tema.fonte(12, "bold"), fg_color=tema.DESTAQUE if prim else tema.PAINEL,
                             hover_color=tema.DESTAQUE_HOVER if prim else tema.PAINEL_HOVER,
                             border_width=0 if prim else 1, border_color=tema.BORDA)

    def _opcoes(self, master, valores, cmd=None, largura=320):
        return ctk.CTkOptionMenu(master, values=valores or ["—"], command=cmd, width=largura, height=30,
                                 font=tema.fonte(12), fg_color=tema.FUNDO, button_color=tema.BORDA,
                                 button_hover_color=tema.PAINEL_HOVER, dropdown_font=tema.fonte(12))

    # ================================================================ PresentMon
    def _montar_presentmon(self, linha):
        c = self._card(linha)
        texto(c, "PRESENTMON", 12, "bold", tema.CIANO).pack(fill="x", padx=18, pady=(14, 4))
        self._lbl_pm = texto(c, "Verificando…", 13, "normal", tema.TEXTO)
        self._lbl_pm.pack(fill="x", padx=18)
        f = caixa(c)
        f.pack(fill="x", padx=18, pady=(8, 4))
        self._b_instalar = self._botao(f, "Instalar", self.instalar)
        self._b_instalar.pack(side="left", padx=(0, 8))
        self._b_manual = self._botao(f, "Selecionar arquivo…", self.selecionar, prim=False, largura=170)
        self._b_manual.pack(side="left", padx=(0, 8))
        self._b_remover = self._botao(f, "Remover", self.remover, prim=False)
        self._b_remover.pack(side="left")
        texto(c, "O PresentMon lê eventos do próprio Windows: não injeta nada no jogo. A compatibilidade com "
                 "anti-cheats não é documentada pela Intel — use por sua conta em jogos competitivos.",
              11, wraplength=820).pack(fill="x", padx=18, pady=(4, 14))

    def _mostrar_pm(self, e: presentmon.Estado):
        self._estado_pm = e
        if e.disponivel:
            v = f"versão {e.versao}" if e.versao else "versão não identificada"
            txt = (f"✔ Pronto: {v} ({'validada' if e.validado else 'NÃO validada por nós'}), "
                   f"{'instalado pelo app' if e.origem == 'download' else 'arquivo escolhido por você'}.")
            for a in e.avisos:
                txt += "\n⚠ " + a
            self._lbl_pm.configure(text=txt, fg=tema.VERDE if e.validado else tema.AMBAR)
        else:
            self._lbl_pm.configure(text=f"{e.motivo}. Sem ele não há captura de FPS, tempo de quadro nem "
                                        "travadas (o resto do app funciona normalmente).", fg=tema.AMBAR)
        self._b_instalar.configure(state="disabled" if e.disponivel and e.origem == "download" else "normal")
        self._b_remover.configure(state="normal" if e.origem else "disabled")
        self._atualizar_medir()

    def instalar(self):
        i = presentmon.info_instalacao()
        if not perguntar(self, "Instalar o PresentMon",
                         f"Versão {i['versao']} ({i['arquivo']}, {i['tamanho_texto']}), da página oficial da Intel:\n"
                         f"{i['pagina']}\n\nPara quê: {i['finalidade']}.\nLicença: {i['licenca']}.\n\n"
                         "O arquivo é conferido (tamanho, SHA-256 e assinatura digital da Intel) antes de ser "
                         "usado; se algo não bater, ele é apagado e nada é executado. Fica só em "
                         "data\\ferramentas\\presentmon (nada no PATH, nenhum serviço).",
                         "Baixar e instalar", "Cancelar"):
            return
        self._operacao_pm("Instalando o PresentMon", lambda: presentmon.instalar(True))

    def selecionar(self):
        caminho = filedialog.askopenfilename(parent=self, title="Escolha o PresentMon de console (.exe)",
                                             filetypes=[("Executável", "*.exe")])
        if caminho:
            self._operacao_pm("Conferindo o arquivo", lambda: presentmon.selecionar_manual(caminho))

    def remover(self):
        e = self._estado_pm
        msg = ("Apaga só os arquivos que o app baixou (o executável e o aviso de licença)." if e and e.origem == "download"
               else "O app esquece o arquivo escolhido; o arquivo em si NÃO é apagado.")
        if perguntar(self, "Remover o PresentMon", msg + " As capturas já feitas continuam guardadas.",
                     "Remover", "Cancelar"):
            self._operacao_pm("Removendo", presentmon.remover)

    def _operacao_pm(self, titulo, fn):
        dlg = DialogoProgresso(self, contexto.simular(), titulo)
        dlg.progresso(0, 1, titulo + "…")

        def trabalho():
            try:
                r, erro = fn(), None
            except Exception as ex:
                r, erro = None, ex
            self.app.na_ui(self._fim_operacao_pm, dlg, r, erro)
        threading.Thread(target=trabalho, daemon=True).start()

    def _fim_operacao_pm(self, dlg, r, erro):
        if erro is not None:
            dlg.concluir_linhas("Erro inesperado", tema.VERMELHO, [(False, "Erro", str(erro))])
        else:
            linhas = [(r.ok, r.motivo or "ok", "")] + [(True, "Aviso", a) for a in r.detalhes.get("avisos", [])]
            dlg.concluir_linhas("Concluído" if r.ok else "Não foi feito", tema.VERDE if r.ok else tema.AMBAR, linhas)
        self._recarregar()

    # ================================================================ medir
    def _montar_medir(self, linha):
        c = self._card(linha)
        texto(c, "MEDIR UM JOGO", 12, "bold", tema.CIANO).pack(fill="x", padx=18, pady=(14, 4))
        f = caixa(c)
        f.pack(fill="x", padx=18)
        texto(f, "Jogo:", 13, "normal", tema.TEXTO).pack(side="left", padx=(0, 8))
        self._op_proc = self._opcoes(f, ["Abra o jogo e clique em ⟳"], largura=380)
        self._op_proc.pack(side="left")
        self._botao(f, "⟳", self._recarregar_processos, prim=False, largura=36).pack(side="left", padx=6)
        self._var_todos = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(f, text="mostrar todos os processos", variable=self._var_todos, font=tema.fonte(12),
                        command=self._recarregar_processos, fg_color=tema.DESTAQUE).pack(side="left", padx=8)
        g = caixa(c)
        g.pack(fill="x", padx=18, pady=(10, 0))
        texto(g, "Duração:", 13, "normal", tema.TEXTO).pack(side="left", padx=(0, 8))
        self._dur = ctk.CTkSegmentedButton(g, values=[f"{d} s" for d in captura.DURACOES], font=tema.fonte(12),
                                           selected_color=tema.DESTAQUE)
        self._dur.set(f"{captura.DURACAO_PADRAO} s")
        self._dur.pack(side="left")
        self._var_cena = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(g, text="mesma cena para comparar (benchmark do jogo ou trecho repetível)",
                        variable=self._var_cena, font=tema.fonte(12), fg_color=tema.DESTAQUE).pack(side="left", padx=14)
        h = caixa(c)
        h.pack(fill="x", padx=18, pady=(10, 14))
        self._b_medir = self._botao(h, "▶  Medir", self.medir)
        self._b_medir.pack(side="left")
        self._b_cancelar = self._botao(h, "Cancelar", self.cancelar, prim=False)
        self._lbl_medir = texto(h, f"Ao clicar, você tem {ATRASO_S} s para voltar ao jogo; um aviso sonoro marca o fim.",
                                12)
        self._lbl_medir.pack(side="left", padx=12)
        self._barra = ctk.CTkProgressBar(c, height=8, fg_color=tema.BORDA, progress_color=tema.DESTAQUE)

    def _atualizar_medir(self):
        pronto = bool(self._estado_pm and self._estado_pm.disponivel) and bool(self._processos)
        self._b_medir.configure(state="normal" if pronto and not self._medindo else "disabled")

    def _recarregar_processos(self):
        todos = bool(self._var_todos.get())

        def trabalho():
            try:
                r = captura.listar_processos(mostrar_todos=todos)
            except Exception as e:
                r = {"processos": [], "aviso": str(e)}
            self.app.na_ui(self._mostrar_processos, r)
        self._op_proc.configure(values=["Procurando…"])
        self._op_proc.set("Procurando…")
        threading.Thread(target=trabalho, daemon=True).start()

    def _mostrar_processos(self, r):
        self._processos = r["processos"]
        rot = [f"{p['nome']}  ·  pid {p['pid']}" + (f"  ·  GPU {p['gpu_pct']:.0f}%" if p["gpu_pct"] else "")
               for p in self._processos]
        if not rot:
            rot = ["Nenhum processo usando a GPU — abra o jogo e clique em ⟳"]
        self._op_proc.configure(values=rot)
        self._op_proc.set(rot[0])
        if r.get("aviso"):
            self._lbl_medir.configure(text="⚠ " + r["aviso"], fg=tema.AMBAR)
        self._atualizar_medir()

    def _processo_escolhido(self):
        txt = self._op_proc.get()
        for p in self._processos:
            if txt.startswith(f"{p['nome']}  ·  pid {p['pid']}"):
                return p
        return None

    def medir(self):
        p = self._processo_escolhido()
        if p is None or self._medindo:
            return
        if not contexto.simular() and not self.app.admin:
            informar(self, "Administrador necessário", "O PresentMon só lê os eventos do Windows com o app aberto "
                                                        "como administrador. Feche e abra pelo Otimizador.exe.")
            return
        dur = int(self._dur.get().split()[0])
        comparavel = bool(self._var_cena.get())
        self._medindo = True
        self._cancelar = threading.Event()
        self._atualizar_medir()
        self._b_cancelar.pack(side="left", padx=(8, 0), after=self._b_medir)
        self._barra.pack(fill="x", padx=18, pady=(0, 14))
        self._barra.set(0)
        em_ui = self.app.na_ui
        ev = self._cancelar

        def trabalho():
            for i in range(ATRASO_S, 0, -1):
                em_ui(self._lbl_medir.configure, {"text": f"Começa em {i} s — volte para o jogo…", "fg": tema.CIANO})
                if ev.wait(1):
                    break
            r = None
            if not ev.is_set():
                em_ui(self._lbl_medir.configure, {"text": f"Medindo {p['nome']}…", "fg": tema.CIANO})
                from core.monitor import monitor_padrao
                try:
                    r = captura.capturar(p["pid"], dur, monitor=monitor_padrao(), cancelar=ev, comparavel=comparavel,
                                         admin=self.app.admin,
                                         progresso=lambda t, d: em_ui(self._barra.set, min(1.0, t / d)))
                except captura.CapturaEmAndamento as e:
                    r = {"situacao": "falhou", "motivo": str(e), "resultado": None, "avisos": []}
            em_ui(self._fim_medir, r)
        threading.Thread(target=trabalho, daemon=True).start()

    def cancelar(self):
        if self._cancelar is not None:
            self._cancelar.set()

    def _fim_medir(self, r):
        self._medindo = False
        self._b_cancelar.pack_forget()
        self._barra.pack_forget()
        self._atualizar_medir()
        if r is None:
            self._lbl_medir.configure(text="Cancelado antes de começar.", fg=tema.TEXTO_SEC)
            return
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_OK)
        except Exception:
            pass
        self._lbl_medir.configure(text=f"Última captura: {r['situacao']}" + (f" — {r['motivo']}" if r["motivo"] else ""),
                                  fg=COR_SIT.get(r["situacao"], tema.TEXTO))
        self.mostrar_resultado(r)
        self._recarregar_capturas()

    # ================================================================ resultado
    def mostrar_resultado(self, r: dict):
        for w in self._res_corpo.winfo_children():
            w.destroy()
        c = self._res_corpo
        quando = datetime.fromtimestamp(r["t"]).strftime("%d/%m/%Y %H:%M") if r.get("t") else ""
        cab = f"{r.get('jogo') or ''}  ·  {quando}  ·  {r['situacao'].upper()}"
        texto(c, cab, 14, "bold", COR_SIT.get(r["situacao"], tema.TEXTO)).pack(fill="x")
        if r.get("motivo"):
            texto(c, r["motivo"], 12, wraplength=820).pack(fill="x", pady=(2, 0))
        num = r.get("resultado")
        if not num:
            for a in r.get("avisos") or []:
                texto(c, "⚠ " + a, 11, "normal", tema.AMBAR, wraplength=820).pack(fill="x")
            return
        g = caixa(c)
        g.pack(fill="x", pady=(10, 4))
        q = num["quadro_ms"]
        tr = num["travadas"]
        celulas = [("FPS médio", _n(num["fps_medio"])), ("1% low", _n(num["low_1"])), ("0,1% low", _n(num["low_01"])),
                   ("Tempo de quadro p50 / p95 / p99", f"{_n(q['p50'], 2)} / {_n(q['p95'], 2)} / {_n(q['p99'], 2)} ms"),
                   ("Quadros exibidos / apresentados",
                    f"{num['quadros_exibidos'] if num.get('quadros_exibidos') is not None else '—'} / "
                    f"{num['quadros_apresentados']}"),
                   ("Travadas", f"{tr['quantidade']}")]
        for i, (rot, val) in enumerate(celulas):
            g.grid_columnconfigure(i % 3, weight=1)
            box = caixa(g)
            box.grid(row=i // 3, column=i % 3, sticky="w", pady=4)
            texto(box, rot, 11).pack(anchor="w")
            texto(box, val, 18 if i < 3 else 13, "bold", tema.TEXTO).pack(anchor="w")
        if num.get("serie"):
            self._grafico(c, num)
        lim = num.get("limitante") or {}
        if lim.get("hipotese"):
            texto(c, f"Provável limite: {lim['texto']}.", 12, "bold", tema.TEXTO, wraplength=820
                  ).pack(fill="x", pady=(8, 0))
        # detalhes técnicos: só quando pedidos
        det = caixa(c)
        if num.get("low_1") and num.get("fps_medio") and num["low_1"] > num["fps_medio"]:
            texto(det, "1% low acima da média: os quadros lentos são menos de 1% do total (só as travadas), então o "
                       "percentil 99 ainda é um quadro normal. Veja as travadas no gráfico.", 11, wraplength=820
                  ).pack(fill="x")
        if lim.get("hipotese"):
            texto(det, "É uma hipótese, não uma conclusão. Também pode ser: " + "; ".join(lim["alternativas"]) + ".",
                  11, wraplength=820).pack(fill="x", pady=(4, 0))
        obs = tr.get("observacoes") or []
        if obs:
            linhas = []
            for o in obs[:5]:
                m = ", ".join(f"{k} {v:.0f}%" for k, v in o["monitor"].items()) or "sem leitura do monitor"
                linhas.append(f"{o['t_s']:.1f} s: quadro de {o['ms']:.0f} ms — {m}")
            texto(det, "Nas travadas o monitor registrava (observação, não causa):\n" + "\n".join(linhas), 11,
                  wraplength=820).pack(fill="x", pady=(8, 0))
        custo = r.get("custo") or {}
        pm = custo.get("presentmon") or {}
        if pm.get("cpu_media_pct") is not None:
            texto(det, f"Custo da medição: PresentMon {_n(pm['cpu_media_pct'], 2, '%')} de CPU (pico "
                       f"{_n(pm['cpu_pico_pct'], 1, '%')}), {_n(pm['ram_pico_mb'], 0)} MB de RAM.", 11
                  ).pack(fill="x", pady=(8, 0))
        for a in (num.get("avisos") or []) + (r.get("avisos") or []):
            texto(det, "⚠ " + a, 11, "normal", tema.AMBAR, wraplength=820).pack(fill="x")
        if det.winfo_children():
            lnk = texto(c, "▸  Ver detalhes", 11, "bold", tema.CIANO, cursor="hand2")
            lnk.pack(anchor="w", pady=(8, 0))

            def alternar(_e=None):
                if det.winfo_ismapped():
                    det.pack_forget()
                    lnk.configure(text="▸  Ver detalhes")
                else:
                    det.pack(fill="x", after=lnk)
                    lnk.configure(text="▾  Ocultar detalhes")
            lnk.bind("<Button-1>", alternar)

    def _grafico(self, master, num):
        cv = tk.Canvas(master, width=LARGURA_GRAFICO, height=ALTURA_GRAFICO, bg=tema.FUNDO, highlightthickness=0)
        cv.pack(anchor="w", pady=(8, 0))
        serie = num["serie"]
        p50 = num["quadro_ms"]["p50"]
        topo = max(p50 * 3, num["quadro_ms"]["p99"] * 1.3, 1.0)
        t_fim = max(serie[-1][0], 0.001)
        m, w, h = 34, LARGURA_GRAFICO - 40, ALTURA_GRAFICO - 22

        def xy(t, ms):
            return m + t / t_fim * w, 6 + (1 - min(ms, topo) / topo) * h

        pts = []
        for t, ms in serie:
            pts.extend(xy(t, ms))
        if len(pts) >= 4:
            cv.create_line(*pts, fill=tema.CIANO, width=1)
        y50 = xy(0, p50)[1]
        cv.create_line(m, y50, m + w, y50, fill=tema.TEXTO_SEC, dash=(3, 3))
        cv.create_text(2, y50, text=f"{p50:.1f}", anchor="w", fill=tema.TEXTO_SEC, font=tema.fonte_tk(9))
        cv.create_text(2, 8, text=f"{topo:.0f} ms", anchor="w", fill=tema.TEXTO_SEC, font=tema.fonte_tk(9))
        for tr in num["travadas"]["lista"][:200]:
            x, y = xy(tr["t_s"], tr["ms"])
            cv.create_oval(x - 3, y - 3, x + 3, y + 3, outline=tema.VERMELHO, width=2)
        cv.create_text(m, ALTURA_GRAFICO - 6, text="0 s", anchor="w", fill=tema.TEXTO_SEC, font=tema.fonte_tk(9))
        cv.create_text(m + w, ALTURA_GRAFICO - 6, text=f"{t_fim:.0f} s", anchor="e", fill=tema.TEXTO_SEC,
                       font=tema.fonte_tk(9))
        texto(master, "Tempo de quadro (ms; menor = mais fluido). Linha tracejada = mediana; círculos vermelhos = "
                      "travadas.", 11).pack(fill="x")

    # ================================================================ histórico e comparação
    def _montar_historico(self, linha):
        c = self._card(linha)
        texto(c, "HISTÓRICO DE CAPTURAS", 12, "bold", tema.CIANO).pack(fill="x", padx=18, pady=(14, 4))
        f = caixa(c)
        f.pack(fill="x", padx=18)
        texto(f, "Jogo:", 13, "normal", tema.TEXTO).pack(side="left", padx=(0, 8))
        self._op_jogo = self._opcoes(f, ["—"], cmd=lambda _v: self._mostrar_historico(), largura=380)
        self._op_jogo.pack(side="left")
        self._hist = caixa(c)
        self._hist.pack(fill="x", padx=18, pady=(8, 4))
        self._lbl_espaco = texto(c, "", 11)
        self._lbl_espaco.pack(fill="x", padx=18, pady=(4, 14))

    def _montar_comparacao(self, linha):
        c = self._card(linha)
        texto(c, "FPS ANTES × DEPOIS DE UMA OTIMIZAÇÃO", 12, "bold", tema.CIANO).pack(fill="x", padx=18, pady=(14, 4))
        texto(c, f"Usa só capturas COMPLETAS marcadas como \"mesma cena\", do jogo escolhido acima, com a mesma "
                 f"duração: pelo menos {comparacao.MIN_POR_LADO} de cada lado.", 11, wraplength=820
              ).pack(fill="x", padx=18)
        f = caixa(c)
        f.pack(fill="x", padx=18, pady=(8, 0))
        texto(f, "Otimização:", 13, "normal", tema.TEXTO).pack(side="left", padx=(0, 8))
        self._op_corte = self._opcoes(f, ["—"], cmd=lambda _v: self._mostrar_comparacao(), largura=460)
        self._op_corte.pack(side="left")
        self._cmp = caixa(c)
        self._cmp.pack(fill="x", padx=18, pady=(8, 14))

    def _executaveis(self):
        vistos = {}
        for cap in self._capturas:
            chave = (cap.get("executavel") or cap.get("jogo") or "?")
            vistos.setdefault(chave.lower(), (chave, cap.get("jogo") or chave))
        return list(vistos.values())

    def _recarregar_capturas(self):
        def trabalho():
            db = reg_jogos.JogosDB()
            caps, espaco, limite, erro = [], None, None, None
            try:
                db.abrir()
                if db.disponivel:
                    caps = db.capturas()
                    espaco = reg_jogos.espaco_brutos(db=db)
                    limite = reg_jogos.limite_brutos_mb(db)
                else:
                    erro = "; ".join(db.status.get("avisos", []))
            except Exception as e:
                erro = str(e)
            finally:
                db.fechar()
            sessoes = comparacao.sessoes_de_corte()
            self.app.na_ui(self._capturas_prontas, caps, espaco, limite, erro, sessoes)
        self._leitura = threading.Thread(target=trabalho, daemon=True)
        self._leitura.start()

    def destroy(self):
        """Fechando o app: espera a leitura do jogos.db/histórico terminar (milissegundos) para não deixar
        um arquivo aberto no meio do fechamento."""
        t = getattr(self, "_leitura", None)
        if t is not None and t.is_alive():
            t.join(timeout=2)
        super().destroy()

    def _capturas_prontas(self, caps, espaco, limite, erro, sessoes):
        self._capturas = caps
        self._sessoes = sessoes
        exes = self._executaveis()
        rot = [nome for _exe, nome in exes] or ["Nenhuma captura ainda"]
        atual = self._op_jogo.get()
        self._op_jogo.configure(values=rot)
        self._op_jogo.set(atual if atual in rot else rot[-1])
        cortes = [s["texto"] for s in sessoes] or ["Nenhuma otimização registrada no Histórico"]
        atual = self._op_corte.get()
        self._op_corte.configure(values=cortes)
        self._op_corte.set(atual if atual in cortes else cortes[0])
        if erro:
            self._lbl_espaco.configure(text=f"⚠ Banco de capturas indisponível: {erro}", fg=tema.AMBAR)
        elif espaco is not None:
            self._lbl_espaco.configure(
                text=f"Arquivos brutos (CSV): {formatar_bytes(espaco['bytes'])} em {espaco['arquivos']} arquivo(s), "
                     f"{formatar_bytes(espaco['bytes_preservados'])} preservados · ficam os {reg_jogos.MAX_BRUTOS} mais "
                     f"recentes, até {limite:.0f} MB (preservados nunca são apagados).", fg=tema.TEXTO_SEC)
        self._mostrar_historico()

    def _capturas_do_jogo(self):
        nome = self._op_jogo.get()
        exe = next((e for e, n in self._executaveis() if n == nome), None)
        if exe is None:
            return []
        return [c for c in self._capturas if (c.get("executavel") or c.get("jogo") or "?").lower() == exe.lower()]

    def _mostrar_historico(self):
        for w in self._hist.winfo_children():
            w.destroy()
        caps = list(reversed(self._capturas_do_jogo()))[:12]
        if not caps:
            texto(self._hist, "Nenhuma captura deste jogo.").pack(fill="x")
        for i, cap in enumerate(caps):
            num = cap.get("resultado") or {}
            linha = caixa(self._hist)
            linha.pack(fill="x", pady=1)
            quando = datetime.fromtimestamp(cap["t"]).strftime("%d/%m %H:%M")
            txt = (f"{quando}   {cap['situacao']:<12}  FPS {_n(num.get('fps_medio'))}   1% low {_n(num.get('low_1'))}"
                   f"   {int(cap.get('duracao_pedida') or 0)} s" + ("   · mesma cena" if num.get("comparavel") else ""))
            texto(linha, txt, 12, "normal", COR_SIT.get(cap["situacao"], tema.TEXTO)).pack(side="left")
            ver = tk.Label(linha, text="ver", fg=tema.CIANO, bg=tema.PAINEL, cursor="hand2", font=tema.fonte_tk(12, "bold"))
            ver.pack(side="right", padx=6)
            ver.bind("<Button-1>", lambda _e, c=cap: self.mostrar_resultado(c))
            var = tk.BooleanVar(value=cap["preservada"])
            tk.Checkbutton(linha, text="preservar", variable=var, bg=tema.PAINEL, fg=tema.TEXTO_SEC,
                           selectcolor=tema.FUNDO, activebackground=tema.PAINEL, font=tema.fonte_tk(11),
                           command=lambda c=cap, v=var: self._preservar(c, v.get())).pack(side="right")
        self._mostrar_comparacao()

    def _preservar(self, cap, valor):
        def trabalho():
            db = reg_jogos.JogosDB()
            try:
                db.abrir()
                db.marcar_preservada(cap["id"], valor)
            finally:
                db.fechar()
        threading.Thread(target=trabalho, daemon=True).start()
        cap["preservada"] = valor

    def _mostrar_comparacao(self):
        for w in self._cmp.winfo_children():
            w.destroy()
        corte = next((s for s in self._sessoes if s["texto"] == self._op_corte.get()), None)
        caps = self._capturas_do_jogo()
        if corte is None or not caps:
            texto(self._cmp, "Escolha um jogo com capturas e uma otimização registrada no Histórico.").pack(fill="x")
            return
        r = comparacao.comparar(caps, corte["t"])
        cor = COR_VER.get(r["veredito"], tema.TEXTO)
        texto(self._cmp, r["resumo"], 14, "bold", cor, wraplength=820).pack(fill="x")
        texto(self._cmp, f"Capturas comparáveis: {r['n_antes']} antes, {r['n_depois']} depois"
                         + (f" (de {r['duracao']:.0f} s)" if r["duracao"] else ""), 11).pack(fill="x", pady=(2, 6))
        g = caixa(self._cmp)
        g.pack(fill="x")
        for j, cab in enumerate(("Métrica", "Antes (média, mín–máx)", "Depois (média, mín–máx)", "Diferença", "Resultado")):
            g.grid_columnconfigure(j, weight=1)
            texto(g, cab, 11, "bold").grid(row=0, column=j, sticky="w")
        for i, l in enumerate(r["linhas"], start=1):
            def lado(x):
                return "—" if not x.get("n") else f"{_n(x['media'])} ({_n(x['min'])}–{_n(x['max'])}), n={x['n']}"
            dif = "—" if l.get("diferenca") is None else f"{l['diferenca']:+.1f} ({l['diferenca_pct']:+.1f}%)".replace(".", ",")
            vals = (l["nome"], lado(l["antes"]), lado(l["depois"]), dif, TXT_VER[l["veredito"]])
            for j, v in enumerate(vals):
                texto(g, v, 12, "bold" if j in (3, 4) else "normal",
                      COR_VER[l["veredito"]] if j in (3, 4) else tema.TEXTO).grid(row=i, column=j, sticky="w", pady=2)
        for a in r["avisos"]:
            texto(self._cmp, "⚠ " + a, 11, "normal", tema.AMBAR, wraplength=820).pack(fill="x")

    # ================================================================ ciclo
    def ao_mostrar(self):
        if not self._carregando:
            self._recarregar()

    def _recarregar(self):
        self._carregando = True

        def trabalho():
            try:
                e = presentmon.localizar()
            except Exception as ex:
                e = presentmon.Estado(motivo=f"não foi possível verificar ({ex})")
            self.app.na_ui(self._mostrar_pm, e)
            self.app.na_ui(setattr, self, "_carregando", False)
        threading.Thread(target=trabalho, daemon=True).start()
        if not self._medindo:
            self._recarregar_processos()
        self._recarregar_capturas()
