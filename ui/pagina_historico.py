"""Aba Histórico (V2): estado real de cada alteração, conflitos, sessões, exportação,
ponto de restauração e log.

Regras de segurança da tela:
- "Desfazer tudo" ignora itens alterados fora do app (não sobrescreve automaticamente).
- Para um item alterado fora do app o usuário escolhe: "Restaurar original" (com
  confirmação explícita) ou "Manter como está" (o app para de controlar o item).
"""

import json
import os
import threading
from datetime import datetime

import customtkinter as ctk

from core import apps, backup, catalogo, historico, inicializacao, logger, restore_point
from ui import tema
from ui.base import Pagina
from ui.card_tweak import caixa, selo, texto
from ui.dialogos import _Modal, informar, perguntar
from ui.fluxo import executar_mudancas

COR_ESTADO = {
    historico.APLICADA: (tema.VERDE, "#0F2A1C"),
    historico.PENDENTE_REINICIO: (tema.CIANO, "#0B2238"),
    historico.EXTERNO: (tema.AMBAR, tema.AMBAR_FUNDO),
    historico.FALHOU: (tema.VERMELHO, tema.VERMELHO_FUNDO),
    historico.DESCONHECIDO: (tema.TEXTO_SEC, tema.BORDA),
    historico.CONFLITO_RECUPERACAO: (tema.VERMELHO, tema.VERMELHO_FUNDO),
}
NOMES_STATUS_SESSAO = {
    "concluida": "concluída", "concluida_com_falhas": "concluída com falhas",
    "cancelada": "cancelada", "interrompida": "interrompida", "em_andamento": "em andamento",
}


