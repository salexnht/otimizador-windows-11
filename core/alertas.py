"""Avisos INFORMATIVOS do Dashboard — destacam situações fora do comum, sem concluir causas.

Princípios (para não gerar alarme falso):
- Só avaliamos com o período de observação completo (ex.: 60 s de dados).
- "Repouso" = ninguém usa teclado/mouse há 2 min. CPU/GPU altas durante uso NÃO são problema.
- RAM em cache não conta como uso; pressão de memória = pouca RAM disponível ou
  memória comprometida perto do limite, por um tempo.
- Temperatura só gera aviso quando o limite térmico do modelo é conhecido.
- Um aviso só some depois de a condição ficar normal por 30 s (evita piscar).
- Os textos apresentam EVIDÊNCIAS e possibilidades; o diagnóstico completo é da Etapa 4.
"""

import threading
import time
from dataclasses import dataclass, field

from core.detalhes import CONHECIDOS, processos

REPOUSO_S = 120
JANELA_CPU_S = 60
LIMITE_CPU_REPOUSO = 25.0
LIMITE_GPU_REPOUSO = 30.0
JANELA_RAM_S = 30
LIMITE_RAM_DISPONIVEL = 10.0      # % do total
LIMITE_COMMIT = 90.0
JANELA_DISCO_S = 60
LIMITE_DISCO = 90.0
MARGEM_TEMP = 3.0
ESPERA_PARA_SUMIR_S = 30
INTERVALO_TOP_PROCESSOS_S = 60

@dataclass
class Alerta:
    id: str
    nivel: str            # "info" | "aviso"
    titulo: str
    detalhe: str
    desde: float
    evidencias: dict = field(default_factory=dict)


def top_processos(n: int = 3, amostra_s: float = 0.5) -> list[tuple[str, float]]:
    """Maiores consumidores de CPU (custa ~0,5 s: chamado só quando um aviso aparece)."""
    return [(p.nome, p.cpu_pct_total) for p in processos(n, "cpu", amostra_s) if p.cpu_pct_total > 0.5]


def _descrever_processos(top: list[tuple[str, float]]) -> str:
    if not top:
        return "Nenhum processo isolado se destacou na amostra."
    partes = []
    for nome, c in top:
        ctx = CONHECIDOS.get((nome or "").lower())
        partes.append(f"{nome} ({c:.0f}%)" + (f" — {ctx}" if ctx else ""))
    return "Maiores consumidores agora: " + "; ".join(partes) + "."

