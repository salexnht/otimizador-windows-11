"""Comportamento comum das páginas que usam o monitor (Dashboard e abas de hardware):

- assina o monitor só enquanto a página está VISÍVEL e a janela não está minimizada;
- atualiza a tela 1x por segundo (só o que mudou);
- roda coletas sob demanda (custosas) numa thread, no máximo a cada `intervalo_extras` s,
  e só enquanto a página está visível.
"""

import threading
import time

from core.monitor import monitor_padrao


class MonitorVisivel:
    chave_pagina = ""
    intervalo_extras = 0          # 0 = sem coletas sob demanda

    def iniciar_monitor(self):
        self.monitor = monitor_padrao()
        self._tick_ativo = False
        self._extras_rodando = False
        self._ultimo_extras = -1e9

    # ------------------------------------------------------------ visibilidade
    def ao_mostrar(self):
        self.monitor.assinar(self.chave_pagina)
        if not self._tick_ativo:
            self._tick_ativo = True
            self.after(300, self._tick)

    def ao_ocultar(self):
        self.monitor.cancelar(self.chave_pagina)
        self._tick_ativo = False

    def _tick(self):
        if not self._tick_ativo:
            return
        self.after(1000, self._tick)
        if self.app.state() == "iconic":
            self.monitor.cancelar(self.chave_pagina)
            return
        self.monitor.assinar(self.chave_pagina)
        self.atualizar_vivo(self.monitor.valores())
        if (self.intervalo_extras and not self._extras_rodando
                and time.monotonic() - self._ultimo_extras >= self.intervalo_extras):
            self._extras_rodando = True
            threading.Thread(target=self._rodar_extras, daemon=True).start()

    def _rodar_extras(self):
        try:
            dados, erro = self.coletar_extras(), None
        except Exception as e:
            dados, erro = None, e
        self._ultimo_extras = time.monotonic()
        self.app.na_ui(self._fim_extras, dados, erro)

    def _fim_extras(self, dados, erro):
        self._extras_rodando = False
        self.mostrar_extras(dados, erro)

    # ------------------------------------------------------------ ganchos
    def atualizar_vivo(self, valores):
        """Chamado 1x/s com os valores atuais do monitor (thread da tela)."""

    def coletar_extras(self):
        """Chamado numa thread (pode demorar). Retorna dados para mostrar_extras."""

    def mostrar_extras(self, dados, erro):
        """Chamado na thread da tela com o resultado de coletar_extras."""
