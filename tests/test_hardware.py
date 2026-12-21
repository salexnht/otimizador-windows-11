"""UNIDADE — reconhecimento de hardware de VÁRIOS fabricantes com dados falsos.

Importante: isto prova que o código classifica e se comporta corretamente com dados
como os de PCs Intel, AMD, notebooks, HDs, falta de sensores etc. NÃO substitui um
teste em um PC real com esse hardware (ver relatório).
"""

from unittest import mock

from tests.base import TesteBase

from core import fontes, fontes_gpu, hardware
from core.hardware import CPU, classificar_gpu, fabricante_cpu, montar
from core.monitor import FonteIndisponivel


class TestClassificacaoGPU(TesteBase):
    CASOS = [
        # nome, pnp, (fabricante, virtual, integrada)
        ("NVIDIA GeForce RTX 5070", r"PCI\VEN_10DE&DEV_2F04", ("NVIDIA", False, False)),
        ("NVIDIA GeForce GTX 1650", r"PCI\VEN_10DE&DEV_1F82", ("NVIDIA", False, False)),
        ("AMD Radeon RX 7800 XT", r"PCI\VEN_1002&DEV_747E", ("AMD", False, False)),
        ("AMD Radeon(TM) Graphics", r"PCI\VEN_1002&DEV_164E", ("AMD", False, True)),
        ("AMD Radeon 780M Graphics", r"PCI\VEN_1002&DEV_15BF", ("AMD", False, True)),
        ("AMD Radeon Vega 8 Graphics", r"PCI\VEN_1002&DEV_15DD", ("AMD", False, True)),
        ("AMD Radeon Pro W7600", r"PCI\VEN_1002&DEV_7480", ("AMD", False, False)),
        ("Intel(R) UHD Graphics 770", r"PCI\VEN_8086&DEV_4680", ("Intel", False, True)),
        ("Intel(R) Iris(R) Xe Graphics", r"PCI\VEN_8086&DEV_9A49", ("Intel", False, True)),
        ("Intel(R) Arc(TM) A770 Graphics", r"PCI\VEN_8086&DEV_56A0", ("Intel", False, False)),
        ("Intel(R) Arc(TM) B580 Graphics", r"PCI\VEN_8086&DEV_E20B", ("Intel", False, False)),
        ("Intel(R) Arc(TM) Graphics", r"PCI\VEN_8086&DEV_7D55", ("Intel", False, True)),   # Meteor Lake (integrada)
        ("Parsec Virtual Display Adapter", r"ROOT\DISPLAY\0000", (None, True, None)),
        ("Microsoft Basic Display Adapter", r"PCI\VEN_1414&DEV_008C", ("Microsoft", True, None)),
        ("Microsoft Remote Display Adapter", r"SWD\REMOTEDISPLAYENUM\RDPIDD", (None, True, None)),
        ("Placa desconhecida", r"PCI\VEN_1234&DEV_1111", (None, False, None)),
    ]

    def test_classificacao(self):
        for nome, pnp, esperado in self.CASOS:
            with self.subTest(nome):
                self.assertEqual(classificar_gpu(nome, pnp), esperado)

    def test_fabricante_cpu(self):
        self.assertEqual(fabricante_cpu("AuthenticAMD", "AMD Ryzen 5 7600"), "AMD")
        self.assertEqual(fabricante_cpu("GenuineIntel", "Intel(R) Core(TM) i5-12400F"), "Intel")
        self.assertEqual(fabricante_cpu(None, "Intel(R) Celeron(R) N4020"), "Intel")
        self.assertEqual(fabricante_cpu("CentaurHauls", "VIA"), "CentaurHauls")
        self.assertIsNone(fabricante_cpu(None, None))


