"""Vocabulário comum do motor: situação, nível de evidência, tipo e origem de cada evidência."""

from dataclasses import dataclass, field

# --- situação do resultado de uma regra para um objeto
ACHADO = "achado"                 # a regra concluiu algo (no nível indicado)
NADA = "nada"                     # verificado e nada encontrado (resultado válido)
OBSERVANDO = "observando"         # viu algo, mas ainda faltam dados/confirmação
NAO_AVALIADO = "nao_avaliado"     # falta sensor, permissão ou dado — diz o motivo, nunca supõe

# --- nível de evidência (Parte A2): nunca misturados
OBSERVACAO = "observacao"         # fato medido, sem juízo
HIPOTESE = "hipotese"             # compatível com uma causa; há alternativa plausível (sempre escrita)
CONFIRMADO = "confirmado"         # critério completo + evidência que descarta as alternativas conhecidas

# --- tipo (Parte A4)
PROBLEMA = "problema"
MANUTENCAO = "manutencao"
PREFERENCIA = "preferencia"
INFORMATIVO = "informativo"

# --- origem de cada evidência (para não apresentar suposição como fato)
DOCUMENTADO = "documentado"       # limite/fato de fonte oficial (Microsoft, fabricante, especificação)
HEURISTICA = "heuristica"         # limite escolhido por nós (ajustável)
DISPOSITIVO = "dispositivo"       # alerta informado pelo próprio dispositivo/Windows
CONTADORES = "contadores"         # nossa interpretação de contadores (desgaste, erros)
MEDIDO = "medido"                 # medido neste PC pelo próprio app

ROTULO_NIVEL = {OBSERVACAO: "Observação", HIPOTESE: "Hipótese", CONFIRMADO: "Problema confirmado"}
ROTULO_TIPO = {PROBLEMA: "Problema", MANUTENCAO: "Manutenção", PREFERENCIA: "Preferência",
               INFORMATIVO: "Informação"}


@dataclass
class Evidencia:
    texto: str
    origem: str = MEDIDO


@dataclass
class Resultado:
    regra: str
    objeto: str                       # o que foi avaliado (disco pelo nº de série, volume pelo GUID...)
    situacao: str
    titulo: str = ""
    nivel: str | None = None
    tipo: str | None = None
    resumo: str = ""
    evidencias: list[Evidencia] = field(default_factory=list)
    acao: str = ""                    # o que sugerimos (nunca aplicado automaticamente)
    risco: str = ""
    alternativa: str = ""             # outra explicação possível (obrigatória em hipóteses)
    nao_sabemos: str = ""             # o que os dados não permitem afirmar
    motivo: str = ""                  # por que não avaliado / observando
    gravidade: int = 0                # 0–100, para ordenar e comparar "piorou"
    retrato: dict = field(default_factory=dict)       # números comparáveis (mudança relevante)
    leituras: dict = field(default_factory=dict)      # chave -> valor a guardar com data
    confirmar_aberturas: int = 1      # regras de ESTADO: 2 (descarta leitura errada momentânea)
    area_saude: dict | None = None    # R13: linha da área de saúde do armazenamento
    ajuste: str | None = None         # id de um ajuste REVERSÍVEL já existente (aplicado pelo fluxo normal + Histórico)
    metricas_alvo: list = field(default_factory=list)   # métricas para comparar antes/depois (vazio = sem métrica)

    @property
    def chave(self) -> str:
        return f"{self.regra}|{self.objeto}"
