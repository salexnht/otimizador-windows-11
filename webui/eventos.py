"""Canal Python → tela: eventos (progresso, fim de tarefa) e perguntas que esperam resposta.

As tarefas longas rodam numa thread do Python. Elas avisam a tela com emitir() e, quando precisam de uma
decisão no meio do caminho (ex.: "continuar sem ponto de restauração?"), chamam perguntar(), que mostra a
pergunta na tela e espera o clique (a thread fica parada; a tela continua respondendo).
"""

import itertools
import json
import threading
import traceback


class Eventos:
    def __init__(self):
        self.janela = None                 # webview.Window (definida ao abrir)
        self._perguntas: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def emitir(self, tipo: str, **dados) -> None:
        if self.janela is None:
            return
        carga = json.dumps({"tipo": tipo, **dados}, ensure_ascii=False, default=str)
        try:
            self.janela.evaluate_js(f"window.App && App.evento({carga})")
        except Exception:
            traceback.print_exc()

    def perguntar(self, titulo: str, texto: str, sim: str, nao: str, perigo: bool = False) -> bool:
        """Bloqueia a thread que chamou até a resposta (nunca chame da thread da janela)."""
        with self._lock:
            pid = next(self._ids)
            espera = {"evento": threading.Event(), "valor": False}
            self._perguntas[pid] = espera
        self.emitir("pergunta", id=pid, titulo=titulo, texto=texto, sim=sim, nao=nao, perigo=perigo)
        espera["evento"].wait()
        with self._lock:
            self._perguntas.pop(pid, None)
        return bool(espera["valor"])

    def responder(self, pid: int, valor: bool) -> None:
        with self._lock:
            espera = self._perguntas.get(int(pid))
        if espera is not None:
            espera["valor"] = bool(valor)
            espera["evento"].set()

    def cancelar_todas(self) -> None:
        """Ao fechar a janela: libera qualquer thread que esteja esperando resposta (resposta = não)."""
        with self._lock:
            esperas = list(self._perguntas.values())
        for e in esperas:
            e["valor"] = False
            e["evento"].set()


def rodar_em_thread(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True).start()
