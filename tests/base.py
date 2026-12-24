"""Infraestrutura comum dos testes.

TRAVA DE SEGURANÇA
==================
Enquanto os testes rodam, `TravaSistema` substitui as funções que alteram o
Windows por versões que BLOQUEIAM e registram a tentativa:

- registro.escrever / registro.apagar_valor  → só liberados na chave de teste
  HKCU\\Software\\OtimizadorTeste (usada apenas pelos testes da categoria "sistema");
- sistema.executar                           → bloqueia comandos que mudam algo
  (sc config/start/stop, powercfg /setactive|/hibernate, Remove-AppxPackage,
  Checkpoint-Computer, DISM de limpeza, shutdown, reg add/delete...);
- os.remove / os.rmdir / os.chmod            → só dentro da pasta temporária do teste;
- os.startfile, subprocess.Popen (rstrui)     → bloqueados;
- animações/tema do Windows (ctypes)          → bloqueados.

Além disso a pasta de dados do app (backup.json, log.txt) é trocada por uma
pasta temporária: os testes NUNCA leem ou gravam o data/ real.

Se algum código tentar escrever fora do permitido, o teste falha com
EscritaBloqueada — e nada chega ao sistema.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from core import contexto, registro, sistema  # noqa: E402

CHAVE_TESTE = r"Software\OtimizadorTeste"
PASTA_DADOS_REAL = os.path.normcase(os.path.join(RAIZ, "data"))

# Trechos (em minúsculas) de comandos que alteram o sistema.
_COMANDOS_PROIBIDOS = (
    "sc.exe config", "sc.exe start", "sc.exe stop", "sc config", "sc start", "sc stop",
    "powercfg /setactive", "powercfg /hibernate", "powercfg /h ", "powercfg /duplicatescheme",
    "powercfg /setacvalueindex", "powercfg /setdcvalueindex", "powercfg /change",
    "remove-appxpackage", "add-appxpackage", "checkpoint-computer", "enable-computerrestore",
    "disable-computerrestore", "startcomponentcleanup",
    "shutdown", "reg add", "reg delete", "reg import", "set-itemproperty", "new-itemproperty",
    "remove-itemproperty", "remove-item", "new-item", "set-mppreference", "disable-mmagent",
    "fsutil behavior set", "bcdedit", "netsh", "stop-service", "start-service", "set-service",
    "msiexec", "/verysilent", "unins", "uninstall",
)


class EscritaBloqueada(AssertionError):
    """Tentativa de alterar o sistema durante os testes."""


class TravaSistema:
    def __init__(self):
        self.tentativas: list[str] = []
        self.pasta_temp = tempfile.mkdtemp(prefix="otimizador_testes_")
        self._originais = []

    # ------------------------------------------------------------------ util
    def _bloquear(self, descricao: str):
        self.tentativas.append(descricao)
        raise EscritaBloqueada(f"Bloqueado durante os testes: {descricao}")

    def _trocar(self, alvo, nome, novo):
        self._originais.append((alvo, nome, getattr(alvo, nome)))
        setattr(alvo, nome, novo)

    def _dentro_temp(self, caminho) -> bool:
        c = os.path.normcase(os.path.abspath(str(caminho)))
        return c.startswith(os.path.normcase(self.pasta_temp) + os.sep) or \
            c.startswith(os.path.normcase(tempfile.gettempdir()) + os.sep + "otimizador_teste")

    # --------------------------------------------------------------- instalar
    def instalar(self):
        trava = self
        esc_orig, apg_orig, exe_orig = registro.escrever, registro.apagar_valor, sistema.executar
        rm_orig, rmdir_orig, chmod_orig = os.remove, os.rmdir, os.chmod

        def escrever(hive, caminho, nome, tipo, valor):
            if hive == "HKCU" and caminho.lower().startswith(CHAVE_TESTE.lower()):
                return esc_orig(hive, caminho, nome, tipo, valor)
            trava._bloquear(f"registro.escrever {hive}\\{caminho}\\{nome}")

        def apagar_valor(hive, caminho, nome):
            if hive == "HKCU" and caminho.lower().startswith(CHAVE_TESTE.lower()):
                return apg_orig(hive, caminho, nome)
            trava._bloquear(f"registro.apagar_valor {hive}\\{caminho}\\{nome}")

        def executar(args, *a, **k):
            texto = " ".join(str(x) for x in args).lower()
            for proibido in _COMANDOS_PROIBIDOS:
                if proibido in texto:
                    trava._bloquear(f"comando: {texto[:160]}")
            return exe_orig(args, *a, **k)

        def remove(caminho, *a, **k):
            if not trava._dentro_temp(caminho):
                trava._bloquear(f"os.remove {caminho}")
            return rm_orig(caminho, *a, **k)

        def rmdir(caminho, *a, **k):
            if not trava._dentro_temp(caminho):
                trava._bloquear(f"os.rmdir {caminho}")
            return rmdir_orig(caminho, *a, **k)

        def chmod(caminho, modo, *a, **k):
            if not trava._dentro_temp(caminho):
                trava._bloquear(f"os.chmod {caminho}")
            return chmod_orig(caminho, modo, *a, **k)

        self._trocar(registro, "escrever", escrever)
        self._trocar(registro, "apagar_valor", apagar_valor)
        self._trocar(sistema, "executar", executar)
        self._trocar(os, "remove", remove)
        self._trocar(os, "rmdir", rmdir)
        self._trocar(os, "chmod", chmod)
        self._trocar(os, "startfile", lambda *a, **k: trava._bloquear(f"os.startfile {a}"))
        class PopenVigiado(subprocess.Popen):   # continua sendo uma classe (asyncio herda dela)
            def __init__(self, args, *a, **k):
                texto = " ".join(map(str, args)).lower() if isinstance(args, (list, tuple)) \
                    else str(args).lower()
                for proibido in _COMANDOS_PROIBIDOS + ("rstrui",):
                    if proibido in texto:
                        trava._bloquear(f"subprocess.Popen {texto[:160]}")
                super().__init__(args, *a, **k)
        self._trocar(subprocess, "Popen", PopenVigiado)

        # Módulos que importaram `executar` direto (from core.sistema import executar)
        import importlib
        for nome_mod in ("core.tweaks", "core.catalogo", "core.diagnostico", "core.limpeza",
                         "core.catalogo_agressivo", "core.apps", "core.restore_point", "ui.dialogos"):
            try:
                mod = importlib.import_module(nome_mod)
            except Exception:
                continue
            if getattr(mod, "executar", None) is exe_orig:
                self._trocar(mod, "executar", executar)

        # Animações e tema do Windows (chamadas diretas via ctypes)
        from core import catalogo
        self._trocar(catalogo, "_anim_definir", lambda *a: trava._bloquear("animações do Windows"))
        self._trocar(catalogo, "_avisar_tema", lambda *a: trava._bloquear("aviso de tema do Windows"))
        self._trocar(catalogo, "_mouse_definir", lambda *a: trava._bloquear("aceleração do mouse"))
        self._trocar(catalogo, "_aderencia_definir", lambda *a: trava._bloquear("teclas de aderência"))
        from core import rotina as _rotina
        self._trocar(_rotina, "_postar_fechar", lambda *a: trava._bloquear("fechar programa (WM_CLOSE)"))
        self._trocar(_rotina, "_matar", lambda *a: trava._bloquear("fechar programa à força"))
        from core import limpeza as _limpeza
        self._trocar(_limpeza, "_esvaziar_lixeira", lambda *a: trava._bloquear("esvaziar a Lixeira"))
        from core import atualizacao as _atualizacao
        self._trocar(_atualizacao, "instalar", lambda *a: trava._bloquear("abrir o instalador da atualização"))

        # Apaga a pasta temporária também no fim do processo (algo pode recriá-la
        # depois de remover(), ex.: um log gravado ao fechar a janela).
        import atexit
        atexit.register(shutil.rmtree, self.pasta_temp, True)

        # Pasta de dados temporária (nunca o data/ real)
        dados = os.path.join(self.pasta_temp, "data")
        os.makedirs(dados, exist_ok=True)
        contexto.definir_pasta_dados(dados)
        # Processos filhos (ex.: o app aberto pelo teste de consumo) herdam o isolamento.
        self._env_anterior = os.environ.get(contexto.VAR_PASTA_DADOS)
        os.environ[contexto.VAR_PASTA_DADOS] = dados
        assert os.path.normcase(contexto.pasta_dados()) != PASTA_DADOS_REAL
        return self

    def remover(self):
        if getattr(self, "_env_anterior", None) is None:
            os.environ.pop(contexto.VAR_PASTA_DADOS, None)
        else:
            os.environ[contexto.VAR_PASTA_DADOS] = self._env_anterior
        for alvo, nome, original in reversed(self._originais):
            setattr(alvo, nome, original)
        self._originais.clear()
        shutil.rmtree(self.pasta_temp, ignore_errors=True)


TRAVA: TravaSistema | None = None


def garantir_trava() -> TravaSistema:
    """Instala a trava uma única vez por execução (o executor chama isto antes de tudo)."""
    global TRAVA
    if TRAVA is None:
        TRAVA = TravaSistema().instalar()
    return TRAVA


def resetar_estado_app(simular: bool):
    """Zera caches de simulação e backup em memória entre os testes."""
    from core import backup, catalogo, catalogo_agressivo, historico, metricas
    contexto.definir_simulacao(simular)
    backup.resetar_simulacao()          # também fecha o histórico (memória da simulação)
    metricas.fechar_memoria()
    from core import comparador
    comparador.esquecer_memoria()
    from core import rotina
    rotina.esquecer_memoria()
    from core import hardware_analyzer
    hardware_analyzer.definir_para_teste(None)   # nunca o analisador real
    from core.inteligencia import registro as registro_diag
    registro_diag.fechar_todos()
    registro_diag._FALHA_TESTE = None
    historico._FALHA_TESTE = None
    for _g, t in catalogo.tweaks_seguros() + catalogo_agressivo.tweaks_agressivos():
        t._sim_aplicado = None
    dados = contexto.pasta_dados()
    for nome in os.listdir(dados):
        p = os.path.join(dados, nome)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        else:
            os.remove(p)


class TesteBase(unittest.TestCase):
    """Base: trava instalada, pasta de dados temporária, estado zerado."""
    simular = True

    @classmethod
    def setUpClass(cls):
        cls.trava = garantir_trava()

    def setUp(self):
        resetar_estado_app(self.simular)
        self._tentativas_antes = len(self.trava.tentativas)

    def tearDown(self):
        contexto.definir_simulacao(False)

    def assertNadaBloqueado(self):
        novas = self.trava.tentativas[self._tentativas_antes:]
        self.assertEqual(novas, [], f"Houve tentativa de alterar o sistema: {novas}")


class RegistroFalso:
    """Registro em memória para testar a lógica de escrita SEM tocar o Windows.

    Uso: with RegistroFalso({("HKCU", r"Caminho", "Nome"): (REG_DWORD, 1)}) as reg: ...
    """

    def __init__(self, inicial: dict | None = None):
        self.valores = dict(inicial or {})
        self._orig = None

    def __enter__(self):
        self._orig = (registro.ler, registro.escrever, registro.apagar_valor, registro.chave_existe)

        def ler(hive, caminho, nome):
            v = self.valores.get((hive, caminho, nome))
            if v is None:
                return {"existe": False, "tipo": None, "valor": None}
            return {"existe": True, "tipo": v[0], "valor": v[1]}

        def escrever(hive, caminho, nome, tipo, valor):
            self.valores[(hive, caminho, nome)] = (tipo, valor)

        def apagar_valor(hive, caminho, nome):
            self.valores.pop((hive, caminho, nome), None)

        def chave_existe(hive, caminho):
            return any(h == hive and c == caminho for h, c, _n in self.valores)

        registro.ler, registro.escrever = ler, escrever
        registro.apagar_valor, registro.chave_existe = apagar_valor, chave_existe
        return self

    def __exit__(self, *exc):
        registro.ler, registro.escrever, registro.apagar_valor, registro.chave_existe = self._orig
        return False
