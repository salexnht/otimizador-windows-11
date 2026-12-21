"""Aba Jogos da interface nova: PresentMon, medir FPS, histórico e comparação (mesmas funções da clássica).
Nada roda com a aba fechada; a captura só começa no "Medir"."""

import threading
from datetime import datetime

from core import contexto
from core.formato import formatar_bytes
from core.jogos import captura, comparacao, presentmon
from core.jogos import registro as reg_jogos

ATRASO_S = 10


class Jogos:
    def __init__(self, emitir, admin: bool):
        self._emitir = emitir
        self._admin = admin
        self._caps = []
        self._sessoes = []
        self._cancelar = None
        self._medindo = False

    # ------------------------------------------------------------------ PresentMon
    def pm(self) -> dict:
        try:
            e = presentmon.localizar()
        except Exception as ex:
            e = presentmon.Estado(motivo=f"não foi possível verificar ({ex})")
        if e.disponivel:
            v = f"versão {e.versao}" if e.versao else "versão não identificada"
            txt = (f"Pronto: {v} ({'validada' if e.validado else 'NÃO validada por nós'}), "
                   f"{'instalado pelo app' if e.origem == 'download' else 'arquivo escolhido por você'}.")
            cor = "ok" if e.validado else "aviso"
        else:
            txt = (f"{e.motivo}. Sem ele não há captura de FPS, tempo de quadro nem travadas (o resto do app funciona "
                   "normalmente).")
            cor = "aviso"
        return {"disponivel": bool(e.disponivel), "texto": txt, "cor": cor, "avisos": list(e.avisos or []),
                "pode_instalar": not (e.disponivel and e.origem == "download"), "pode_remover": bool(e.origem),
                "origem": e.origem or "", "duracoes": list(captura.DURACOES), "duracao_padrao": captura.DURACAO_PADRAO,
                "min_por_lado": comparacao.MIN_POR_LADO, "atraso_s": ATRASO_S}

    @staticmethod
    def pm_info() -> dict:
        return presentmon.info_instalacao()

    def pm_operacao(self, op: str, caminho: str | None = None) -> None:
        fn = {"instalar": lambda: presentmon.instalar(True), "remover": presentmon.remover,
              "selecionar": lambda: presentmon.selecionar_manual(caminho)}[op]

        def trabalho():
            try:
                r = fn()
                linhas = [[r.ok, r.motivo or "ok", ""]] + [[True, "Aviso", a] for a in r.detalhes.get("avisos", [])]
                self._emitir("pm_fim", ok=r.ok, linhas=linhas)
            except Exception as e:
                self._emitir("pm_fim", ok=False, linhas=[[False, "Erro", str(e)]], erro=True)
        threading.Thread(target=trabalho, daemon=True).start()

    # ------------------------------------------------------------------ medir
    @staticmethod
    def processos(todos: bool) -> dict:
        try:
            return captura.listar_processos(mostrar_todos=bool(todos))
        except Exception as e:
            return {"processos": [], "aviso": str(e)}

    def medir(self, pid: int, nome: str, dur: int, comparavel: bool) -> dict:
        if self._medindo:
            return {"iniciado": False, "motivo": "rodando"}
        if not contexto.simular() and not self._admin:
            return {"iniciado": False, "motivo": "admin"}
        self._medindo = True
        ev = self._cancelar = threading.Event()

        def trabalho():
            r = None
            try:
                for i in range(ATRASO_S, 0, -1):
                    self._emitir("jogo_prog", fase="espera", s=i, texto=f"Começa em {i} s — volte para o jogo…")
                    if ev.wait(1):
                        break
                if not ev.is_set():
                    self._emitir("jogo_prog", fase="medindo", pct=0, texto=f"Medindo {nome}…")
                    from core.monitor import monitor_padrao
                    try:
                        r = captura.capturar(int(pid), int(dur), monitor=monitor_padrao(), cancelar=ev,
                                             comparavel=bool(comparavel), admin=self._admin,
                                             progresso=lambda t, d: self._emitir("jogo_prog", fase="medindo",
                                                                                 pct=min(100.0, 100 * t / d),
                                                                                 texto=f"Medindo {nome}…"))
                    except captura.CapturaEmAndamento as e:
                        r = {"situacao": "falhou", "motivo": str(e), "resultado": None, "avisos": []}
            finally:
                self._medindo = False
            if r is not None:
                try:
                    import winsound
                    winsound.MessageBeep(winsound.MB_OK)
                except Exception:
                    pass
            self._emitir("jogo_fim", r=r)
        threading.Thread(target=trabalho, daemon=True).start()
        return {"iniciado": True}

    def cancelar(self) -> None:
        if self._cancelar is not None:
            self._cancelar.set()

    # ------------------------------------------------------------------ histórico e comparação
    def capturas(self) -> dict:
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
        self._caps = caps
        self._sessoes = comparacao.sessoes_de_corte()
        jogos = {}
        for c in caps:
            chave = c.get("executavel") or c.get("jogo") or "?"
            jogos.setdefault(chave.lower(), {"exe": chave, "nome": c.get("jogo") or chave})
        lista = []
        for c in caps:
            num = c.get("resultado") or {}
            lista.append({"id": c["id"], "exe": (c.get("executavel") or c.get("jogo") or "?").lower(),
                          "quando": datetime.fromtimestamp(c["t"]).strftime("%d/%m %H:%M"), "situacao": c["situacao"],
                          "fps": num.get("fps_medio"), "low1": num.get("low_1"), "dur": int(c.get("duracao_pedida") or 0),
                          "cena": bool(num.get("comparavel")), "preservada": bool(c.get("preservada"))})
        espaco_txt = None
        if espaco is not None:
            espaco_txt = (f"Arquivos brutos (CSV): {formatar_bytes(espaco['bytes'])} em {espaco['arquivos']} arquivo(s), "
                          f"{formatar_bytes(espaco['bytes_preservados'])} preservados · ficam os {reg_jogos.MAX_BRUTOS} "
                          f"mais recentes, até {limite:.0f} MB (preservados nunca são apagados).")
        return {"jogos": list(jogos.values()), "capturas": lista, "erro": erro, "espaco": espaco_txt,
                "sessoes": [{"texto": s["texto"], "t": s["t"]} for s in self._sessoes]}

    def captura(self, cid) -> dict | None:
        return next((c for c in self._caps if c["id"] == cid), None)

    @staticmethod
    def preservar(cid, valor: bool) -> None:
        db = reg_jogos.JogosDB()
        try:
            db.abrir()
            db.marcar_preservada(cid, bool(valor))
        finally:
            db.fechar()
        return None

    def comparar(self, exe: str, corte_t) -> dict | None:
        caps = [c for c in self._caps if (c.get("executavel") or c.get("jogo") or "?").lower() == (exe or "").lower()]
        if not caps or corte_t is None:
            return None
        return comparacao.comparar(caps, corte_t)