class Avaliador:
    def __init__(self, monitor, relogio=time.monotonic, top=top_processos):
        self.m = monitor
        self._relogio = relogio
        self._top = top
        self._ativos: dict[str, Alerta] = {}
        self._normal_desde: dict[str, float] = {}
        self._top_cache: tuple[float, list] = (-1e9, [])
        self._lock = threading.Lock()

    # ------------------------------------------------------------ util
    def _valor(self, id_):
        v = self.m.valores().get(id_)
        return v.valor if v and v.disponivel else None

    def _media(self, id_, janela):
        """Média só se houver dados cobrindo quase toda a janela (senão: None, sem concluir)."""
        if self.m.cobertura_recente(id_, janela) < janela * 0.9:
            return None
        return self.m.media_recente(id_, janela)

    def _processos(self):
        agora = self._relogio()
        t, lst = self._top_cache
        if agora - t > INTERVALO_TOP_PROCESSOS_S:
            try:
                lst = self._top()
            except Exception:
                lst = []
            self._top_cache = (agora, lst)
        return lst

    # --------------------------------------------------------- regras
    def _regras(self) -> dict[str, tuple[str, str, str, dict] | None]:
        ocioso = self._valor("sistema.ocioso")
        repouso = ocioso is not None and ocioso >= REPOUSO_S
        saida = {}

        cpu = self._media("cpu.uso", JANELA_CPU_S)
        if repouso and cpu is not None and cpu >= LIMITE_CPU_REPOUSO:
            saida["cpu_repouso"] = (
                "aviso", "CPU ocupada com o PC em repouso",
                f"Média de {cpu:.0f}% no último minuto, sem uso de teclado/mouse há {ocioso / 60:.0f} min. "
                + _descrever_processos(self._processos())
                + " Pode ser uma tarefa legítima (atualização, antivírus, indexação); vale observar se persiste.",
                {"cpu_media_60s": round(cpu, 1), "ocioso_s": round(ocioso)})

        for d in self.m.definicoes():
            if d.grupo.startswith("gpu.") and d.id.endswith(".uso"):
                g = self._media(d.id, JANELA_CPU_S)
                if repouso and g is not None and g >= LIMITE_GPU_REPOUSO:
                    saida[f"gpu_repouso:{d.grupo}"] = (
                        "aviso", f"GPU ocupada com o PC em repouso ({self.m.titulo_grupo(d.grupo)})",
                        f"Média de {g:.0f}% no último minuto sem uso do PC. Algum programa pode estar usando "
                        "a placa em segundo plano (ex.: navegador com vídeo, mineração, renderização).",
                        {"gpu_media_60s": round(g, 1)})

        disp, total = self._media("ram.disponivel", JANELA_RAM_S), self._valor("ram.total")
        commit = self._media("ram.commit", JANELA_RAM_S)
        if disp is not None and total:
            pct = disp / total * 100
            if pct < LIMITE_RAM_DISPONIVEL:
                saida["ram_pressao"] = (
                    "aviso", "Pouca memória disponível",
                    f"Só {pct:.0f}% da RAM ({disp:.1f} GB) está disponível há {JANELA_RAM_S} s — já descontando "
                    "o cache, que o Windows libera sozinho. Programas podem ficar lentos ou usar o arquivo de "
                    "paginação.", {"ram_disponivel_pct": round(pct, 1)})
        if commit is not None and commit >= LIMITE_COMMIT:
            saida["commit_alto"] = (
                "aviso", "Memória comprometida perto do limite",
                f"{commit:.0f}% do limite (RAM + arquivo de paginação) está reservado há {JANELA_RAM_S} s. "
                "Se chegar a 100%, programas podem fechar por falta de memória.", {"commit_pct": round(commit, 1)})

        for d in self.m.definicoes():
            if d.grupo.startswith("disco.") and d.id.endswith(".ativo"):
                a = self._media(d.id, JANELA_DISCO_S)
                if a is not None and a >= LIMITE_DISCO:
                    saida[f"disco:{d.grupo}"] = (
                        "aviso" if repouso else "info", f"Disco muito ocupado ({self.m.titulo_grupo(d.grupo)})",
                        f"Atividade média de {a:.0f}% no último minuto"
                        + (" com o PC em repouso" if repouso else "")
                        + ". Normal durante cópias, instalações ou carregamento de jogos; contínuo em repouso "
                          "pode indicar indexação, antivírus ou atualização.", {"atividade_60s": round(a, 1)})

        temp, tjmax = self._valor("cpu.temp"), self._valor("cpu.tjmax")
        if temp is not None and tjmax:
            t10 = self._media("cpu.temp", 10)
            if t10 is not None and tjmax - t10 < MARGEM_TEMP:
                saida["cpu_temp"] = (
                    "aviso", "Processador no limite térmico",
                    f"Média de {t10:.0f} °C nos últimos 10 s, a menos de {MARGEM_TEMP:.0f} °C do limite de "
                    f"{tjmax:.0f} °C. O processador reduz o clock para se proteger; confira a ventilação.",
                    {"temp_10s": round(t10, 1), "tjmax": tjmax})
        return saida

    def avaliar(self) -> list[Alerta]:
        with self._lock:
            agora = self._relogio()
            atuais = self._regras()
            for id_, (nivel, titulo, detalhe, ev) in atuais.items():
                if id_ in self._ativos:
                    a = self._ativos[id_]
                    a.nivel, a.titulo, a.detalhe, a.evidencias = nivel, titulo, detalhe, ev
                else:
                    self._ativos[id_] = Alerta(id_, nivel, titulo, detalhe, agora, ev)
                self._normal_desde.pop(id_, None)
            for id_ in list(self._ativos):
                if id_ not in atuais:
                    inicio = self._normal_desde.setdefault(id_, agora)
                    if agora - inicio >= ESPERA_PARA_SUMIR_S:
                        del self._ativos[id_]
                        del self._normal_desde[id_]
            return sorted(self._ativos.values(), key=lambda a: (a.nivel != "aviso", a.desde))