class TestInventarioMultiHardware(TesteBase):
    def test_notebook_intel_com_hd_e_wifi(self):
        dados = {
            "gpus": [{"nome": "Intel(R) UHD Graphics 620", "pnp": r"PCI\VEN_8086&DEV_5917", "driver": "31.0.101.2111",
                      "data": "2023-05-10"},
                     {"nome": "NVIDIA GeForce MX250", "pnp": r"PCI\VEN_10DE&DEV_1D13", "driver": "31.0.15.3623",
                      "data": "2023-06-01"}],
            "ram": {"cap": 8 * 2**30, "nominal": 2666, "conf": 2400, "fab": "Samsung", "modelo": "M471A1K43", "slot": "DIMM A"},
            "discos": [{"numero": 0, "nome": "WDC WD10SPZX", "tipo": "HDD", "bus": "SATA", "tam": 10**12,
                        "saude": "Healthy", "letras": ["C"]},
                       {"numero": 1, "nome": "SanDisk USB", "tipo": "Unspecified", "bus": "USB", "tam": 32 * 10**9,
                        "saude": "Healthy", "letras": "E"}],
            "rede": {"nome": "Wi-Fi", "desc": "Intel(R) Wi-Fi 6 AX201", "bps": 433_300_000, "status": "Up"},
        }
        cpu = CPU("Intel(R) Core(TM) i5-8265U", "Intel", 4, 8, 1600)
        inv = montar(dados, cpu, {"NVIDIA GeForce MX250": 2 * 2**30}, 8 * 2**30, {})
        self.assertEqual([(g.fabricante, g.integrada) for g in inv.gpus], [("Intel", True), ("NVIDIA", False)])
        self.assertEqual(inv.gpus[1].vram_bytes, 2 * 2**30)
        self.assertIsNone(inv.gpus[0].vram_bytes)                  # não lida → None, sem inventar
        self.assertEqual(inv.ram_modulos[0].mhz_configurado, 2400)  # abaixo do nominal fica registrado
        self.assertEqual([(d.tipo, d.barramento) for d in inv.discos], [("HDD", "SATA"), (None, "USB")])
        self.assertEqual(inv.discos[1].letras, ["E"])
        self.assertTrue(inv.rede[0].conectado)
        self.assertEqual(inv.erros, {})

    def test_desktop_amd_com_radeon_e_igpu(self):
        dados = {"gpus": [{"nome": "AMD Radeon RX 6600", "pnp": r"PCI\VEN_1002&DEV_73FF"},
                          {"nome": "AMD Radeon(TM) Graphics", "pnp": r"PCI\VEN_1002&DEV_164E"}]}
        inv = montar(dados, CPU("AMD Ryzen 5 7600", "AMD"), {}, None, {})
        self.assertEqual([g.integrada for g in inv.gpus_reais], [False, True])

    def test_partes_que_falham_nao_derrubam_as_outras(self):
        dados = {"gpus": [{"nome": "Intel(R) HD Graphics 4000", "pnp": r"PCI\VEN_8086&DEV_0166"}],
                 "erro_discos": "Get-PhysicalDisk: acesso negado", "erro_rede": "módulo NetAdapter ausente"}
        inv = montar(dados, CPU(), {}, None, {"cpu": "registro ilegível"})
        self.assertEqual(len(inv.gpus), 1)
        self.assertEqual(inv.discos, [])
        self.assertIn("discos", inv.erros)
        self.assertIn("rede", inv.erros)
        self.assertIn("cpu", inv.erros)
        self.assertIsNone(inv.cpu.nome)

    def test_sem_nenhum_dado(self):
        inv = montar({}, CPU(), {}, None, {"wmi": "sem resposta"})
        self.assertEqual((inv.gpus, inv.discos, inv.rede, inv.ram_modulos), ([], [], [], []))


class TestFontesSemHardware(TesteBase):
    """Fontes em PCs sem o recurso: indisponível com motivo, nunca valor falso."""

    def test_sem_nvidia(self):
        with mock.patch.object(fontes_gpu.os.path, "exists", return_value=False):
            with self.assertRaises(FonteIndisponivel) as c:
                fontes_gpu.FonteGPUNvidia().preparar()
        self.assertIn("NVIDIA", str(c.exception))

    def test_sem_biblioteca_de_sensores(self):
        from core import temperatura
        falso = temperatura.Leitura(erro="Biblioteca LibreHardwareMonitor não encontrada (pasta lib).")
        with mock.patch.object(temperatura, "ler", return_value=falso), \
                mock.patch.object(fontes, "_eh_admin", return_value=True):
            with self.assertRaises(FonteIndisponivel) as c:
                fontes.FonteSensoresCPU().preparar()
        self.assertIn("LibreHardwareMonitor", str(c.exception))

    def test_sensores_sem_admin(self):
        from core import temperatura
        with mock.patch.object(temperatura, "ler", return_value=temperatura.Leitura(erro="não respondeu")), \
                mock.patch.object(fontes, "_eh_admin", return_value=False):
            with self.assertRaises(FonteIndisponivel) as c:
                fontes.FonteSensoresCPU().preparar()
        self.assertIn("administrador", str(c.exception))

    def test_gpu_windows_sem_gpu_fisica(self):
        inv = montar({"gpus": [{"nome": "Microsoft Basic Display Adapter", "pnp": r"PCI\VEN_1414&DEV_008C"}]},
                     CPU(), {}, None, {})
        with mock.patch.object(hardware, "inventario", return_value=inv), \
                mock.patch.object(fontes_gpu, "nomes_por_luid", return_value={"0x0_0x1": "Microsoft Basic Display Adapter"}):
            with self.assertRaises(FonteIndisponivel):
                fontes_gpu.FonteGPUWindows().preparar()

    def test_disco_sem_contadores(self):
        with mock.patch.object(fontes.psutil, "disk_io_counters", return_value={}):
            with self.assertRaises(FonteIndisponivel):
                fontes.FonteDisco().preparar()

    def test_rede_sem_adaptador_fisico(self):
        inv = montar({}, CPU(), {}, None, {})
        with mock.patch.object(hardware, "inventario", return_value=inv), \
                mock.patch.object(fontes.psutil, "net_io_counters", return_value={"Loopback Pseudo-Interface 1": None}):
            with self.assertRaises(FonteIndisponivel):
                fontes.FonteRede().preparar()


