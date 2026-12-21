"""Reparos, ponto de restauração sempre novo, mouse sem aceleração e limpeza nova (Update, miniaturas,
Lixeira) — sem alterar o Windows: comandos, registro, mouse e Lixeira são falsos ou simulados."""

import os
import time
import winreg
from unittest import mock

from tests.base import RegistroFalso, TesteBase

from core import catalogo, contexto, limpeza, reparos, restore_point as RP, sistema
from core.sistema import Saida

CHAVE = ("HKLM", RP._CHAVE_SR, RP._VALOR_FREQ)


# ======================================================================= ponto de restauração
class TestPontoSempreNovo(TesteBase):
    simular = False

    def criar(self, reg, falha=False):
        """criar_ponto com PowerShell e leitura de pontos falsos; devolve o valor da chave DURANTE a criação."""
        visto = {}

        def ps(script, timeout=0):
            if "Checkpoint-Computer" in script:
                visto["durante"] = reg.valores.get(CHAVE)
                if falha:
                    raise RuntimeError("Checkpoint falhou")
            return Saida(0, "", "")
        pontos = iter([None, RP.Ponto(7, RP.datetime.now(), "Otimizador Windows 11 - teste")])
        with mock.patch("core.admin.eh_admin", return_value=True), \
                mock.patch.object(RP, "powershell", side_effect=ps), \
                mock.patch.object(RP, "ultimo_ponto", side_effect=lambda: next(pontos)):
            try:
                r = RP.criar_ponto("Otimizador Windows 11 - teste")
            except RuntimeError:
                r = None
        return visto.get("durante"), r

    def test_valor_ausente_volta_a_nao_existir(self):
        with RegistroFalso() as reg:
            durante, r = self.criar(reg)
            self.assertEqual(durante, (winreg.REG_DWORD, 0))
            self.assertNotIn(CHAVE, reg.valores)
        self.assertEqual(r.status, RP.CRIADO)

    def test_valor_original_e_restaurado_mesmo_com_falha(self):
        with RegistroFalso({CHAVE: (winreg.REG_DWORD, 1440)}) as reg:
            durante, _r = self.criar(reg, falha=True)
            self.assertEqual(durante, (winreg.REG_DWORD, 0))
            self.assertEqual(reg.valores[CHAVE], (winreg.REG_DWORD, 1440))

    def test_ja_liberado_nao_mexe(self):
        with RegistroFalso({CHAVE: (winreg.REG_DWORD, 0)}) as reg:
            with mock.patch.object(reg, "valores", wraps=reg.valores):
                self.criar(reg)
            self.assertEqual(reg.valores[CHAVE], (winreg.REG_DWORD, 0))

    def test_sem_admin_nem_tenta_mexer_na_chave(self):
        with RegistroFalso() as reg, mock.patch("core.admin.eh_admin", return_value=False), \
                mock.patch.object(RP, "powershell", return_value=Saida(1, "", "acesso negado")), \
                mock.patch.object(RP, "ultimo_ponto", return_value=None):
            RP.criar_ponto()
        self.assertEqual(reg.valores, {})

    def test_ponto_do_app_recente_e_reaproveitado(self):
        recente = RP.Ponto(3, RP.datetime.now(), "Otimizador Windows 11 - antes")
        with RegistroFalso() as reg, mock.patch.object(RP, "ultimo_ponto", return_value=recente), \
                mock.patch.object(RP, "powershell") as ps:
            r = RP.criar_ponto()
        ps.assert_not_called()
        self.assertEqual(r.status, RP.RECENTE)
        self.assertEqual(reg.valores, {})


