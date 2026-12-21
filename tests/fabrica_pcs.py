"""PCs simulados para o motor de diagnóstico (Etapa 4a). Nada aqui lê o sistema real.

Cada função devolve um Fatos completo de um tipo de PC; os testes alteram só o que interessa.
"""

from datetime import datetime, timedelta

from core.detalhes import EstadoDisco
from core.hardware import CPU, GPU, AdaptadorRede, Disco, Inventario, ModuloRAM
from core.inteligencia.fatos import Fatos, VolumeInfo

GB = 2**30
AGORA = datetime(2026, 11, 19, 21, 0).timestamp()


def minutos(inicio: float, n: int, valor, mn=None, mx=None) -> list[tuple]:
    """n minutos seguidos a partir de `inicio` (valor fixo ou função do índice)."""
    saida = []
    for i in range(n):
        v = valor(i) if callable(valor) else valor
        saida.append((int(inicio // 60 * 60) + 60 * i, v, v if mn is None else mn, v if mx is None else mx))
    return saida


def sessoes_de_uso(dias=(0, 1, 2), horas=2.0, valor=40.0, inicio_hora=19) -> list[tuple]:
    """Sessões de uso (uma por dia, `horas` cada) terminando antes de AGORA."""
    linhas = []
    for d in dias:
        ini = (datetime.fromtimestamp(AGORA) - timedelta(days=d)).replace(hour=inicio_hora, minute=0).timestamp()
        linhas += minutos(ini, int(horas * 60), valor)
    return sorted(linhas)


def disco(numero, nome, midia="SSD", bus="NVMe", saude="Healthy", op=("OK",), uid=None, **contadores) -> EstadoDisco:
    d = EstadoDisco(numero, nome, uid or f"uid-{nome}-{numero}", f"SN{numero}", midia, bus, saude, list(op))
    for k, v in contadores.items():
        setattr(d, k, v)
    d.contadores_disponiveis = any(v is not None for v in contadores.values())
    if not d.contadores_disponiveis:
        d.motivo_contadores = "requer administrador"
    return d


def eventos_retrim(letras, dias_atras=2, idioma="pt") -> list[dict]:
    from core.inteligencia.fatos import classificar_otimizacao
    op = {"pt": "otimizar novamente", "en": "retrim", "desconhecido": "réoptimiser"}[idioma]
    binario = "00000000BC020000" if idioma != "desconhecido" else "00000000FFFF0000"
    return [classificar_otimizacao({"t": AGORA - dias_atras * 86400, "id": 258, "op": op, "vol": f"({x})",
                                    "bin": binario}) for x in letras]


def pc_gamer_saudavel() -> Fatos:
    """64 GB, AMD + NVIDIA, 2 NVMe + 2 SATA, tudo certo (parecido com o PC do usuário)."""
    inv = Inventario(
        CPU("AMD Ryzen 7 5800X3D 8-Core Processor", "AMD", 8, 16, 3400),
        [GPU("NVIDIA GeForce RTX 5070", "NVIDIA", False, False, "PCI\\VEN_10DE&DEV_2F04", "32.0.16.1692",
             "2026-09-03", 12 * GB),
         GPU("Parsec Virtual Display Adapter", None, True, None, "ROOT\\DISPLAY\\0000")],
        64 * GB, [ModuloRAM(16 * GB, 3200, 3200, "Kingston", "KF3200C16D4/16GX", f"DIMM_{s}") for s in
                  ("A1", "A2", "B1", "B2")],
        [Disco(0, "KINGSTON SFYRS1000G", "SSD", "NVMe", 10**12, "Healthy", ["C"]),
         Disco(1, "CT1000BX500SSD1", "SSD", "SATA", 10**12, "Healthy", ["E"])],
        [AdaptadorRede("Ethernet", "Intel(R) Ethernet Controller I225-V", 10**9, True)], AGORA)
    return Fatos(
        agora=AGORA, inventario=inv, tem_bateria=False, ram_total=64 * GB,
        metricas={"ram.uso": sessoes_de_uso(valor=30.0), "ram.commit": sessoes_de_uso(valor=35.0),
                  "ram.paginas_entrada": sessoes_de_uso(valor=5.0)},
        discos=[disco(0, "KINGSTON SFYRS1000G"), disco(1, "CT1000BX500SSD1", bus="SATA")],
        volumes=[VolumeInfo("C:", "\\\\?\\Volume{c}\\", 1000 * GB, 400 * GB, "NTFS"),
                 VolumeInfo("E:", "\\\\?\\Volume{e}\\", 1000 * GB, 700 * GB, "NTFS")],
        trim={"NTFS": True, "ReFS": True},
        otimizacao={"eventos": eventos_retrim(["C:", "E:"]), "tarefa": "Ready"},
        pendentes_app=[], reinicio_windows={"wu": False, "cbs": False, "desde": None}, segundos_ligado=7200,
        energia={"plano": "381b4222-f694-41f0-9685-ff5bb260df2e", "plano_nome": "Equilibrado", "modo_ac": None})


def pc_modesto_notebook() -> Fatos:
    """Notebook Intel, 8 GB (1 módulo), SSD SATA, Intel integrada."""
    f = pc_gamer_saudavel()
    f.inventario = Inventario(
        CPU("Intel(R) Core(TM) i5-1135G7", "Intel", 4, 8, 2400),
        [GPU("Intel(R) Iris(R) Xe Graphics", "Intel", False, True, "PCI\\VEN_8086&DEV_9A49", "31.0.101.4502",
             "2025-06-10", None)],
        8 * GB, [ModuloRAM(8 * GB, 3200, 3200, "Samsung", "M471A1K43DB1-CWE", "ChannelA-DIMM0")],
        [Disco(0, "WDC PC SN530", "SSD", "NVMe", 256 * 10**9, "Healthy", ["C"])],
        [AdaptadorRede("Wi-Fi", "Intel(R) Wi-Fi 6 AX201", 866 * 10**6, True)], AGORA)
    f.tem_bateria, f.ram_total = True, 8 * GB
    f.discos = [disco(0, "WDC PC SN530")]
    f.volumes = [VolumeInfo("C:", "\\\\?\\Volume{n}\\", 237 * GB, 60 * GB, "NTFS")]
    f.otimizacao = {"eventos": eventos_retrim(["C:"]), "tarefa": "Ready"}
    return f


def pc_antigo_hd() -> Fatos:
    """Desktop antigo: 4 GB DDR3, sistema num HD, GPU AMD, contadores com admin."""
    f = pc_gamer_saudavel()
    f.inventario = Inventario(
        CPU("Intel(R) Core(TM) i3-3220 CPU @ 3.30GHz", "Intel", 2, 4, 3300),
        [GPU("AMD Radeon HD 7700 Series", "AMD", False, False, "PCI\\VEN_1002&DEV_683D", "15.201.1151.1008",
             "2015-11-04", 1 * GB)],
        4 * GB, [ModuloRAM(4 * GB, 1600, 1600, "Kingston", "99U5471-020.A00LF", "DIMM0")],
        [Disco(0, "WDC WD5000AAKX", "HDD", "SATA", 500 * 10**9, "Healthy", ["C"])],
        [AdaptadorRede("Ethernet", "Realtek PCIe GbE Family Controller", 10**9, True)], AGORA)
    f.ram_total = 4 * GB
    f.discos = [disco(0, "WDC WD5000AAKX", midia="HDD", bus="SATA", erros_nc_leitura=0, erros_nc_escrita=0,
                      desgaste_pct=None, temperatura_c=38)]
    f.volumes = [VolumeInfo("C:", "\\\\?\\Volume{h}\\", 465 * GB, 120 * GB, "NTFS")]
    f.otimizacao = {"eventos": [], "tarefa": "Ready"}
    return f


def pc_sem_dados() -> Fatos:
    """Nada pôde ser lido (WMI quebrado, sem permissão, sem histórico)."""
    motivo = "OSError: simulado — leitura falhou"
    return Fatos(agora=AGORA, indisponivel={k: motivo for k in (
        "inventario", "bateria", "ram", "metricas", "discos", "volumes", "trim", "otimizacao", "pendentes_app",
        "reinicio", "energia")})
