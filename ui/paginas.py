"""Registro das páginas da barra lateral."""

from core import apps, catalogo, catalogo_agressivo, inicializacao
from ui.card_tweak import LinhaInicializacao
from ui.pagina_dashboard import PaginaDashboard, PaginaVisaoGeral
from ui.pagina_recomendacoes import PaginaRecomendacoes
from ui.paginas_hardware import PaginaArmazenamento, PaginaCPU, PaginaGPU, PaginaRAM, PaginaRede
from ui.pagina_historico import PaginaHistorico
from ui.pagina_limpeza import PaginaLimpeza
from ui.pagina_jogos import PaginaJogos
from ui.pagina_otimizar import PaginaOtimizar
from ui.pagina_reparos import PaginaReparos
from ui.pagina_tweaks import PaginaTweaks


class PaginaSegura(PaginaTweaks):
    titulo = "Ajustes"
    subtitulo = "Baixo risco e ganho comprovado. Tudo pode ser desfeito."
    titulo_dinamico = "Programas da inicialização"
    texto_dinamico = ("Mesmo mecanismo do Gerenciador de Tarefas: o programa não é apagado, só deixa "
                      "de abrir sozinho. Interruptor ligado = inicia com o Windows.")
    vazio_dinamico = "Nenhum programa na inicialização."

    def obter_tweaks(self):
        return catalogo.tweaks_seguros()

    def listar_dinamicos(self):
        return inicializacao.tweaks_inicializacao()

    def criar_linha(self, master, tweak):
        return LinhaInicializacao(master, tweak, inicializacao.nota(tweak.item), self._ao_mudar,
                                  self.largura_card())


class PaginaAgressiva(PaginaTweaks):
    titulo = "Ajustes"
    subtitulo = "Mais leveza, mais risco. Leia os avisos de cada item antes de aplicar."
    titulo_dinamico = "Remover apps pré-instalados"
    texto_dinamico = ("Só aparecem os apps desta lista que estão instalados. Xbox, Game Bar, Gaming "
                      "Services, Microsoft Store, Instalador de Aplicativos (winget) e Hub de "
                      "Comentários são protegidos e nunca são removidos. Remoção só para o seu "
                      "usuário. Desfazer = reinstalar pela Microsoft Store (o app abre a página).")
    vazio_dinamico = ("Nenhum dos apps pré-instalados da lista está instalado: nada para remover. "
                      "(Notícias, Clima, Clipchamp, Paciência, Dicas, To Do, Power Automate, Copilot, "
                      "Mapas, Office Hub, Obter Ajuda, Cortana, Pessoas, Relógio, Dev Home.)")

    def obter_tweaks(self):
        return catalogo_agressivo.tweaks_agressivos()

    def listar_dinamicos(self):
        return apps.tweaks_apps()

    def aviso_topo(self):
        return ("⚠  ATENÇÃO: estas otimizações têm efeitos colaterais reais. Leia o "
                "\"O que acontece se eu mexer nisso\" de cada item. Itens de RISCO ALTO (borda "
                "vermelha) reduzem segurança ou podem interferir no Windows Insider (para quem participa). "
                "Tudo é desfazível, mas a remoção de apps exige reinstalar pela Store.")


# Ordem das abas: (chave, rótulo, ícone, classe). As de um GRUPO aparecem como UM item na barra lateral
# e, dentro da aba, como botões para trocar entre elas.
PAGINAS = [
    ("dashboard", "Painel", "⌂", PaginaDashboard),
    ("otimizar", "Otimizar", "⚡", PaginaOtimizar),
    ("jogos", "Jogos", "◈", PaginaJogos),
    ("recomendacoes", "Recomendações", "★", PaginaRecomendacoes),
    ("visao", "Visão geral", "◉", PaginaVisaoGeral),
    ("cpu", "Processador", "▣", PaginaCPU),
    ("gpu", "Placa de vídeo", "▤", PaginaGPU),
    ("ram", "Memória", "▥", PaginaRAM),
    ("armazenamento", "Armazenamento", "▦", PaginaArmazenamento),
    ("rede", "Rede", "⇅", PaginaRede),
    ("segura", "Segura", "✓", PaginaSegura),
    ("agressiva", "Agressiva", "⚠", PaginaAgressiva),
    ("limpeza", "Limpeza", "♻", PaginaLimpeza),
    ("reparos", "Reparos", "✚", PaginaReparos),
    ("historico", "Histórico", "↺", PaginaHistorico),
]

# grupo -> (rótulo na barra lateral, ícone, chaves das abas)
GRUPOS = {
    "hardware": ("Hardware", "▣", ["visao", "cpu", "gpu", "ram", "armazenamento", "rede"]),
    "ajustes": ("Ajustes", "✓", ["segura", "agressiva"]),
}
GRUPO_DE = {chave: g for g, (_r, _i, chaves) in GRUPOS.items() for chave in chaves}