def _data(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return iso or "?"


def mapa_tweaks() -> dict:
    """{id: tweak} de tudo o que o app conhece (fixos + inicialização + apps)."""
    mapa = dict(catalogo.todos())
    mapa.update({t.id: t for t in inicializacao.tweaks_inicializacao()})
    try:
        mapa.update({t.id: t for t in apps.tweaks_apps()})
    except Exception:
        pass
    return mapa


class PaginaHistorico(Pagina):
    titulo = "Histórico"
    subtitulo = "Tudo o que o app alterou: estado real, sessões e desfazer individual, por sessão ou total."

    def montar(self):
        self._ocupado = False
        self._carregando = False
        self._itens = {}          # id -> item do histórico (com estado verificado)
        self._mapa = {}
        self._widgets = []
        self.conteudo.grid_columnconfigure(0, weight=1)

        self._btn_tudo = self.botao_acao("Desfazer tudo", self.desfazer_tudo)
        self._btn_tudo.configure(fg_color=tema.VERMELHO, hover_color="#D93A4A")
        self._btn_exportar = self.botao_acao("Exportar JSON", self.exportar, primario=False)
        self._btn_atualizar = self.botao_acao("⟳", self.recarregar, primario=False)
        self._btn_atualizar.configure(width=40)

        self._aviso = ctk.CTkFrame(self.conteudo, fg_color=tema.AMBAR_FUNDO, corner_radius=10,
                                   border_width=1, border_color=tema.AMBAR)
        self._lbl_aviso = texto(self._aviso, "", 12, "bold", tema.AMBAR, tema.AMBAR_FUNDO, wraplength=820)
        self._lbl_aviso.pack(fill="x", padx=16, pady=10)

        # Ponto de restauração
        pr = ctk.CTkFrame(self.conteudo, fg_color=tema.PAINEL, corner_radius=12,
                          border_width=1, border_color=tema.BORDA)
        pr.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 8))
        pr.grid_columnconfigure(0, weight=1)
        texto(pr, "Restauração do Sistema", 15, "bold", tema.TEXTO).grid(row=0, column=0, sticky="ew",
                                                                        padx=18, pady=(14, 0))
        self._lbl_ponto = texto(pr, "Último ponto de restauração: lendo…", wraplength=700)
        self._lbl_ponto.grid(row=1, column=0, sticky="ew", padx=18, pady=(4, 14))
        ctk.CTkButton(pr, text="Abrir Restauração do Sistema", height=36, corner_radius=8,
                      font=tema.fonte(13, "bold"), fg_color=tema.PAINEL, hover_color=tema.PAINEL_HOVER,
                      border_width=1, border_color=tema.BORDA, text_color=tema.TEXTO,
                      command=self._abrir_rstrui).grid(row=0, column=1, rowspan=2, padx=18)

        self._sec_itens = self.secao("Alterações ativas")
        self._sec_itens.grid(row=2, column=0, sticky="w", padx=12, pady=(14, 4))
        self._frame_itens = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        self._frame_itens.grid(row=3, column=0, sticky="ew")
        self._frame_itens.grid_columnconfigure(0, weight=1)

        self._sec_sessoes = self.secao("Sessões")
        self._sec_sessoes.grid(row=4, column=0, sticky="w", padx=12, pady=(18, 4))
        self._frame_sessoes = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        self._frame_sessoes.grid(row=5, column=0, sticky="ew")
        self._frame_sessoes.grid_columnconfigure(0, weight=1)

        cab_log = ctk.CTkFrame(self.conteudo, fg_color="transparent")
        cab_log.grid(row=6, column=0, sticky="ew", padx=12, pady=(18, 4))
        self.secao("Log (mais recentes primeiro)").pack(in_=cab_log, side="left")
        self._so_erros = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(cab_log, text="Só erros", variable=self._so_erros, command=self._mostrar_log,
                        font=tema.fonte(12), text_color=tema.TEXTO_SEC, fg_color=tema.DESTAQUE,
                        border_color=tema.TEXTO_SEC).pack(side="right")
        ctk.CTkButton(cab_log, text="Abrir log.txt", width=110, height=28, corner_radius=6,
                      font=tema.fonte(12), fg_color=tema.PAINEL, hover_color=tema.PAINEL_HOVER,
                      border_width=1, border_color=tema.BORDA, text_color=tema.TEXTO,
                      command=self._abrir_log).pack(side="right", padx=10)
        self._txt_log = ctk.CTkTextbox(self.conteudo, height=260, fg_color=tema.PAINEL,
                                       border_width=1, border_color=tema.BORDA, corner_radius=10,
                                       font=ctk.CTkFont("Consolas", 12), text_color=tema.TEXTO_SEC,
                                       wrap="none")
        self._txt_log.grid(row=7, column=0, sticky="ew", padx=8, pady=(0, 12))

        self.recarregar()

    def ao_mostrar(self):
        self.recarregar()

    # ------------------------------------------------------------- leitura
    def recarregar(self):
        if self._carregando or self._ocupado:
            return
        self._carregando = True
        self._atualizar_botoes()
        threading.Thread(target=self._ler, daemon=True).start()

    def _ler(self):
        dados = {"erro": None}
        try:
            st = historico.inicializar()
            mapa = mapa_tweaks()
            if historico.usando_sqlite():
                itens = historico.verificar(mapa)          # só lê o sistema e classifica
                sessoes = historico.listar_sessoes(15)
                conflitos = {c["chave"]: c for c in historico.conflitos_pendentes()}
                ativos_sessao = {s["id"]: historico.itens_ativos_da_sessao(s["id"]) for s in sessoes}
            else:   # modo legado: lista simples, sem estados
                itens = {i: dict(v, tweak_id=i, estado=historico.DESCONHECIDO,
                                 observacao="modo legado (sem verificação de estado)")
                         for i, v in backup.listar().items()}
                sessoes, ativos_sessao, conflitos = [], {}, {}
            agora = {}   # descrição do estado atual, lida aqui (thread de fundo) e não na tela
            for id_, it in itens.items():
                t = mapa.get(id_)
                if t is not None and it.get("estado") in (historico.APLICADA, historico.PENDENTE_REINICIO):
                    try:
                        agora[id_] = t.descrever(t.capturar())
                    except Exception:
                        pass
            dados.update(st=st, mapa=mapa, itens=itens, sessoes=sessoes, ativos_sessao=ativos_sessao,
                         agora=agora, conflitos=conflitos)
        except Exception as e:
            dados.update(erro=str(e), st=historico.status(), mapa={}, itens={}, sessoes=[], ativos_sessao={},
                         agora={}, conflitos={})
        self.app.na_ui(self._mostrar, dados)
        self.app.na_ui(self._mostrar_ponto, restore_point.ultimo_ponto())

    def _mostrar_ponto(self, p):
        if p is None:
            self._lbl_ponto.configure(text="Nenhum ponto de restauração encontrado (ou a Proteção do "
                                           "Sistema está desligada / o app não é administrador).",
                                      fg=tema.AMBAR)
        else:
            self._lbl_ponto.configure(
                text=f"Último ponto de restauração: \"{p.descricao}\" — {p.data:%d/%m/%Y %H:%M}.\n"
                     "Restaurar um ponto volta o Windows inteiro (registro, serviços, drivers) para "
                     "aquele momento. Seus arquivos pessoais não são afetados.", fg=tema.TEXTO_SEC)

    def _limpar(self):
        for w in self._widgets:
            w.destroy()
        self._widgets = []

    def _mostrar(self, d):
        self._carregando = False
        self._itens, self._mapa, self._conflitos = d["itens"], d["mapa"], d["conflitos"]
        self._limpar()

        avisos = list(d["st"].get("avisos", []))
        if d["st"].get("recuperacao") and not d["conflitos"]:
            avisos = [a.replace("aguardando sua escolha", "— já resolvido(s) por você") for a in avisos]
        if d["erro"]:
            avisos.append(f"Erro ao ler o histórico: {d['erro']}")
        if d["st"].get("migracao"):
            m = d["st"]["migracao"]
            avisos.append(f"Histórico migrado para a V2: {m['itens']} alterações e {m['eventos_log']} linhas "
                          f"do log preservadas. Cópia de segurança em data/{historico.PASTA_COPIAS}.")
        if avisos:
            self._lbl_aviso.configure(text="⚠  " + "\n⚠  ".join(avisos))
            self._aviso.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 8))
        else:
            self._aviso.grid_forget()

        # ---------------- itens
        itens = d["itens"]
        self._sec_itens.configure(text=f"ALTERAÇÕES ATIVAS ({len(itens)})")
        if not itens:
            l = texto(self._frame_itens, "Nenhuma alteração ativa: tudo está como antes do app.", 13,
                      fundo=tema.FUNDO)
            l.grid(row=0, column=0, sticky="w", padx=12, pady=6)
            self._widgets.append(l)
        for i, (id_, it) in enumerate(itens.items()):
            self._widgets.append(self._linha_item(i, id_, it, d["mapa"].get(id_), d["agora"].get(id_)))

        # ---------------- sessões
        sessoes = d["sessoes"]
        self._sec_sessoes.configure(text=f"SESSÕES (últimas {len(sessoes)})" if sessoes else "SESSÕES")
        if not sessoes:
            msg = ("O histórico de sessões começa a partir da V2." if historico.usando_sqlite()
                   else "Sessões indisponíveis no modo legado.")
            l = texto(self._frame_sessoes, msg, 12, fundo=tema.FUNDO)
            l.grid(row=0, column=0, sticky="w", padx=12, pady=4)
            self._widgets.append(l)
        for i, s in enumerate(sessoes):
            self._widgets.append(self._linha_sessao(i, s, d["ativos_sessao"].get(s["id"], [])))

        self._mostrar_log()
        self._atualizar_botoes()

    def _linha_item(self, i, id_, it, t, agora=None):
        estado = it.get("estado") or historico.DESCONHECIDO
        borda = tema.AMBAR if estado == historico.EXTERNO else (
            tema.VERMELHO if t is not None and t.risco == "alto" else tema.BORDA)
        f = ctk.CTkFrame(self._frame_itens, fg_color=tema.PAINEL, corner_radius=10, border_width=1,
                         border_color=borda)
        f.grid(row=i, column=0, sticky="ew", padx=8, pady=4)
        f.grid_columnconfigure(0, weight=1)
        topo = caixa(f)
        topo.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 0))
        texto(topo, it.get("nome", id_), 14, "bold", tema.TEXTO).pack(side="left")
        cor, fundo = COR_ESTADO.get(estado, COR_ESTADO[historico.DESCONHECIDO])
        selo(topo, historico.NOMES_ESTADO.get(estado, estado), cor, fundo).pack(side="left", padx=(10, 0))

        quando = it.get("aplicado_em") or it.get("data")
        partes = [f"Aplicado em {_data(quando)}"] if quando else []
        if agora:
            partes.append("Agora: " + agora)
        if it.get("observacao"):
            partes.append(it["observacao"])
        if isinstance(t, apps.AppTweak):
            partes.append("Desfazer abre a Microsoft Store para reinstalar.")
        if estado == historico.PENDENTE_REINICIO:
            partes.append("Reinicie o PC para esta alteração valer.")
        texto(f, "  ·  ".join(partes), 12, "normal",
              tema.AMBAR if estado == historico.EXTERNO else tema.TEXTO_SEC,
              wraplength=720).grid(row=1, column=0, sticky="ew", padx=16, pady=(2, 10))

        botoes = caixa(f)
        botoes.grid(row=0, column=1, rowspan=2, padx=12)
        if estado == historico.CONFLITO_RECUPERACAO:
            self._botao(botoes, "Escolher versão", lambda: self._escolher_versao(id_), "perigo")
        elif t is None:
            self._botao(botoes, "Esquecer", lambda: self._esquecer(id_, it.get("nome", id_)), "neutro")
        elif estado == historico.EXTERNO:
            self._botao(botoes, "Restaurar original", lambda: self._restaurar_forcado(t), "perigo")
            self._botao(botoes, "Manter como está", lambda: self._aceitar(id_, it.get("nome", id_)), "neutro")
        else:
            self._botao(botoes, "Desfazer", lambda: self._desfazer([t]), "normal")
        return f

    def _linha_sessao(self, i, s, ativos):
        f = ctk.CTkFrame(self._frame_sessoes, fg_color=tema.PAINEL, corner_radius=10, border_width=1,
                         border_color=tema.BORDA)
        f.grid(row=i, column=0, sticky="ew", padx=8, pady=3)
        f.grid_columnconfigure(0, weight=1)
        sim = "  [SIMULAÇÃO]" if s["simulacao"] else ""
        texto(f, f"Sessão #{s['id']} — {_data(s['inicio'])} — {s['origem'] or '?'}{sim}", 13, "bold",
              tema.TEXTO).grid(row=0, column=0, sticky="ew", padx=16, pady=(8, 0))
        ponto = {"criado": "ponto de restauração criado", "recente": "ponto de restauração reaproveitado",
                 "simulado": "simulação", "falhou": "SEM ponto de restauração"}.get(s["ponto_status"] or "", "")
        linha = (f"{s['descricao'] or ''}  ·  {s['ok']}/{s['total']} com sucesso  ·  "
                 f"{NOMES_STATUS_SESSAO.get(s['status'], s['status'])}" + (f"  ·  {ponto}" if ponto else ""))
        if ativos:
            linha += f"  ·  {len(ativos)} alteração(ões) desta sessão ainda ativa(s)"
        texto(f, linha, 12, wraplength=720).grid(row=1, column=0, sticky="ew", padx=16, pady=(2, 8))
        if ativos and not s["simulacao"]:
            b = caixa(f)
            b.grid(row=0, column=1, rowspan=2, padx=12)
            self._botao(b, f"Desfazer sessão ({len(ativos)})", lambda: self._desfazer_sessao(s, ativos), "normal")
        return f

    def _botao(self, master, txt, cmd, estilo):
        cores = {"normal": (tema.PAINEL, tema.CIANO, tema.CIANO),
                 "perigo": (tema.VERMELHO_FUNDO, tema.VERMELHO, tema.VERMELHO),
                 "neutro": (tema.PAINEL, tema.BORDA, tema.TEXTO_SEC)}[estilo]
        ctk.CTkButton(master, text=txt, height=30, corner_radius=8, font=tema.fonte(12, "bold"),
                      fg_color=cores[0], hover_color=tema.PAINEL_HOVER, border_width=1,
                      border_color=cores[1], text_color=cores[2], command=cmd).pack(pady=2, fill="x")

    def _mostrar_log(self):
        linhas = list(reversed(logger.ler_linhas(400)))
        if self._so_erros.get():
            linhas = [l for l in linhas if "| ERRO" in l or "FALHOU" in l]
        self._txt_log.configure(state="normal")
        self._txt_log.delete("1.0", "end")
        self._txt_log.insert("1.0", "\n".join(linhas) if linhas else "(vazio)")
        self._txt_log.configure(state="disabled")

    # ------------------------------------------------------------- ações
    def _reversiveis(self):
        """Itens que 'Desfazer tudo' pode reverter sem sobrescrever mudanças externas."""
        ok, conflito = [], []
        for id_, it in self._itens.items():
            t = self._mapa.get(id_)
            if t is None:
                continue
            if it.get("estado") == historico.CONFLITO_RECUPERACAO:
                continue          # bloqueado até o usuário escolher a versão
            (conflito if it.get("estado") == historico.EXTERNO else ok).append(t)
        return ok, conflito

    def _atualizar_botoes(self):
        ok, _c = self._reversiveis()
        livre = not self._ocupado and not self._carregando
        self._btn_tudo.configure(text=f"Desfazer tudo ({len(ok)})", state="normal" if ok and livre else "disabled")
        self._btn_atualizar.configure(state="normal" if livre else "disabled")
        self._btn_exportar.configure(state="normal" if livre and historico.usando_sqlite() else "disabled")

    def desfazer_tudo(self):
        ok, conflito = self._reversiveis()
        if not ok:
            return
        msg = (f"{len(ok)} alteração(ões) voltarão ao valor original salvo pelo app. Na próxima tela "
               "você vê a lista completa antes de confirmar.")
        if conflito:
            msg += (f"\n\n{len(conflito)} item(ns) alterado(s) fora do app NÃO entram (para não sobrescrever "
                    "mudanças feitas por você ou por outro programa). Resolva-os individualmente.")
        if perguntar(self, "Desfazer tudo?", msg, "Continuar", "Cancelar"):
            self._desfazer(ok)

    def _desfazer(self, tweaks, forcar=False, origem="Histórico"):
        if self._ocupado:
            return
        if executar_mudancas(self, [(t, False) for t in tweaks], self._terminou, origem=origem, forcar=forcar):
            self._ocupado = True
            self._atualizar_botoes()

    def _desfazer_sessao(self, s, ativos):
        tweaks = [self._mapa[i] for i in ativos if i in self._mapa]
        conflito = [t for t in tweaks if self._itens.get(t.id, {}).get("estado") == historico.EXTERNO]
        tweaks = [t for t in tweaks if t not in conflito]
        if not tweaks:
            informar(self, "Nada a desfazer", "Os itens desta sessão que ainda estão ativos foram "
                                              "alterados fora do app. Resolva-os individualmente.")
            return
        msg = f"Desfazer as {len(tweaks)} alteração(ões) ainda ativas da sessão #{s['id']} ({_data(s['inicio'])})?"
        if conflito:
            msg += f"\n\n{len(conflito)} item(ns) alterado(s) fora do app ficam de fora."
        if perguntar(self, "Desfazer sessão", msg, "Continuar", "Cancelar"):
            self._desfazer(tweaks, origem=f"Histórico (desfazer sessão #{s['id']})")

    def _restaurar_forcado(self, t):
        if perguntar(self, "Restaurar o valor original?",
                     f"\"{t.nome}\" foi alterado FORA do app depois de aplicado (por você, pelo Windows "
                     "ou por outro programa).\n\nRestaurar agora vai SOBRESCREVER essa mudança e voltar ao "
                     "valor que existia antes do app. Tem certeza?",
                     "Restaurar mesmo assim", "Cancelar", perigo=True):
            self._desfazer([t], forcar=True, origem="Histórico (restauração confirmada)")

    def _aceitar(self, id_, nome):
        if perguntar(self, "Manter como está?",
                     f"O app vai parar de controlar \"{nome}\" e deixar a configuração como está agora. "
                     "O valor original continua guardado no histórico (exportável), mas o item sai da "
                     "lista de desfazer. Nada é alterado no Windows.", "Manter como está", "Cancelar"):
            historico.aceitar_externo(id_)
            logger.info(nome, "Mudança feita fora do app aceita pelo usuário; item deixa de ser controlado")
            self.recarregar()

    def _escolher_versao(self, id_):
        c = self._conflitos.get(id_)
        if c is None:
            informar(self, "Conflito", "Este conflito já foi resolvido. Atualize a tela.")
            return
        d = _EscolhaVersao(self, c, self._itens.get(id_, {}).get("nome") or id_)
        self.wait_window(d)
        if d.escolha is None:
            return
        v = historico.resolver_conflito(c["id"], d.escolha)
        logger.info(self._itens.get(id_, {}).get("nome", id_), f"Conflito de recuperação resolvido: {v['fonte']}")
        self.recarregar()

    def _terminou(self, _res, _erro):
        self._ocupado = False
        self.recarregar()

    def _esquecer(self, id_, nome):
        if perguntar(self, "Esquecer este item?",
                     f"\"{nome}\" sai da lista de alterações ativas. O registro continua no histórico. "
                     "Nada é alterado no Windows.", "Esquecer", "Cancelar"):
            backup.remover(id_, "esquecido pelo usuário (função não encontrada no PC)")
            logger.info(nome, "Removido do histórico ativo pelo usuário (item não encontrado no PC)")
            self.recarregar()

    def exportar(self):
        try:
            caminho = historico.exportar_json()
        except Exception as e:
            informar(self, "Erro", f"Não foi possível exportar: {e}")
            return
        logger.info("Histórico", f"Exportado para {caminho}")
        if perguntar(self, "Histórico exportado",
                     f"Arquivo salvo em:\n{caminho}\n\nDeseja abrir a pasta?", "Abrir pasta", "Fechar"):
            try:
                os.startfile(os.path.dirname(caminho))
            except OSError:
                pass

    def _abrir_rstrui(self):
        try:
            restore_point.abrir_restauracao_sistema()
        except OSError as e:
            informar(self, "Erro", f"Não foi possível abrir a Restauração do Sistema: {e}")

    def _abrir_log(self):
        try:
            os.startfile(logger.caminho_log())
        except OSError as e:
            informar(self, "Erro", f"Não foi possível abrir o log: {e}")

