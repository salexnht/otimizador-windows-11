"""API que a tela (JavaScript) chama: window.pywebview.api.<metodo>(...).

Regras:
- Nada de lógica nova aqui: cada método só chama o que já existe em core/ e devolve dados simples (JSON).
- Chamadas rápidas devolvem o resultado direto. Tarefas longas (otimizar, limpar, aplicar) rodam numa
  thread e avisam a tela por eventos (webui.eventos), com as mesmas confirmações da interface clássica.
- Métodos que começam com "_" não ficam visíveis para a tela.
"""

import os
import platform
import shutil
import threading
import time
from datetime import datetime

from core import contexto
from core.formato import formatar_bytes
from core.versao import VERSAO
from webui.eventos import Eventos, rodar_em_thread


def _saudacao() -> str:
    h = datetime.now().hour
    nome = os.environ.get("USERNAME", "").strip()
    oi = "Bom dia" if 5 <= h < 12 else "Boa tarde" if 12 <= h < 18 else "Boa noite"
    return f"{oi}, {nome}" if nome else oi


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


class Api:
    def __init__(self, admin: bool, diagnostico: bool = True):
        self._admin = admin
        self._ev = Eventos()
        self._rodando = False
        self._ultimo = None                  # (resultado, erro) do último "Otimizar agora"
        self._diag = None
        if diagnostico:
            from core.inteligencia.servico import Servico
            self._diag = Servico()
            self._diag.assinar(lambda _s: self._ev.emitir("diagnostico", **self._diag_resumo()))

    # ------------------------------------------------------------------ ciclo de vida
    def _ligar(self, janela):
        self._ev.janela = janela
        if self._diag is not None:
            self._diag.iniciar()

    def _desligar(self):
        self._ev.cancelar_todas()
        try:
            if self._diag is not None:
                self._diag.parar()
            from core.inteligencia import registro as registro_diag
            registro_diag.fechar_todos()
        except Exception:
            pass
        try:
            from core import monitor
            if monitor._MONITOR is not None:
                monitor._MONITOR.encerrar()
                monitor._MONITOR = None
        except Exception:
            pass

    def responder(self, pid, valor):
        """Resposta da tela a uma pergunta feita no meio de uma tarefa."""
        self._ev.responder(pid, valor)

    # ------------------------------------------------------------------ informações gerais
    def info(self) -> dict:
        """Dados fixos da janela: modo, administrador, versão e a barra de baixo (leituras de 1 vez)."""
        import psutil
        rodape = {"windows": platform.version()}
        try:
            rodape["ram_gb"] = round(psutil.virtual_memory().total / 1024 ** 3)
            rodape["nucleos"] = os.cpu_count()
            rodape["c_livre_gb"] = round(shutil.disk_usage("C:\\").free / 1024 ** 3)
        except Exception:
            pass
        return {"simular": contexto.simular(), "admin": self._admin, "versao": VERSAO,
                "saudacao": _saudacao(), "rodape": rodape}

    def memoria(self) -> dict:
        import psutil
        m = psutil.virtual_memory()
        return {"pct": m.percent, "usado": m.total - m.available, "total": m.total,
                "usado_txt": formatar_bytes(m.total - m.available), "total_txt": formatar_bytes(m.total)}

    # ------------------------------------------------------------------ painel
    def _diag_resumo(self) -> dict:
        rel = self._diag.relatorio if self._diag else None
        if rel is None:
            return {"pronto": False}
        recs = [{"titulo": getattr(r, "titulo", ""), "nivel": getattr(r, "nivel", "")} for r in rel.recomendacoes]
        return {"pronto": True, "recomendacoes": recs, "n": len(recs), "ok": len(rel.sem_achados),
                "avaliadas": len(rel.regras_avaliadas)}

    def painel_resumo(self) -> dict:
        """Mesmas leituras do Painel clássico (cada parte falha sozinha), feitas aqui na thread da chamada."""
        r = {}
        try:
            from core import limpeza
            total = 0
            for a in limpeza.ALVOS:
                if a.id in ("temp_usuario", "temp_windows", "miniaturas", "lixeira"):
                    try:
                        total += limpeza.medir(a).bytes_total
                    except Exception:
                        pass
            r["limpeza"] = {"bytes": total, "txt": formatar_bytes(total)}
        except Exception:
            r["limpeza"] = None
        try:
            from core import catalogo
            estados = [t.get_estado() for _g, t in catalogo.tweaks_seguros()]
            validos = [e for e in estados if e.disponivel]
            pend = sum(1 for e in validos if not e.aplicado)
            r["ajustes"] = {"aplicados": len(validos) - pend, "total": len(validos), "pendentes": pend}
        except Exception:
            r["ajustes"] = None
        try:
            from core import inicializacao
            itens = inicializacao.listar()
            r["inicio"] = {"ativos": sum(1 for i in itens if i.habilitado), "total": len(itens)}
        except Exception:
            r["inicio"] = None
        try:
            from core import rotina
            progs = rotina.programas_abertos()
            r["programas"] = {"n": len(progs), "ram_txt": formatar_bytes(sum(p["ram"] for p in progs)),
                              "com_janela": sum(1 for p in progs if p["janela"])}
        except Exception:
            r["programas"] = None
        try:
            d = shutil.disk_usage("C:\\")
            r["disco"] = {"livre": d.free, "total": d.total, "livre_txt": formatar_bytes(d.free),
                          "total_txt": formatar_bytes(d.total)}
        except Exception:
            r["disco"] = None
        try:
            from core import historico
            s = [x for x in historico.listar_sessoes(5) if x.get("ok")][:1]
            if s:
                x = s[0]
                try:
                    quando = datetime.fromisoformat(x["inicio"]).strftime("%d/%m %H:%M")
                except Exception:
                    quando = ""
                r["ultima"] = {"origem": x.get("origem") or "Alterações", "itens": x.get("ok"), "quando": quando}
        except Exception:
            pass
        try:
            from core import comparador
            r["medir_pendente"] = comparador.situacao().get("fase") == "aplicada"
        except Exception:
            pass
        r["diagnostico"] = self._diag_resumo()
        return r

    # ------------------------------------------------------------------ botão "Otimizar agora"
    def rotina_carregar(self) -> dict:
        from core import rotina
        cfg = rotina.carregar()
        return {"cfg": cfg, "resumo": rotina.resumo(cfg) if cfg["configurado"] else ""}

    def rotina_listas(self) -> dict:
        """Programas abertos e instalados + itens de limpeza para a janela de configuração (leva ~1–3 s)."""
        from core import limpeza, rotina
        try:
            abertos = rotina.programas_abertos()
        except Exception:
            abertos = []
        try:
            instalados = rotina.programas_instalados()
        except Exception:
            instalados = []
        nomes_abertos = {a["nome"] for a in abertos}
        return {
            "abertos": [{"nome": a["nome"], "rotulo": a["rotulo"], "ram_txt": formatar_bytes(a["ram"]),
                         "janela": a["janela"], "sugerido": bool(a.get("sugerido"))} for a in abertos],
            "instalados": [{"nome": i["nome"], "rotulo": i["rotulo"], "sugerido": i["nome"] in rotina.SUGERIDOS}
                           for i in instalados if i["nome"] not in nomes_abertos],
            "limpeza": [{"id": a.id, "nome": a.nome, "aviso": rotina.AVISO_LIMPEZA.get(a.id, ""),
                         "requer_admin": a.requer_admin} for a in limpeza.ALVOS],
            "duracao_s": __import__("core.comparador", fromlist=["x"]).DURACAO_PADRAO_S,
        }

    def rotina_salvar(self, cfg: dict) -> dict:
        from core import rotina
        atual = rotina.carregar()
        atual["fechar"] = [{"nome": str(x["nome"]).lower(), "rotulo": str(x.get("rotulo") or x["nome"]),
                            "forcar": bool(x.get("forcar"))} for x in cfg.get("fechar", []) if x.get("nome")]
        atual["limpar"] = [str(x) for x in cfg.get("limpar", [])]
        for k in ("dns", "ajustes", "comparar"):
            atual[k] = bool(cfg.get(k, atual.get(k)))
        rotina.salvar(atual)
        return self.rotina_carregar()

    def rotina_escolher_exe(self) -> dict:
        """"+ Adicionar outro programa…": escolher um .exe (mesma checagem de protegidos)."""
        import webview
        from core import rotina
        sel = self._ev.janela.create_file_dialog(webview.FileDialog.OPEN, file_types=("Programa (*.exe)",))
        if not sel:
            return {"ok": False}
        caminho = sel[0] if isinstance(sel, (list, tuple)) else sel
        exe = os.path.basename(caminho).lower()
        if rotina.protegido(exe, caminho):
            return {"ok": False, "protegido": True}
        return {"ok": True, "nome": exe, "rotulo": os.path.splitext(os.path.basename(caminho))[0]}

    def precisa_admin(self) -> bool:
        return not self._admin and not contexto.simular()

    def reabrir_como_admin(self) -> str:
        from core.admin import relancar_como_admin
        r = relancar_como_admin()
        if r == "ok":
            threading.Timer(0.3, self._ev.janela.destroy).start()
        return r

    def otimizar_agora(self) -> dict:
        """Mesmo fluxo do Painel clássico: medir o antes (10 s) → rotina → assentar 3 s → medir o depois →
        comparar. Progresso por eventos: 'otimizar_progresso' (pct, texto, fase) e 'otimizar_fim'."""
        from core import rotina
        if self._rodando:
            return {"iniciado": False, "motivo": "rodando"}
        if self.precisa_admin():
            return {"iniciado": False, "motivo": "admin"}
        cfg = rotina.carregar()
        if not cfg["configurado"]:
            return {"iniciado": False, "motivo": "configurar"}
        self._rodando = True
        rodar_em_thread(self._otimizar, cfg)
        return {"iniciado": True, "comparar": cfg.get("comparar", True)}

    def _otimizar(self, cfg):
        from core import comparador, rotina
        comparar = cfg.get("comparar", True)
        ev = self._ev

        def faixa(ini, fim, fase):
            if not comparar:
                ini, fim = 0, 100

            def p(i, n, t):
                pct = ini + (fim - ini) * (i / n if n else 1)
                ev.emitir("otimizar_progresso", pct=min(100, pct), texto=t, fase=fase)
            return p

        antes = depois = cmp = None
        try:
            if comparar:
                p = faixa(0, 25, "antes")
                antes = comparador.medir(comparador.DURACAO_PADRAO_S, ler_boot=lambda: None,
                                         progresso=lambda i, n: p(i, n, f"Medindo o antes… {n - i} s "
                                                                      "(não mexa no PC)"))
            r = rotina.executar(cfg, faixa(25, 75, "otimizar") if comparar else faixa(0, 100, "otimizar"),
                                admin=self._admin, ligar_protecao=self._perguntar_ligar_protecao)
            if comparar and antes:
                p = faixa(75, 100, "depois")
                p(0, 1, "Esperando o PC assentar…")
                time.sleep(3)
                depois = comparador.medir(comparador.DURACAO_PADRAO_S, ler_boot=lambda: None,
                                          progresso=lambda i, n: p(i, n, f"Medindo o depois… {n - i} s"))
                cmp = comparador.comparar_rapido(antes, depois, r["bytes"])
            erro = None
        except Exception as e:
            r, erro = None, e
        self._rodando = False
        self._ultimo = (r, erro)
        ev.emitir("otimizar_fim", **self._resultado_json(r, erro, cmp))

    def _resultado_json(self, r, erro, cmp) -> dict:
        from core import comparador
        simular = contexto.simular()
        if erro is not None:
            return {"erro": str(erro), "simular": simular}
        falhas = sum(1 for ok, *_ in r["linhas"] if not ok)
        partes = []
        if r["fechados"]:
            partes.append(_plural(r["fechados"], "programa fechado", "programas fechados"))
        if r["bytes"]:
            partes.append(f"{formatar_bytes(r['bytes'])} limpos")
        out = {"erro": None, "simular": simular, "falhas": falhas, "partes": partes,
               "fechados": r["fechados"], "bytes": r["bytes"], "bytes_txt": formatar_bytes(r["bytes"]),
               "requer_reinicio": bool(r.get("requer_reinicio")), "cmp": None}
        if cmp is not None:
            linhas = []
            for l in cmp["linhas"]:
                un, d = l["unidade"], l.get("diferenca")
                linhas.append({
                    "id": l["id"], "nome": l["nome"], "veredito": l["veredito"],
                    "antes": comparador.formatar_valor(l.get("antes"), un) if l["id"] != "limpeza" else None,
                    "depois": comparador.formatar_valor(l.get("depois"), un),
                    "dif": None if d is None or l["id"] == "limpeza" or l["veredito"] == "igual" else
                    ("−" if d < 0 else "+") + comparador.formatar_valor(abs(d), un),
                    "dif_abs": comparador.formatar_valor(abs(d), un) if d is not None else None,
                })
            out["cmp"] = {"resumo": cmp["resumo"], "avisos": cmp["avisos"], "linhas": linhas,
                          "hora": datetime.now().strftime("%H:%M"), "duracao_s": comparador.DURACAO_PADRAO_S}
        return out

    # ------------------------------------------------------------------ ajustes (Segura / Agressiva)
    _ABAS = {
        "segura": {"din_titulo": "Programas da inicialização", "din_tipo": "inicio",
                   "din_texto": "Mesmo mecanismo do Gerenciador de Tarefas: o programa não é apagado, só deixa de "
                                "abrir sozinho. Interruptor ligado = inicia com o Windows.",
                   "din_vazio": "Nenhum programa na inicialização.", "aviso": None},
        "agressiva": {"din_titulo": "Remover apps pré-instalados", "din_tipo": "app",
                      "din_texto": "Só aparecem os apps desta lista que estão instalados. Xbox, Game Bar, Gaming "
                                   "Services, Microsoft Store, Instalador de Aplicativos (winget) e Hub de Comentários "
                                   "são protegidos e nunca são removidos. Remoção só para o seu usuário. Desfazer = "
                                   "reinstalar pela Microsoft Store (o app abre a página).",
                      "din_vazio": "Nenhum dos apps pré-instalados da lista está instalado: nada para remover. "
                                   "(Notícias, Clima, Clipchamp, Paciência, Dicas, To Do, Power Automate, Copilot, "
                                   "Mapas, Office Hub, Obter Ajuda, Cortana, Pessoas, Relógio, Dev Home.)",
                      "aviso": "ATENÇÃO: estas otimizações têm efeitos colaterais reais. Leia o \"O que acontece se "
                               "eu mexer nisso\" de cada item. Itens de RISCO ALTO reduzem segurança ou podem "
                               "interferir no Windows Insider (para quem participa). Tudo é desfazível, mas a remoção "
                               "de apps exige reinstalar pela Store."},
    }

    def _fixos(self, aba):
        if aba == "agressiva":
            from core.catalogo_agressivo import tweaks_agressivos
            return tweaks_agressivos()
        from core import catalogo
        return catalogo.tweaks_seguros()

    @staticmethod
    def _tweak_json(t) -> dict:
        from core import hardware_analyzer
        oq = t.o_que_acontece
        dec = hardware_analyzer.decisao(t.id)
        return {"id": t.id, "nome": t.nome, "descricao": t.descricao, "risco": t.risco,
                "requer_reinicio": t.requer_reinicio, "ganho": oq["ganho"], "efeito": oq["efeito_colateral"],
                "desfazer": oq["como_desfazer"],
                "analisador": {"status": dec.get("status"), "politica": dec.get("politica"),
                               "recomendada": bool(dec.get("recomendada")),
                               "justificativa": dec.get("justificativa", "")} if dec else None}

    def ajustes_listar(self, aba: str) -> dict:
        cfg = self._ABAS[aba]
        grupos = []
        for g, t in self._fixos(aba):
            if not grupos or grupos[-1]["nome"] != g:
                grupos.append({"nome": g, "itens": []})
            grupos[-1]["itens"].append(self._tweak_json(t))
        from core import hardware_analyzer
        return {"grupos": grupos, "aviso": cfg["aviso"], "analisador": hardware_analyzer.resumo(),
                "din": {k: cfg[k] for k in ("din_titulo", "din_tipo", "din_texto", "din_vazio")}}

    def ajustes_estados(self, aba: str) -> dict:
        """Estado real de cada item (lido agora) + a lista dinâmica (inicialização ou apps), relida."""
        from core import apps, inicializacao
        if not hasattr(self, "_din"):
            self._din = {}
        erro_din, din = None, []
        try:
            din = inicializacao.tweaks_inicializacao() if aba == "segura" else apps.tweaks_apps()
        except Exception as e:
            erro_din = str(e)
        self._din[aba] = {t.id: t for t in din}
        estados = {}
        for t in [t for _g, t in self._fixos(aba)] + din:
            e = t.get_estado()
            estados[t.id] = {"aplicado": e.aplicado, "detalhe": e.detalhe, "disponivel": e.disponivel}
        lista = []
        for t in din:
            if aba == "segura":
                n = inicializacao.nota(t.item)
                lista.append({"id": t.id, "nome": t.item.nome, "origem": t.item.origem,
                              "nota": list(n) if n else None})
            else:
                lista.append(self._tweak_json(t))
        return {"estados": estados, "din": lista, "erro_din": erro_din}

    def _tweak_por_id(self, aba, tid):
        if aba == "catalogo":                      # ajuste ligado a uma recomendação
            from core import catalogo
            t = catalogo.todos().get(tid)
            if t is None:
                raise KeyError(f"item desconhecido: {tid}")
            return t
        if aba == "historico":
            t = getattr(self, "_mapa_hist", {}).get(tid)
            if t is None:
                raise KeyError(f"item desconhecido: {tid}")
            return t
        for _g, t in self._fixos(aba):
            if t.id == tid:
                return t
        t = getattr(self, "_din", {}).get(aba, {}).get(tid)
        if t is None:
            raise KeyError(f"item desconhecido: {tid}")
        return t

    def lote_previa(self, aba: str, mudancas: list) -> dict:
        """O que a janela de confirmação mostra (mesmo conteúdo da clássica)."""
        from core import backup
        bks = backup.listar()
        itens, reinicio, altos = [], False, 0
        for m in mudancas:
            t = self._tweak_por_id(aba, m["id"])
            aplicar = bool(m["aplicar"])
            item = {"id": t.id, "nome": t.nome, "aplicar": aplicar, "risco": t.risco}
            if aplicar:
                item["passos"] = t.passos_aplicar()
                item["consequencia"] = t.o_que_acontece["efeito_colateral"]
                altos += t.risco == "alto"
            else:
                b = bks.get(t.id)
                item["desfazer"] = (f"Volta ao valor original salvo pelo app em {b['data'].replace('T', ' ')}." if b
                                    else "Sem backup deste item: volta ao PADRÃO DO WINDOWS.")
                item["sem_backup"] = not b
            reinicio |= t.requer_reinicio
            itens.append(item)
        return {"itens": itens, "reinicio": reinicio, "altos": altos, "simular": contexto.simular()}

    def _perguntar_ligar_protecao(self, msg: str) -> bool:
        """Ponto de restauração recusado porque a Proteção do Sistema está desligada no C: (comum em notebooks)."""
        return self._ev.perguntar(
            "Proteção do Sistema desligada",
            "O Windows não criou o ponto de restauração porque a Proteção do Sistema está desligada no disco C: "
            "(muitos notebooks já vêm assim).\n\nLigar agora e criar o ponto? O Windows reserva uma parte do disco "
            "para os pontos e apaga os mais antigos sozinho. Dá para desligar depois em Propriedades do Sistema → "
            "Proteção do Sistema.",
            "Ligar e criar o ponto", "Agora não")

    def lote_executar(self, aba: str, mudancas: list, origem: str = "Ajustes", forcar: bool = False) -> dict:
        """Aplica/desfaz (já confirmado na tela). Eventos: 'lote_progresso' e 'lote_fim'."""
        from core.aplicador import APLICAR, DESFAZER, executar_lote
        if self.precisa_admin():
            return {"iniciado": False, "motivo": "admin"}
        acoes = [(self._tweak_por_id(aba, m["id"]), APLICAR if m["aplicar"] else DESFAZER) for m in mudancas]
        ev = self._ev

        def confirmar_sem_ponto(msg):
            return ev.perguntar("Ponto de restauração não foi criado",
                                msg + "\n\nDeseja continuar mesmo assim, SEM ponto de restauração? "
                                "(O backup individual de cada item continua sendo feito.)",
                                "Continuar sem ponto", "Cancelar tudo", perigo=True)

        def trabalho():
            try:
                res = executar_lote(acoes, progresso=lambda i, n, t: ev.emitir("lote_progresso", i=i, n=n, texto=t),
                                    confirmar_sem_ponto=confirmar_sem_ponto, origem=origem, ligar_protecao=self._perguntar_ligar_protecao,
                                    forcar=bool(forcar) and aba == "historico")
                erro = None
            except Exception as e:
                res, erro = None, e
            ev.emitir("lote_fim", **self._lote_json(res, erro))
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    def _lote_json(self, res, erro) -> dict:
        from core.aplicador import APLICAR
        simular = contexto.simular()
        if erro is not None:
            return {"erro": str(erro), "simular": simular}
        if res is None:
            return {"cancelado": True, "simular": simular}
        return {"simular": simular, "ok": sum(1 for r in res if r.resultado.ok), "total": len(res),
                "reiniciar": (not simular and any(r.resultado.ok and r.tweak.requer_reinicio for r in res)),
                "resultados": [{"id": r.tweak.id, "ok": r.resultado.ok, "nome": r.tweak.nome,
                                "verbo": "Aplicar" if r.acao == APLICAR else "Desfazer",
                                "mensagem": r.resultado.mensagem} for r in res]}

    # ------------------------------------------------------------------ Otimizar ao máximo (aba Otimizar)
    def otim_plano(self) -> dict:
        from core import otimizacao_maxima
        p = otimizacao_maxima.planejar(self._admin)
        self._plano = p
        return {"pendentes": [{"nome": t.nome, "requer_reinicio": t.requer_reinicio} for t in p.pendentes],
                "ja_aplicados": len(p.ja_aplicados), "avisos": list(p.avisos),
                "limpeza": [{"nome": a.nome, "txt": formatar_bytes(m.bytes_total), "n": m.n} for a, m in p.limpeza if m.n],
                "limpeza_txt": formatar_bytes(p.limpeza_bytes), "limpeza_arquivos": p.limpeza_arquivos,
                "vazio": p.vazio, "simular": contexto.simular(), "duracao_s": __import__(
                    "core.comparador", fromlist=["x"]).DURACAO_PADRAO_S}

    def otim_executar(self, medir_antes: bool) -> dict:
        """Mesmo fluxo da aba clássica. Eventos 'max_progresso' {etapa, pct, texto} e 'max_fim'."""
        from core import comparador, otimizacao_maxima
        if self.precisa_admin():
            return {"iniciado": False, "motivo": "admin"}
        plano = getattr(self, "_plano", None)
        if plano is None:
            return {"iniciado": False, "motivo": "plano"}
        ev = self._ev

        def confirmar_sem_ponto(msg):
            return ev.perguntar("Ponto de restauração não foi criado",
                                msg + "\n\nDeseja continuar mesmo assim, SEM ponto de restauração? "
                                "(O backup individual de cada item continua sendo feito.)",
                                "Continuar sem ponto", "Cancelar tudo", perigo=True)

        def prog(i, n, txt):
            if txt.startswith("Limpando"):
                etapa = "limpeza"
            elif "ponto de restaura" in txt.lower():
                etapa = "ponto"
            else:
                etapa = "ajustes"
            ev.emitir("max_progresso", etapa=etapa, pct=100 * i / n if n else 100, texto=txt)

        def trabalho():
            try:
                antes = None
                if medir_antes:
                    n = comparador.DURACAO_PADRAO_S
                    antes = comparador.medir(n, progresso=lambda i, tot: ev.emitir(
                        "max_progresso", etapa="antes", pct=100 * i / tot if tot else 100,
                        texto=f"Medindo o ANTES — deixe o PC parado ({i} de {tot} s)"))
                res = otimizacao_maxima.executar(plano, prog, confirmar_sem_ponto, self._perguntar_ligar_protecao)
                if res is not None:
                    comparador.registrar_aplicacao(antes, res["ajustes"], res["limpeza_bytes"], res["limpeza_arquivos"])
                erro = None
            except Exception as e:
                res, erro = None, e
            self._plano = None
            if erro is not None:
                ev.emitir("max_fim", erro=str(erro))
            elif res is None:
                ev.emitir("max_fim", cancelado=True)
            else:
                linhas = [[a["ok"], a["nome"], a["mensagem"]] for a in res["ajustes"]]
                linhas += [[True, r.alvo.nome, r.mensagem] for r in res["limpeza"]]
                ok = sum(1 for a in res["ajustes"] if a["ok"])
                ev.emitir("max_fim", simular=contexto.simular(), ok=ok, total=len(res["ajustes"]), linhas=linhas,
                          liberado_txt=formatar_bytes(res["limpeza_bytes"]),
                          requer_reinicio=bool(res["requer_reinicio"]) and not contexto.simular())
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    def otim_situacao(self) -> dict:
        """Estado da comparação antes × depois, já formatado para a tela."""
        from core import comparador
        s = comparador.situacao()
        out = {k: v for k, v in s.items() if k != "dados"}
        out["simular"] = contexto.simular()
        out["duracao_s"] = comparador.DURACAO_PADRAO_S
        if s["fase"] == comparador.FASE_CONCLUIDA:
            cmp = s["dados"]["comparacao"]
            out["tabela"] = self._tabela_cmp(cmp)
        return out

    @staticmethod
    def _tabela_cmp(cmp) -> dict:
        from core import comparador
        linhas = []
        for l in cmp["linhas"]:
            d, un = l.get("diferenca"), l["unidade"]
            if d is None or l["veredito"] == "indisponivel":
                dif = "—"
            elif l["id"] == "limpeza":
                dif = formatar_bytes(d)
            elif abs(d) < 0.05:
                dif = "0"
            else:
                sinal = "+" if d > 0 else "−"
                dif = sinal + comparador.formatar_valor(abs(d), un)
                if l.get("diferenca_pct") is not None and d:
                    dif += f"  ({sinal}{abs(l['diferenca_pct']):.0f}%)"
            linhas.append({"id": l["id"], "nome": l["nome"], "veredito": l["veredito"], "dif": dif,
                           "antes": comparador.formatar_valor(l.get("antes"), un) if l["id"] != "limpeza" else "—",
                           "depois": comparador.formatar_valor(l.get("depois"), un)})
        notas = [l["nota"] for l in cmp["linhas"] if l.get("nota") and l["veredito"] != "indisponivel"]
        return {"resumo": cmp["resumo"], "linhas": linhas, "notas": notas + list(cmp["avisos"])}

    def otim_medir_depois(self) -> dict:
        from core import comparador
        ev = self._ev

        def trabalho():
            try:
                depois = comparador.medir(comparador.DURACAO_PADRAO_S, progresso=lambda i, tot: ev.emitir(
                    "depois_progresso", pct=100 * i / tot if tot else 100,
                    texto=f"Medindo o DEPOIS — deixe o PC parado ({i} de {tot} s)"))
                d = comparador.registrar_depois(depois)
                ev.emitir("depois_fim", tabela=self._tabela_cmp(d["comparacao"]))
            except Exception as e:
                ev.emitir("depois_fim", erro=str(e))
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    def otim_descartar(self) -> None:
        from core import comparador
        comparador.descartar()

    # ------------------------------------------------------------------ limpeza
    _MARCADOS_LIMPEZA = ("temp_usuario", "temp_windows")

    def limpeza_info(self) -> dict:
        from core import limpeza
        from core.admin import eh_admin
        return {"alvos": [{"id": a.id, "nome": a.nome, "descricao": a.descricao, "aviso": a.aviso or "",
                           "requer_admin": a.requer_admin, "marcado": a.id in self._MARCADOS_LIMPEZA}
                          for a in limpeza.ALVOS],
                "admin": eh_admin(), "disco": self._disco()}

    @staticmethod
    def _disco() -> dict | None:
        try:
            u = shutil.disk_usage("C:\\")
            return {"livre": u.free, "total": u.total, "usado": u.total - u.free, "livre_txt": formatar_bytes(u.free),
                    "total_txt": formatar_bytes(u.total), "usado_txt": formatar_bytes(u.total - u.free)}
        except OSError:
            return None

    def limpeza_medir(self) -> dict:
        """Só mede (nada é apagado). Guarda as medições para a limpeza usar exatamente o que foi mostrado."""
        from core import limpeza
        from core.admin import eh_admin
        admin = eh_admin()
        self._medicoes = {}
        res = {}
        for a in limpeza.ALVOS:
            try:
                m = limpeza.medir(a)
            except Exception as e:
                res[a.id] = {"erro": str(e)}
                continue
            self._medicoes[a.id] = m
            if m.pastas_existentes == 0:
                res[a.id] = {"vazio": True, "msg": "Pasta não existe neste PC — nada a limpar.", "bytes": 0, "n": 0}
            elif a.requer_admin and not admin and m.n == 0:
                res[a.id] = {"precisa_admin": True, "msg": "Precisa do app aberto como administrador para ler esta pasta.",
                             "bytes": 0, "n": 0}
            else:
                res[a.id] = {"bytes": m.bytes_total, "txt": formatar_bytes(m.bytes_total), "n": m.n,
                             "recentes": m.ignorados_recentes, "recentes_txt": formatar_bytes(m.bytes_recentes)}
        return {"res": res, "disco": self._disco()}

    def limpeza_dism_analisar(self) -> dict:
        """Análise do DISM (só leitura, 1–3 min) numa thread. Evento 'dism_analise' no fim."""
        from core import limpeza
        from core.admin import eh_admin
        if not eh_admin():
            return {"iniciado": False, "motivo": "admin"}

        def trabalho():
            try:
                r = limpeza.analisar_dism()
            except Exception as e:
                r = limpeza.AnaliseDism(False, None, [], str(e))
            self._ev.emitir("dism_analise", ok=r.ok, recomendada=r.recomendada, linhas=r.linhas, erro=r.erro)
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    def limpeza_resumo(self, ids: list, dism: bool) -> dict:
        """Texto da confirmação (mesmo da clássica)."""
        from core import limpeza
        alvos = [a for a in limpeza.ALVOS if a.id in ids and a.id in getattr(self, "_medicoes", {})
                 and self._medicoes[a.id].n > 0]
        total = sum(self._medicoes[a.id].bytes_total for a in alvos)
        return {"linhas": [[a.nome, formatar_bytes(self._medicoes[a.id].bytes_total)] for a in alvos],
                "total_txt": formatar_bytes(total), "dism": bool(dism), "simular": contexto.simular()}

    def limpeza_executar(self, ids: list, dism: bool) -> dict:
        from core import limpeza
        simular = contexto.simular()
        if dism and not simular and not self._admin:
            return {"iniciado": False, "motivo": "admin"}
        alvos = [a for a in limpeza.ALVOS if a.id in ids and a.id in getattr(self, "_medicoes", {})
                 and self._medicoes[a.id].n > 0]
        medicoes = {a.id: self._medicoes[a.id] for a in alvos}
        ev = self._ev
        n = len(alvos) + (1 if dism else 0)
        livre_inicio = shutil.disk_usage("C:\\").free

        def trabalho():
            linhas, liberado = [], 0
            try:
                for i, a in enumerate(alvos):
                    ev.emitir("limpeza_progresso", pct=100 * i / n, texto=f"Limpando: {a.nome}", id=a.id)
                    r = limpeza.limpar(a, medicoes[a.id],
                                       lambda f, i=i, a=a: ev.emitir("limpeza_progresso", pct=100 * (i + f) / n,
                                                                     texto=f"Limpando: {a.nome}", id=a.id))
                    liberado += r.bytes_liberados
                    linhas.append([True, a.nome, r.mensagem])
                    ev.emitir("limpeza_item", id=a.id, mensagem=r.mensagem)
                if dism:
                    ev.emitir("limpeza_progresso", pct=100 * len(alvos) / n,
                              texto="DISM: limpando componentes… (pode levar vários minutos, não feche o app)", id="dism")
                    ok, msg = limpeza.limpar_dism()
                    linhas.append([ok, "DISM: limpeza de componentes", msg])
            except Exception as e:
                linhas.append([False, "Erro inesperado", str(e)])
            livre = shutil.disk_usage("C:\\").free
            linhas.append([True, "Espaço livre no C:", f"Antes: {formatar_bytes(livre_inicio)}  →  Agora: "
                                                      f"{formatar_bytes(livre)}."])
            ev.emitir("limpeza_fim", linhas=linhas, simular=simular, liberado=liberado,
                      liberado_txt=formatar_bytes(liberado), dism_rodou=bool(dism) and not simular,
                      livre_antes=livre_inicio)
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    # ------------------------------------------------------------------ hardware (somente leitura)
    @property
    def _hw(self):
        if getattr(self, "_hw_obj", None) is None:
            from webui.hardware import Hardware
            self._hw_obj = Hardware()
        return self._hw_obj

    # ------------------------------------------------------------------ aba Programas (desinstalar em lote)
    def programas_listar(self) -> dict:
        """Programas instalados + classificação para o perfil deste PC. Só leitura (~1–3 s)."""
        from core import desinstalar
        r = desinstalar.listar()
        p = r["perfil"]
        progs = []
        for x in r["programas"]:
            y = desinstalar.publico(x)
            y["tamanho_txt"] = formatar_bytes(x["tamanho"]) if x.get("tamanho") else None
            progs.append(y)
        return {"perfil": {"conhecido": p.conhecido, "caixa": p.caixa, "portatil": p.portatil, "fraco": p.fraco,
                           "rotulo": p.rotulo},
                "programas": progs, "simular": contexto.simular()}

    def programas_desinstalar(self, ids: list) -> dict:
        """Desinstala os escolhidos (já confirmados). Eventos 'prog_progresso' e 'prog_fim'."""
        from core import desinstalar
        if self.precisa_admin():
            return {"iniciado": False, "motivo": "admin"}
        if getattr(self, "_desinstalando", False):
            return {"iniciado": False, "motivo": "rodando"}
        self._desinstalando, self._cancelar_desinst = True, False
        ev = self._ev

        def trabalho():
            try:
                r = desinstalar.desinstalar([str(i) for i in ids],
                                            progresso=lambda i, n, t: ev.emitir("prog_progresso", i=i, n=n, texto=t),
                                            cancelado=lambda: self._cancelar_desinst)
                r["erro"] = None
            except Exception as e:
                r = {"erro": str(e), "linhas": [], "ok": 0, "total": len(ids), "reiniciar": False}
            self._desinstalando = False
            r["simular"] = contexto.simular()
            r["linhas"] = [list(l) for l in r["linhas"]]
            ev.emitir("prog_fim", **r)
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    def programas_cancelar(self) -> None:
        self._cancelar_desinst = True

    # ------------------------------------------------------------------ programas protegidos por você
    def protegidos_listar(self) -> list:
        from core import protegidos
        return protegidos.listar()

    def protegidos_abertos(self) -> list:
        """Programas abertos agora (para escolher o do caixa com ele aberto)."""
        from core import rotina
        try:
            return [{"nome": a["nome"], "rotulo": a["rotulo"], "janela": a["janela"]} for a in rotina.programas_abertos()]
        except Exception:
            return []

    def protegidos_adicionar(self, item: dict) -> list:
        from core import protegidos
        protegidos.adicionar(nome=item.get("nome"), rotulo=item.get("rotulo"), programa=item.get("programa"),
                             exes=item.get("exes") or [])
        return protegidos.listar()

    def protegidos_remover(self, chave: str) -> list:
        from core import protegidos
        protegidos.remover(chave)
        return protegidos.listar()

    def protegidos_escolher_exe(self) -> dict:
        import webview
        sel = self._ev.janela.create_file_dialog(webview.FileDialog.OPEN, file_types=("Programa (*.exe)",))
        if not sel:
            return {"ok": False}
        caminho = sel[0] if isinstance(sel, (list, tuple)) else sel
        return {"ok": True, "nome": os.path.basename(caminho).lower(),
                "rotulo": os.path.splitext(os.path.basename(caminho))[0]}

    # ------------------------------------------------------------------ Hardware Analyzer (análise do PC)
    def analise_estado(self) -> dict:
        """Rodando agora? Já conhece este PC? O que concluiu. A tela consulta a cada 1 s enquanto analisa."""
        from core import hardware_analyzer
        return hardware_analyzer.resumo()

    def analise_refazer(self) -> dict:
        """Botão "Analisar este PC de novo" (trocou uma peça). Só lê o Windows."""
        from core import hardware_analyzer
        r = hardware_analyzer.resumo()
        if r.get("desativado"):
            return {"iniciado": False, "motivo": "desativado"}
        if not r.get("encontrado"):
            return {"iniciado": False, "motivo": "sem_analisador"}
        if r.get("rodando"):
            return {"iniciado": True}
        hardware_analyzer.atualizar_em_segundo_plano(forcar=True)
        return {"iniciado": True}

    # ------------------------------------------------------------------ atualização (GitHub)
    def atualizacao_verificar(self) -> dict:
        """Botão "Procurar atualização": consulta a release mais nova no GitHub (só quando clicado)."""
        from core import atualizacao
        r = atualizacao.verificar()
        self._atualizacao = r
        return r

    def atualizacao_instalar(self) -> dict:
        """Baixa o instalador da release, confere e abre. O instalador fecha o app, atualiza e abre de novo."""
        from core import atualizacao
        r = getattr(self, "_atualizacao", None)
        if not r or not r.get("nova"):
            return {"iniciado": False, "motivo": "sem_novidade"}
        if not r.get("instalado"):
            return {"iniciado": False, "motivo": "portatil", "pagina": r.get("pagina")}
        if not r.get("arquivo"):
            return {"iniciado": False, "motivo": "sem_instalador", "pagina": r.get("pagina")}
        if contexto.simular():
            return {"iniciado": False, "motivo": "simulacao"}
        if self._rodando:
            return {"iniciado": False, "motivo": "ocupado"}
        ev = self._ev

        def trabalho():
            try:
                caminho = atualizacao.baixar(r["arquivo"],
                                             lambda f: ev.emitir("atualizacao_progresso", pct=round(100 * f, 1)))
                ev.emitir("atualizacao_progresso", pct=100, texto="Abrindo o instalador…")
                atualizacao.instalar(caminho)
            except Exception as e:
                ev.emitir("atualizacao_fim", ok=False, erro=str(e))
                return
            ev.emitir("atualizacao_fim", ok=True)
            time.sleep(1.5)                  # a tela mostra "fechando para atualizar" antes de sair
            try:
                if ev.janela is not None:
                    ev.janela.destroy()
            except Exception:
                pass
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    def atualizacao_pagina(self) -> None:
        """Abre a página da release no navegador (cópia portátil: baixar à mão)."""
        import webbrowser
        from core import atualizacao
        pagina = (getattr(self, "_atualizacao", None) or {}).get("pagina") or atualizacao.PAGINA_RELEASES
        if str(pagina).startswith("https://github.com/"):
            webbrowser.open(pagina)

    def analise_tipo_salvar(self, tipo: str | None, caixa) -> dict:
        """Tela "Tipo deste PC": o que a pessoa marcou vale mais que a detecção. Grava só o config do
        analisador e analisa de novo (somente leitura)."""
        from core import hardware_analyzer
        r = hardware_analyzer.resumo()
        if r.get("rodando"):
            return {"ok": False, "motivo": "rodando"}
        if not r.get("encontrado") and not r.get("desativado"):
            return {"ok": False, "motivo": "sem_analisador"}
        caixa = True if caixa in (True, "sim") else False if caixa in (False, "nao") else None
        return {"ok": hardware_analyzer.definir_manual(tipo or None, caixa)}

    def hw_vivo(self, aba: str) -> dict:
        return self._hw.vivo(aba)

    def hw_parar(self, aba: str) -> None:
        self._hw.parar(aba)

    def hw_info(self, aba: str) -> dict:
        return self._hw.info(aba)

    def hw_extras(self, aba: str, periodo: str = "1 h") -> dict:
        return self._hw.extras(aba, periodo)

    def hw_sistema(self) -> dict:
        try:
            return self._hw.sistema()
        except Exception as e:
            return {"erro": str(e)}

    def hw_uptime(self) -> str:
        return self._hw.uptime()

    def hw_testar_rede(self) -> None:
        self._hw.testar_rede(self._ev.emitir)

    def abrir_url(self, url: str) -> None:
        import webbrowser
        if isinstance(url, str) and url.startswith("https://"):
            webbrowser.open(url)

    # ------------------------------------------------------------------ jogos (FPS)
    @property
    def _jg(self):
        if getattr(self, "_jg_obj", None) is None:
            from webui.jogos import Jogos
            self._jg_obj = Jogos(self._ev.emitir, self._admin)
        return self._jg_obj

    def jogos_pm(self) -> dict:
        return self._jg.pm()

    def jogos_pm_info(self) -> dict:
        return self._jg.pm_info()

    def jogos_pm_operacao(self, op: str) -> dict:
        caminho = None
        if op == "selecionar":
            import webview
            sel = self._ev.janela.create_file_dialog(webview.FileDialog.OPEN, file_types=("Executável (*.exe)",))
            if not sel:
                return {"iniciado": False}
            caminho = sel[0] if isinstance(sel, (list, tuple)) else sel
        self._jg.pm_operacao(op, caminho)
        return {"iniciado": True}

    def jogos_processos(self, todos: bool = False) -> dict:
        return self._jg.processos(todos)

    def jogos_medir(self, pid, nome: str, dur, comparavel: bool) -> dict:
        return self._jg.medir(pid, nome, dur, comparavel)

    def jogos_cancelar(self) -> None:
        self._jg.cancelar()

    def jogos_capturas(self) -> dict:
        return self._jg.capturas()

    def jogos_captura(self, cid) -> dict | None:
        return self._jg.captura(cid)

    def jogos_preservar(self, cid, valor: bool) -> None:
        self._jg.preservar(cid, valor)

    def jogos_comparar(self, exe: str, corte_t) -> dict | None:
        return self._jg.comparar(exe, corte_t)

    # ------------------------------------------------------------------ recomendações
    def _rec_json(self, r, rel=None) -> dict:
        from core.inteligencia import modelo as M
        origem = {M.DOCUMENTADO: "documentado", M.HEURISTICA: "limite nosso (heurística)",
                  M.DISPOSITIVO: "informado pelo dispositivo/Windows", M.CONTADORES: "interpretação de contadores",
                  M.MEDIDO: "medido neste PC"}
        explica = {M.OBSERVACAO: "Observação: um fato medido, sem juízo de valor.",
                   M.HIPOTESE: "Hipótese: os dados são compatíveis com uma causa, mas há outra explicação possível "
                               "(escrita abaixo).",
                   M.CONFIRMADO: "Problema confirmado: o critério completo foi atendido e as explicações alternativas "
                                 "conhecidas foram descartadas."}
        if r.ajuste:
            desfazer = "Sim, pelo Histórico (com ponto de restauração e o valor original guardado)."
        elif r.regra == "R1":
            desfazer = "Não se aplica: o app não altera a BIOS."
        else:
            desfazer = "Não se aplica: o app não altera nada; a ação, se houver, é sua."
        nivel_cor = {M.CONFIRMADO: "perigo", M.HIPOTESE: "aviso", M.OBSERVACAO: "info"}.get(r.nivel, "neutro")
        tipo_cor = {M.PROBLEMA: "aviso", M.MANUTENCAO: "info"}.get(r.tipo, "neutro")
        return {"chave": r.chave, "titulo": r.titulo, "resumo": r.resumo, "tipo": M.ROTULO_TIPO.get(r.tipo, "?"),
                "tipo_cor": tipo_cor, "nivel": M.ROTULO_NIVEL.get(r.nivel, "?"), "nivel_cor": nivel_cor,
                "problema": r.tipo == M.PROBLEMA, "evidencias": [e.texto for e in r.evidencias],
                "evidencias_det": [f"{e.texto}  [{origem.get(e.origem, e.origem)}]" for e in r.evidencias],
                "acao": r.acao, "risco": r.risco, "desfazer": desfazer, "ajuste": r.ajuste,
                "pode_decidir": r.situacao == M.ACHADO and r.tipo != M.INFORMATIVO,
                "silenciar": r.regra == "R13" and r.situacao == M.ACHADO, "explica": explica.get(r.nivel, ""),
                "alternativa": r.alternativa, "nao_sabemos": r.nao_sabemos, "regra": r.regra, "objeto": r.objeto,
                "motivo": getattr(r, "motivo", "") or "",
                "voltou": (rel.voltaram.get(r.chave) if rel is not None else None)}

    def rec_ler(self) -> dict:
        from core.inteligencia import modelo as M
        from core.inteligencia import resultados as RS
        s = self._diag
        if s is None:
            return {"desligado": True}
        out = {"estado": s.estado, "erro": str(s.erro) if s.estado == "erro" else None}
        if s.estado == "pronto" and s.ultima:
            dur = s.custo["ultima_s"] or 0
            out["ultima"] = time.strftime("%d/%m %H:%M", time.localtime(s.ultima))
            out["duracao"] = "menos de 0,1 s" if dur < 0.1 else f"{dur:.1f} s".replace(".", ",")
        rel = s.relatorio
        if rel is None:
            return out
        avisos = list(rel.registro.get("avisos") or [])
        if rel.registro.get("modo") == "indisponivel":
            avisos.insert(0, "Registro de diagnósticos indisponível: as recomendações aparecem normalmente, mas suas "
                             "decisões (ignorar, adiar) não serão lembradas nesta sessão.")
        concluidas = {r.regra for r in rel.todos() if r.situacao in (M.NADA, M.ACHADO)}
        pendentes = rel.nao_avaliadas + rel.observando
        estados = {RS.CORRIGIDO: ("Corrigido: o diagnóstico não encontra mais o problema", "ok"),
                   RS.PERSISTE: ("O problema ainda aparece no diagnóstico", "aviso"),
                   RS.DESFEITO: ("Desfeito pelo Histórico", "neutro"),
                   RS.AGUARDANDO: ("Aguardando nova verificação", "neutro")}
        acoes = []
        for a in reversed(s.acompanhamento() or []):
            m = a.get("motivo_original") or {}
            est = a.get("estado") or {}
            rot, cor = estados.get(est.get("veredito"), ("Ainda não verificado depois da ação", "neutro"))
            des = a.get("desempenho") or {}
            acoes.append({"titulo": f"{time.strftime('%d/%m %H:%M', time.localtime(a['t']))} · {m.get('titulo', a['regra'])} · "
                                    f"sessão #{a.get('sessao') or '?'} no Histórico",
                          "motivo": "; ".join(e["texto"] for e in (m.get("evidencias") or [])[:2]),
                          "estado": rot, "estado_cor": cor,
                          "desempenho": (des.get("detalhe") or {}).get("texto", des.get("veredito")) if des else None})
        discos = []
        for a in rel.saude_armazenamento:
            estado = a["estado"]
            cor = ("aviso" if a.get("sinais") else "ok" if estado.startswith("Saudável") else
                   "neutro" if estado.startswith("Desconhecida") else "aviso")
            extra = []
            if a.get("sinais"):
                extra.append(f"{a.get('origem')}: " + "; ".join(a["sinais"]))
            if a.get("silenciado"):
                extra.append("avisos silenciados por você (continua aparecendo aqui)")
            if not str(a.get("contadores", "")).startswith("disponíveis"):
                extra.append("contadores detalhados: exigem administrador")
            discos.append({"nome": a["nome"], "estado": estado, "cor": cor, "extra": " · ".join(extra)})
        ocultas = []
        for r in rel.ignoradas + rel.adiadas + rel.silenciadas + rel.bloqueadas:
            tipo = ("ignorada" if r in rel.ignoradas else "adiada" if r in rel.adiadas else
                    "avisos silenciados" if r in rel.silenciadas else "não recomendada de novo")
            ocultas.append({"chave": r.chave, "titulo": r.titulo, "tipo": tipo, "motivo": getattr(r, "motivo", "") or "",
                            "reativar": r not in rel.bloqueadas})
        self._rel_mostrado = {r.chave: r for r in rel.recomendacoes + rel.preferencias + rel.informacoes}
        out.update({"avisos": avisos, "n_concluidas": len(concluidas),
                    "n_pendentes": len({r.regra for r in pendentes}),
                    "recomendacoes": [self._rec_json(r, rel) for r in rel.recomendacoes],
                    "preferencias": [self._rec_json(r, rel) for r in rel.preferencias],
                    "pendentes": [{"titulo": r.titulo, "tipo": "Em observação" if r.situacao == M.OBSERVANDO else "Não avaliado",
                                   "motivo": r.motivo} for r in pendentes],
                    "discos": discos, "acoes": acoes,
                    "informacoes": [self._rec_json(r, rel) for r in rel.informacoes],
                    "sem_achados": [r.titulo for r in rel.sem_achados], "ocultas": ocultas})
        return out

    def rec_verificar(self) -> None:
        if self._diag is not None:
            self._diag.verificar_agora()

    def rec_decidir(self, tipo: str, chave: str, motivo: str | None = None) -> str | None:
        if self._diag is None:
            return None
        try:
            if tipo == "ignorar":
                self._diag.decidir(tipo, chave, motivo or None)
            else:
                self._diag.decidir(tipo, chave)
            return None
        except Exception as e:
            return str(e)

    def rec_preparar(self, chave: str) -> dict:
        """Antes de aplicar o ajuste de uma recomendação (informação completa: só com o diagnóstico pronto)."""
        from core import catalogo
        if self._diag is None or self._diag.estado != "pronto":
            return {"ok": False, "motivo": "verificando"}
        r = getattr(self, "_rel_mostrado", {}).get(chave)
        if r is None or not r.ajuste:
            return {"ok": False, "motivo": "sumiu"}
        if catalogo.todos().get(r.ajuste) is None:
            return {"ok": False, "motivo": "indisponivel"}
        self._diag.preparar_acao(r)
        return {"ok": True, "ajuste": r.ajuste, "titulo": r.titulo}

    def rec_cancelar(self, ajuste: str) -> None:
        if self._diag is not None:
            self._diag.cancelar_acao(ajuste)

    # ------------------------------------------------------------------ histórico
    _NOMES_SESSAO = {"concluida": "concluída", "concluida_com_falhas": "concluída com falhas", "cancelada": "cancelada",
                     "interrompida": "interrompida", "em_andamento": "em andamento"}

    @staticmethod
    def _data(iso) -> str:
        try:
            return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
        except (TypeError, ValueError):
            return iso or "?"

    def hist_ler(self) -> dict:
        """Mesma leitura da aba clássica (só lê o sistema e classifica; nada é alterado)."""
        from core import apps, backup, catalogo, historico, inicializacao, restore_point
        out = {"erro": None, "itens": [], "sessoes": [], "avisos": []}
        try:
            st = historico.inicializar()
            mapa = dict(catalogo.todos())
            mapa.update({t.id: t for t in inicializacao.tweaks_inicializacao()})
            try:
                mapa.update({t.id: t for t in apps.tweaks_apps()})
            except Exception:
                pass
            self._mapa_hist = mapa
            sqlite = historico.usando_sqlite()
            if sqlite:
                itens = historico.verificar(mapa)
                sessoes = historico.listar_sessoes(15)
                conflitos = {c["chave"]: c for c in historico.conflitos_pendentes()}
                ativos = {s["id"]: historico.itens_ativos_da_sessao(s["id"]) for s in sessoes}
            else:
                itens = {i: dict(v, tweak_id=i, estado=historico.DESCONHECIDO,
                                 observacao="modo legado (sem verificação de estado)") for i, v in backup.listar().items()}
                sessoes, conflitos, ativos = [], {}, {}
            self._conflitos_hist = conflitos
            avisos = list(st.get("avisos", []))
            if st.get("recuperacao") and not conflitos:
                avisos = [a.replace("aguardando sua escolha", "— já resolvido(s) por você") for a in avisos]
            if st.get("migracao"):
                m = st["migracao"]
                avisos.append(f"Histórico migrado para a V2: {m['itens']} alterações e {m['eventos_log']} linhas do log "
                              f"preservadas. Cópia de segurança em data/{historico.PASTA_COPIAS}.")
            out["avisos"] = avisos
            out["exportar"] = sqlite
            out["sem_sessoes_txt"] = ("O histórico de sessões começa a partir da V2." if sqlite
                                      else "Sessões indisponíveis no modo legado.")
            for id_, it in itens.items():
                t = mapa.get(id_)
                estado = it.get("estado") or historico.DESCONHECIDO
                agora = None
                if t is not None and estado in (historico.APLICADA, historico.PENDENTE_REINICIO):
                    try:
                        agora = t.descrever(t.capturar())
                    except Exception:
                        pass
                quando = it.get("aplicado_em") or it.get("data")
                partes = [f"Aplicado em {self._data(quando)}"] if quando else []
                if agora:
                    partes.append("Agora: " + agora)
                if it.get("observacao"):
                    partes.append(it["observacao"])
                if isinstance(t, apps.AppTweak):
                    partes.append("Desfazer abre a Microsoft Store para reinstalar.")
                if estado == historico.PENDENTE_REINICIO:
                    partes.append("Reinicie o PC para esta alteração valer.")
                acao = ("conflito" if estado == historico.CONFLITO_RECUPERACAO else "esquecer" if t is None
                        else "externo" if estado == historico.EXTERNO else "desfazer")
                out["itens"].append({"id": id_, "nome": it.get("nome", id_), "estado": estado,
                                     "estado_nome": historico.NOMES_ESTADO.get(estado, estado), "detalhe": "  ·  ".join(partes),
                                     "risco": getattr(t, "risco", "baixo"), "acao": acao})
            for s in sessoes:
                ponto = {"criado": "ponto de restauração criado", "recente": "ponto de restauração reaproveitado",
                         "simulado": "simulação", "falhou": "SEM ponto de restauração"}.get(s["ponto_status"] or "", "")
                out["sessoes"].append({"id": s["id"], "quando": self._data(s["inicio"]), "origem": s["origem"] or "?",
                                       "simulacao": bool(s["simulacao"]), "descricao": s["descricao"] or "",
                                       "ok": s["ok"], "total": s["total"], "status": s["status"],
                                       "status_nome": self._NOMES_SESSAO.get(s["status"], s["status"]), "ponto": ponto,
                                       "ativos": [i for i in ativos.get(s["id"], [])]})
        except Exception as e:
            out["erro"] = str(e)
        try:
            p = restore_point.ultimo_ponto()
            out["ponto"] = {"descricao": p.descricao, "data": f"{p.data:%d/%m/%Y %H:%M}"} if p else None
        except Exception:
            out["ponto"] = None
        return out

    def hist_log(self, so_erros: bool = False) -> list:
        from core import logger
        linhas = list(reversed(logger.ler_linhas(400)))
        if so_erros:
            linhas = [l for l in linhas if "| ERRO" in l or "FALHOU" in l]
        return linhas

    def hist_aceitar(self, tid: str) -> None:
        from core import historico, logger
        nome = getattr(self._mapa_hist.get(tid), "nome", tid)
        historico.aceitar_externo(tid)
        logger.info(nome, "Mudança feita fora do app aceita pelo usuário; item deixa de ser controlado")

    def hist_esquecer(self, tid: str, nome: str) -> None:
        from core import backup, logger
        backup.remover(tid, "esquecido pelo usuário (função não encontrada no PC)")
        logger.info(nome, "Removido do histórico ativo pelo usuário (item não encontrado no PC)")

    def hist_conflito(self, tid: str) -> dict | None:
        import json as _json
        c = getattr(self, "_conflitos_hist", {}).get(tid)
        if c is None:
            return None
        versoes = []
        for v in c["versoes"]:
            situacao = (f"ATIVO — aplicado em {self._data(v.get('aplicado_em'))}" if v["ativo"]
                        else f"NÃO ativo — {v.get('estado') or 'revertido'}")
            if v.get("original") is None:
                orig = "nenhum (esta fonte não guarda valor original para o item)"
            else:
                orig = _json.dumps(v["original"], ensure_ascii=False)
                orig = orig[:240] + ("…" if len(orig) > 240 else "")
            versoes.append({"fonte": v["fonte"], "situacao": situacao, "original": orig})
        return {"id": c["id"], "versoes": versoes}

    def hist_resolver(self, conflito_id: int, indice: int, tid: str) -> None:
        from core import historico, logger
        v = historico.resolver_conflito(int(conflito_id), int(indice))
        logger.info(getattr(self._mapa_hist.get(tid), "nome", tid), f"Conflito de recuperação resolvido: {v['fonte']}")

    def hist_exportar(self) -> dict:
        from core import historico, logger
        try:
            caminho = historico.exportar_json()
        except Exception as e:
            return {"ok": False, "erro": str(e)}
        logger.info("Histórico", f"Exportado para {caminho}")
        return {"ok": True, "caminho": caminho}

    def abrir_pasta(self, caminho: str) -> None:
        try:
            os.startfile(os.path.dirname(caminho))
        except OSError:
            pass

    def abrir_restauracao(self) -> str | None:
        from core import restore_point
        try:
            restore_point.abrir_restauracao_sistema()
            return None
        except OSError as e:
            return str(e)

    def abrir_log(self) -> str | None:
        from core import logger
        try:
            os.startfile(logger.caminho_log())
            return None
        except OSError as e:
            return str(e)

    # ------------------------------------------------------------------ reparos
    def reparos_listar(self) -> list:
        from core import reparos
        return [{"id": r.id, "nome": r.nome, "quando": r.quando, "o_que_faz": r.o_que_faz, "tempo": r.tempo,
                 "passos": [p.descricao for p in r.passos], "requer_admin": r.requer_admin,
                 "requer_reinicio": r.requer_reinicio, "aviso": r.aviso} for r in reparos.REPAROS]

    def reparo_executar(self, rid: str) -> dict:
        from core import reparos
        r = reparos.por_id(rid)
        if r.requer_admin and not contexto.simular() and not self._admin:
            return {"iniciado": False, "motivo": "admin"}
        ev = self._ev

        def trabalho():
            try:
                res = reparos.executar(r, lambda i, n, t: ev.emitir("reparo_progresso", id=rid, pct=100 * i / n if n else 100,
                                                                     texto=t), admin=self._admin)
                ev.emitir("reparo_fim", id=rid, simular=contexto.simular(), ok=res.ok,
                          linhas=[list(x) for x in res.linhas],
                          reiniciar=r.requer_reinicio and not contexto.simular() and res.ok)
            except Exception as e:
                ev.emitir("reparo_fim", id=rid, erro=str(e))
        rodar_em_thread(trabalho)
        return {"iniciado": True}

    def reiniciar_pc(self, motivo: str = "concluir as alterações") -> bool:
        if contexto.simular():
            return False
        from core.sistema import executar
        executar(["shutdown", "/r", "/t", "10", "/c", f"Otimizador Windows 11: reinício para {motivo}"])
        return True

    def otimizar_detalhes(self) -> dict:
        """'Ver o que foi feito': as linhas do último resultado (ok, nome, detalhe)."""
        if self._ultimo is None:
            return {"linhas": []}
        r, erro = self._ultimo
        if erro is not None:
            return {"linhas": [[False, "Otimizar agora", str(erro)]]}
        linhas = [list(x[:3]) for x in r["linhas"]] or [[True, "Nada a fazer", "tudo já estava como configurado"]]
        if r.get("ram"):
            linhas.append([True, "Memória", f"os programas fechados usavam {formatar_bytes(r['ram'])} de RAM"])
        if r.get("requer_reinicio"):
            linhas.append([True, "Reinício", "alguns ajustes só valem depois de reiniciar o PC"])
        return {"linhas": linhas}