class TestEscolhaDeGPUsMultiFabricante(TesteBase):
    """Quais adaptadores a fonte de GPU do Windows monitora (sem tocar no driver)."""

    def gpu(self, nome, virtual=False):
        from core.hardware import GPU
        return GPU(nome, None, virtual, None)

    def alvo(self, luid, inv, ignorar_nv=True):
        from core.fontes_gpu import gpus_para_monitorar
        return sorted(gpus_para_monitorar(luid, inv, ignorar_nv).values())

    def test_nome_do_driver_diferente_do_wmi(self):
        luid = {1: "AMD Radeon(TM) Graphics", 2: "Microsoft Basic Render Driver"}
        self.assertEqual(self.alvo(luid, [self.gpu("AMD Radeon Graphics")]), ["AMD Radeon(TM) Graphics"])

    def test_nvidia_mais_integrada_amd_com_nome_diferente(self):
        luid = {1: "NVIDIA GeForce RTX 4060", 2: "AMD Radeon(TM) 780M"}
        inv = [self.gpu("NVIDIA GeForce RTX 4060"), self.gpu("AMD Radeon 780M Graphics")]
        self.assertEqual(self.alvo(luid, inv), ["AMD Radeon(TM) 780M"])       # NVIDIA fica com a NVML
        self.assertEqual(self.alvo(luid, inv, ignorar_nv=False), ["AMD Radeon(TM) 780M", "NVIDIA GeForce RTX 4060"])

    def test_virtuais_ficam_de_fora(self):
        luid = {1: "Parsec Virtual Display Adapter", 2: "Intel(R) UHD Graphics 770", 3: "Adaptador XYZ"}
        inv = [self.gpu("Parsec Virtual Display Adapter", True), self.gpu("Intel(R) UHD Graphics 770"),
               self.gpu("Adaptador XYZ", True)]                                   # inventário: virtual pelo PCI
        self.assertEqual(self.alvo(luid, inv), ["Intel(R) UHD Graphics 770"])

    def test_sem_inventario_usa_os_nomes_do_driver(self):
        luid = {1: "Intel(R) Arc(TM) A770 Graphics", 2: "Microsoft Basic Render Driver", 3: "Parsec Virtual Display"}
        self.assertEqual(self.alvo(luid, []), ["Intel(R) Arc(TM) A770 Graphics"])

    def test_nome_normalizado(self):
        from core.hardware import nome_normalizado
        self.assertEqual(nome_normalizado("AMD Radeon(TM) RX 7800 XT"), nome_normalizado("AMD Radeon RX 7800 XT"))
        self.assertEqual(nome_normalizado("Intel® Iris® Xe"), nome_normalizado("Intel(R) Iris(R) Xe"))
        self.assertNotEqual(nome_normalizado("RTX 4060"), nome_normalizado("RTX 4060 Ti"))

    def test_inventario_que_falha_vira_vazio_para_as_fontes(self):
        from unittest import mock
        from core import hardware
        with mock.patch.object(hardware, "inventario", side_effect=OSError("WMI caiu")):
            inv = hardware.inventario_ou_vazio()
        self.assertEqual((inv.gpus, inv.discos, inv.rede, inv.cpu.nome), ([], [], [], None))
        self.assertIn("WMI caiu", inv.erros["inventario"])