# ======================================================================= mouse
class TestMouse(TesteBase):
    simular = False

    def tweak(self):
        return next(t for _g, t in catalogo.tweaks_seguros() if t.id == "mouse_sem_aceleracao")

    def test_aplicar_e_desfazer_voltam_ao_original(self):
        estado = {"v": [6, 10, 1]}
        chamadas = []

        def definir(v):
            chamadas.append(list(v))
            estado["v"] = list(v)
        with mock.patch.object(catalogo, "_mouse_ler", side_effect=lambda: list(estado["v"])), \
                mock.patch.object(catalogo, "_mouse_definir", side_effect=definir):
            t = self.tweak()
            self.assertFalse(t.get_estado().aplicado)
            self.assertTrue(t.aplicar().ok)
            self.assertEqual(chamadas[-1], [0, 0, 0])
            self.assertTrue(t.get_estado().aplicado)
            self.assertTrue(t.desfazer().ok)
            self.assertEqual(chamadas[-1], [6, 10, 1])
        self.assertNadaBloqueado()

    def test_esta_na_aba_segura_e_no_otimizar(self):
        from core import otimizacao_maxima
        self.assertEqual(self.tweak().aba, catalogo.ABA_SEGURA)
        self.assertIn("mouse_sem_aceleracao", {t.id for _g, t in catalogo.tweaks_seguros()})
        self.assertTrue(callable(otimizacao_maxima.planejar))


# ======================================================================= limpeza nova
class TestLimpezaNova(TesteBase):
    simular = False

    def pasta(self, nome):
        p = os.path.join(contexto.pasta_dados(), nome, "microsoft", "windows", "explorer")
        os.makedirs(os.path.join(p, "sub"), exist_ok=True)
        for arq in ("thumbcache_256.db", "thumbcache_idx.db", "iconcache_32.db", "outro.db",
                    os.path.join("sub", "thumbcache_x.db")):
            with open(os.path.join(p, arq), "wb") as f:
                f.write(b"x" * 100)
        return p

    def test_miniaturas_so_thumbcache_e_sem_subpastas(self):
        p = self.pasta("mini")
        alvo = limpeza.Alvo("miniaturas", "Miniaturas", "", [p], 0, padroes=("thumbcache_*.db",), recursivo=False)
        m = limpeza.medir(alvo)
        self.assertEqual(sorted(os.path.basename(a) for a, _t in m.arquivos),
                         ["thumbcache_256.db", "thumbcache_idx.db"])
        r = limpeza.limpar(alvo, m)
        self.assertEqual(r.apagados, 2)
        self.assertEqual(sorted(os.listdir(p)), ["iconcache_32.db", "outro.db", "sub"])
        self.assertTrue(os.path.exists(os.path.join(p, "sub", "thumbcache_x.db")))

    def test_alvos_novos_existem_e_nao_entram_no_otimizar(self):
        from core import otimizacao_maxima
        ids = [a.id for a in limpeza.ALVOS]
        for novo in ("update_download", "miniaturas", "lixeira"):
            self.assertIn(novo, ids)
            self.assertNotIn(novo, otimizacao_maxima.ALVOS_LIMPEZA)
        upd = next(a for a in limpeza.ALVOS if a.id == "update_download")
        self.assertTrue(upd.requer_admin)
        self.assertGreaterEqual(upd.idade_min_s, 10 * limpeza.DIA)
        self.assertTrue(limpeza._pasta_segura(upd.pastas[0]))

    def test_pasta_fora_da_lista_segura_e_ignorada(self):
        for p in (r"C:\Users\Usuario\Documents", r"C:\Windows\System32", r"C:\Windows\SoftwareDistribution",
                  r"C:\Users\Usuario\AppData\Local\Microsoft"):
            self.assertFalse(limpeza._pasta_segura(p), p)
        self.assertTrue(limpeza._pasta_segura(r"C:\Users\Usuario\AppData\Local\Microsoft\Windows\Explorer"))

    def test_lixeira(self):
        estado = {"tam": 5000, "itens": 3}

        def esvaziar():
            estado.update(tam=0, itens=0)
        alvo = next(a for a in limpeza.ALVOS if a.id == "lixeira")
        with mock.patch.object(limpeza, "_consultar_lixeira", side_effect=lambda: (estado["tam"], estado["itens"])), \
                mock.patch.object(limpeza, "_esvaziar_lixeira", side_effect=esvaziar) as esv:
            m = limpeza.medir(alvo)
            self.assertEqual((m.bytes_total, m.n), (5000, 3))
            r = limpeza.limpar(alvo, m)
        esv.assert_called_once()
        self.assertEqual(r.bytes_liberados, 5000)

    def test_lixeira_em_simulacao_nao_esvazia(self):
        contexto.definir_simulacao(True)
        alvo = next(a for a in limpeza.ALVOS if a.id == "lixeira")
        with mock.patch.object(limpeza, "_consultar_lixeira", return_value=(5000, 3)):
            r = limpeza.limpar(alvo, limpeza.medir(alvo))
        self.assertEqual(r.bytes_liberados, 0)
        self.assertNadaBloqueado()                 # a trava bloquearia o esvaziamento real

    def test_lixeira_real_so_leitura(self):
        tam, itens = limpeza._consultar_lixeira()
        self.assertGreaterEqual(tam, 0)
        self.assertGreaterEqual(itens, 0)