class _EscolhaVersao(_Modal):
    """Mostra as versões divergentes de um item após uma recuperação e deixa o usuário escolher.
    Nada é alterado no Windows: só o que o histórico considera o 'original' do item."""

    def __init__(self, master, conflito, nome: str):
        super().__init__(master, "Conflito de recuperação", 760, 560)
        self.escolha = None
        texto(self, f"Qual versão de \"{nome}\" está correta?", 17, "bold", tema.TEXTO,
              tema.FUNDO, wraplength=700).pack(fill="x", padx=24, pady=(20, 4))
        texto(self, "Depois de uma recuperação, as fontes abaixo discordam sobre este item. O app não escolhe "
                    "sozinho. Escolher só define o que o histórico guarda; nada muda no Windows. Em geral, as "
                    "fontes que concordam entre si e a mais recente são as mais confiáveis.",
              12, "normal", tema.TEXTO_SEC, tema.FUNDO, wraplength=700).pack(fill="x", padx=24, pady=(0, 10))
        lista = ctk.CTkScrollableFrame(self, fg_color=tema.PAINEL, corner_radius=10)
        lista.pack(fill="both", expand=True, padx=24)
        for i, v in enumerate(conflito["versoes"]):
            f = ctk.CTkFrame(lista, fg_color=tema.FUNDO, corner_radius=8)
            f.pack(fill="x", padx=8, pady=5)
            f.grid_columnconfigure(0, weight=1)
            texto(f, v["fonte"], 14, "bold", tema.TEXTO, tema.FUNDO).grid(row=0, column=0, sticky="w",
                                                                          padx=12, pady=(8, 0))
            situacao = (f"ATIVO — aplicado em {_data(v.get('aplicado_em'))}" if v["ativo"]
                        else f"NÃO ativo — {v.get('estado') or 'revertido'}")
            if v.get("original") is None:
                orig = "nenhum (esta fonte não guarda valor original para o item)"
            else:
                orig = json.dumps(v["original"], ensure_ascii=False)
                orig = orig[:240] + ("…" if len(orig) > 240 else "")
            texto(f, f"{situacao}\nOriginal guardado: {orig}", 12,
                  "normal", tema.TEXTO_SEC, tema.FUNDO, wraplength=520).grid(row=1, column=0, sticky="w",
                                                                              padx=12, pady=(2, 8))
            ctk.CTkButton(f, text="Usar esta versão", width=140, height=30, corner_radius=8,
                          font=tema.fonte(12, "bold"), fg_color=tema.DESTAQUE, hover_color=tema.DESTAQUE_HOVER,
                          command=lambda i=i: self._usar(i)).grid(row=0, column=1, rowspan=2, padx=12)
        rod = ctk.CTkFrame(self, fg_color="transparent")
        rod.pack(fill="x", padx=24, pady=14)
        self.botao(rod, "Decidir depois", self.destroy, "secundario").pack(side="right")

    def _usar(self, i):
        self.escolha = i
        self.destroy()