# ======================================================================= reparos
class TestReparos(TesteBase):
    simular = False

    def falsos(self, rc=0, saida="ok"):
        cmds = []

        def exe(args, timeout=0, **k):
            cmds.append(" ".join(args))
            return Saida(rc(args) if callable(rc) else rc, saida, "")

        def ps(script, timeout=0):
            cmds.append("PS: " + script)
            return Saida(0, "", "")
        return cmds, mock.patch.object(sistema, "executar", side_effect=exe), \
            mock.patch.object(sistema, "powershell", side_effect=ps)

    def test_catalogo_completo_e_explicado(self):
        ids = [r.id for r in reparos.REPAROS]
        self.assertEqual(ids, ["arquivos", "rede", "dns", "update", "audio", "explorer", "icones", "store"])
        for r in reparos.REPAROS:
            self.assertTrue(r.quando and r.o_que_faz and r.tempo and r.passos, r.id)
        self.assertIn("IP fixo", reparos.por_id("rede").aviso)

    def test_simulacao_nao_executa_nada(self):
        contexto.definir_simulacao(True)
        cmds, p1, p2 = self.falsos()
        with p1, p2:
            for r in reparos.REPAROS:
                res = reparos.executar(r)
                self.assertTrue(res.ok)
        self.assertEqual(cmds, [])
        self.assertNadaBloqueado()

    def test_sem_admin_nada_roda(self):
        cmds, p1, p2 = self.falsos()
        with p1, p2:
            res = reparos.executar(reparos.por_id("rede"), admin=False)
        self.assertEqual(cmds, [])
        self.assertFalse(res.ok)
        self.assertIn("administrador", res.linhas[0][2])
        with p1, p2:
            self.assertTrue(reparos.executar(reparos.por_id("dns"), admin=False).ok)   # dns não precisa
        self.assertEqual(cmds, ["ipconfig /flushdns"])

    def test_comandos_da_rede_e_dos_arquivos(self):
        cmds, p1, p2 = self.falsos()
        with p1, p2:
            reparos.executar(reparos.por_id("rede"), admin=True)
            reparos.executar(reparos.por_id("arquivos"), admin=True)
        self.assertEqual(cmds, ["ipconfig /flushdns", "netsh winsock reset", "netsh int ip reset",
                                "dism.exe /Online /Cleanup-Image /RestoreHealth", "sfc.exe /scannow"])

    def test_passo_que_falha_nao_impede_os_seguintes(self):
        cmds, p1, p2 = self.falsos(rc=lambda a: 5 if a[0] == "netsh" and a[1] == "winsock" else 0)
        with p1, p2:
            res = reparos.executar(reparos.por_id("rede"), admin=True)
        self.assertEqual(len(cmds), 3)
        self.assertEqual([ok for ok, *_ in res.linhas], [True, False, True])
        self.assertFalse(res.ok)

    def test_saida_utf16_do_sfc_fica_legivel(self):
        cmds, p1, _p2 = self.falsos(saida="V\x00e\x00r\x00i\x00f\x00i\x00c\x00a\x00ç\x00ã\x00o\x00 \x00o\x00k\x00")
        with p1:
            ok, det = reparos._rodar(reparos.Passo("sfc", ["sfc.exe", "/scannow"]))
        self.assertTrue(ok)
        self.assertEqual(det, "Verificação ok")

    def test_update_para_apaga_e_liga(self):
        pasta = os.path.join(contexto.pasta_dados(), "softwaredistribution", "download")
        os.makedirs(pasta)
        with open(os.path.join(pasta, "kb.cab"), "wb") as f:
            f.write(b"x" * 1000)
        alvo = limpeza.Alvo("update_download", "Update", "", [pasta], 10 * limpeza.DIA)
        cmds, p1, p2 = self.falsos()
        with p1, p2, mock.patch.object(limpeza, "ALVOS", [alvo]):
            res = reparos.executar(reparos.por_id("update"), admin=True)
        self.assertTrue(res.ok, res.linhas)
        self.assertIn("Stop-Service -Name wuauserv", cmds[0])
        self.assertIn("Start-Service -Name wuauserv", cmds[1])
        self.assertEqual(os.listdir(pasta), [])                  # recente também sai (serviço parado)

    def test_icones_apaga_so_caches_e_explorer_volta(self):
        base = os.path.join(contexto.pasta_dados(), "local")
        exp = os.path.join(base, "Microsoft", "Windows", "Explorer")
        os.makedirs(exp)
        for n in ("iconcache_32.db", "thumbcache_256.db", "manter.txt"):
            open(os.path.join(exp, n), "w").close()
        open(os.path.join(base, "IconCache.db"), "w").close()
        cmds, p1, p2 = self.falsos()
        with p1, p2, mock.patch.dict(os.environ, {"LOCALAPPDATA": base}), \
                mock.patch.object(reparos, "_EXPLORER_CACHE", exp), \
                mock.patch.object(reparos, "_explorer_rodando", return_value=True):
            res = reparos.executar(reparos.por_id("icones"), admin=True)
        self.assertTrue(res.ok, res.linhas)
        self.assertEqual(cmds, ["taskkill /f /im explorer.exe"])
        self.assertEqual(os.listdir(exp), ["manter.txt"])
        self.assertFalse(os.path.exists(os.path.join(base, "IconCache.db")))

    def test_explorer_nao_volta_sozinho_abre_sem_admin(self):
        estado = {"n": 0}

        def rodando():
            estado["n"] += 1
            return estado["n"] > 16                    # só depois de abrir de novo
        cmds, p1, p2 = self.falsos()
        with p1, p2, mock.patch.object(reparos, "_explorer_rodando", side_effect=rodando), \
                mock.patch.object(reparos.time, "sleep"):
            txt = reparos._iniciar_explorer()
        self.assertEqual(cmds, ["runas /trustlevel:0x20000 explorer.exe"])
        self.assertIn("aberto de novo", txt)


class TestAbaReparos(TesteBase):
    simular = True

    def test_aba_abre_e_simula_um_reparo(self):
        from ui.janela import App
        app = App(simular=True, admin=False, aba_inicial="reparos", diagnostico=False)
        try:
            pg = app._paginas["reparos"]
            pg.montar_agora()
            self.assertEqual(set(pg._cards), {r.id for r in reparos.REPAROS})
            with mock.patch("ui.pagina_reparos.perguntar", return_value=True):
                pg.executar(reparos.por_id("rede"))
            fim = time.time() + 20
            while pg._ocupado and time.time() < fim:
                app.update()
                time.sleep(0.02)
            self.assertFalse(pg._ocupado)
        finally:
            app.destroy()
        self.assertNadaBloqueado()
