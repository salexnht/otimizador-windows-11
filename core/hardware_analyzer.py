"""Integração com o Hardware Analyzer (projeto irmão em ..\\Hardware Analyzer).

O analisador lê o PC (somente leitura) e grava saida\\perfil_hardware.json com:
  • compatibilidade de cada ajuste (mesmos ids do catálogo) → status, politica, justificativa;
  • protecoes → processos que nunca podem ser fechados e serviços que nunca podem ser desativados
    (programa de caixa, banco de dados local, TEF, acesso remoto do suporte, Spooler, HID…).

Políticas:
  pode_aplicar ......... pode entrar no "Otimizar agora" (Painel)
  so_com_confirmacao ... fica fora dos botões automáticos; o usuário aplica pela aba Ajustes, lendo o motivo
  nao_sugerir .......... fica fora dos botões automáticos (não faz diferença nesta máquina)
  bloquear ............. não aplica em lugar nenhum (incompatível ou potencialmente prejudicial)

Sem o analisador (pasta ou JSON ausente, contrato de outra versão), TUDO funciona como antes: o
analisador é um "olho" extra, nunca uma dependência que trava o app. Este módulo só LÊ o JSON; rodar o
analisador acontece em segundo plano (atualizar_em_segundo_plano) e ele também só lê o Windows.

Quando o analisador roda: UMA VEZ, na primeira vez que o otimizador abre neste PC, para conhecer a máquina.
Depois só de novo se uma checagem instantânea (registro + memória, sem PowerShell) mostrar que o PC mudou:
outro processador, outra placa-mãe ou outra quantidade de RAM — inclusive quando a pasta foi copiada de
outro computador. Roda com prioridade baixa, para não atrapalhar o que estiver aberto. Os botões de
otimizar esperam essa primeira análise terminar antes de decidir o que aplicar.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time

from core import contexto, logger

CONTRATO_MAIOR = 1
NOME_EXE = "HardwareAnalyzer.exe"
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000    # o PowerShell aberto pelo analisador herda a prioridade baixa
ESPERA_PRIMEIRA_ANALISE_S = 240

_lock = threading.Lock()
# Os testes definem OTIMIZADOR_PASTA_DADOS (também para o app aberto por eles): aí o analisador real é ignorado.
_estado = {"doc": None, "mtime": None, "arquivo": None, "rodando": False, "motivo": None,
           "inicio": None, "resultado": None,      # resultado da análise feita NESTA sessão: "ok" / "falhou"
           "desativado": bool(os.environ.get(contexto.VAR_PASTA_DADOS))}
_terminou = threading.Event()
_terminou.set()


# ------------------------------------------------------------------ onde está o analisador
def _candidatas() -> list[str]:
    app = contexto.PASTA_APP
    return [app,                                                    # exe levado junto do Otimizador.exe
            os.path.join(app, "Hardware Analyzer"),
            os.path.join(os.path.dirname(app), "Hardware Analyzer"),  # projetos lado a lado (Ferramentas\)
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Hardware Analyzer")]


def _embutido() -> str | None:
    """O Otimizador.exe leva o HardwareAnalyzer.exe dentro dele (pasta temporária do PyInstaller). Como essa
    pasta some ao fechar, ele é copiado uma vez para a pasta de dados (data\\Hardware Analyzer), onde o
    perfil deste PC fica guardado. Só recopia se o exe embutido for outro (versão nova do otimizador)."""
    origem = os.path.join(contexto.PASTA_RECURSOS, "hardware_analyzer", NOME_EXE)
    if not os.path.isfile(origem):
        return None
    destino_pasta = os.path.join(contexto.pasta_dados(), "Hardware Analyzer")
    destino = os.path.join(destino_pasta, NOME_EXE)
    try:
        if not os.path.isfile(destino) or os.path.getsize(destino) != os.path.getsize(origem):
            import shutil
            os.makedirs(destino_pasta, exist_ok=True)
            shutil.copyfile(origem, destino + ".tmp")
            os.replace(destino + ".tmp", destino)
            logger.info("Hardware Analyzer", "analisador embutido preparado na pasta de dados")
    except OSError as e:
        logger.info("Hardware Analyzer", f"não foi possível preparar o analisador embutido: {e}")
        return None
    return destino_pasta


def pasta() -> str | None:
    """Um analisador levado junto (ao lado do exe, projeto irmão, Arquivos de Programas) tem preferência;
    sem nenhum, usa o que vem dentro do Otimizador.exe."""
    for p in _candidatas():
        if os.path.isfile(os.path.join(p, NOME_EXE)) or os.path.isfile(os.path.join(p, "analisar.py")):
            return os.path.abspath(p)
    if _estado["desativado"]:
        return None
    return _embutido()


def _arquivo() -> str | None:
    p = pasta()
    return os.path.join(p, "saida", "perfil_hardware.json") if p else None


# ------------------------------------------------------------------ leitura
def carregar() -> dict | None:
    """Documento do analisador (relido se o arquivo mudou) ou None."""
    with _lock:
        if _estado["desativado"]:
            return _estado["doc"]
        arq = _arquivo()
        if not arq or not os.path.isfile(arq):
            _estado.update(doc=None, mtime=None, arquivo=None)
            return None
        mt = os.path.getmtime(arq)
        if _estado["doc"] is not None and _estado["mtime"] == mt and _estado["arquivo"] == arq:
            return _estado["doc"]
        try:
            with open(arq, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.info("Hardware Analyzer", f"JSON ilegível, ignorado: {e}")
            return None
        maior = str((doc.get("contrato") or {}).get("versao", "0")).split(".")[0]
        if not maior.isdigit() or int(maior) != CONTRATO_MAIOR:
            logger.info("Hardware Analyzer", f"contrato {maior} não suportado (esperado {CONTRATO_MAIOR}); ignorado")
            return None
        _estado.update(doc=doc, mtime=mt, arquivo=arq)
        return doc


def disponivel() -> bool:
    return carregar() is not None


def decisao(id_ajuste: str) -> dict | None:
    """Avaliação do analisador para um ajuste, ou None (sem analisador / sem regra para ele)."""
    doc = carregar()
    if not doc:
        return None
    for c in doc.get("compatibilidade", []) or []:
        if c.get("otimizacao") == id_ajuste:
            return c
    return None


def politica(id_ajuste: str) -> str | None:
    d = decisao(id_ajuste)
    return d.get("politica") if d else None


def bloqueio(id_ajuste: str) -> str | None:
    """Texto do motivo se o analisador BLOQUEIA o ajuste nesta máquina; None se pode."""
    d = decisao(id_ajuste)
    if d and d.get("politica") == "bloquear":
        return f"Bloqueado pelo Hardware Analyzer ({_rotulo(d.get('status'))}): {d.get('justificativa', '')}"
    return None


def processo_protegido(nome_exe: str) -> str | None:
    """Motivo se o processo nunca pode ser fechado nesta máquina; None se pode."""
    from core import protegidos
    if protegidos.processo_protegido(nome_exe):          # marcado por você ("Proteger um programa")
        return "protegido por você"
    doc = carregar()
    if not doc or not nome_exe:
        return None
    alvo = nome_exe.strip().lower()
    if not alvo.endswith(".exe"):
        alvo += ".exe"
    for p in (doc.get("protecoes") or {}).get("processos_nunca_fechar", []) or []:
        if str(p.get("processo", "")).lower() == alvo:
            return p.get("motivo") or "protegido pelo Hardware Analyzer"
    return None


def servico_protegido(nome: str) -> str | None:
    doc = carregar()
    if not doc or not nome:
        return None
    alvo = nome.strip().lower()
    for s in (doc.get("protecoes") or {}).get("servicos_nunca_desativar", []) or []:
        if str(s.get("servico", "")).lower() == alvo:
            return s.get("motivo") or "protegido pelo Hardware Analyzer"
    return None


def modo_pdv() -> bool:
    doc = carregar()
    return bool(doc and (doc.get("protecoes") or {}).get("modo_pdv_ativo"))


# ------------------------------------------------------------------ tipo do PC marcado pelo usuário
TIPOS_MANUAIS = {"desktop": "Computador de mesa (desktop)", "notebook": "Notebook", "mini_pc": "Mini PC",
                 "all_in_one": "All-in-one (tudo em um)", "workstation": "Workstation"}


def _arquivo_config() -> str | None:
    p = None if _estado["desativado"] else pasta()
    return os.path.join(p, "config", "uso_trabalho.json") if p else None


def _ler_config() -> dict:
    if _estado["desativado"]:
        return dict(_estado.get("config_teste") or {})
    arq = _arquivo_config()
    try:
        with open(arq, encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def ler_manual() -> dict:
    """O que o usuário marcou: tipo (None = detectar sozinho) e caixa (True/False, None = detectar sozinho)."""
    cfg = _ler_config()
    tipo = cfg.get("tipo_aparelho")
    caixa = cfg.get("maquina_de_caixa")
    return {"tipo": tipo if tipo in TIPOS_MANUAIS else None,
            "caixa": caixa if isinstance(caixa, bool) else None}


def definir_manual(tipo: str | None, caixa: bool | None) -> bool:
    """Grava a escolha no config do analisador (só esses dois campos; o resto fica como está) e analisa o
    PC de novo para a escolha valer. Nada no Windows muda: é só o arquivo de configuração do analisador."""
    tipo = tipo if tipo in TIPOS_MANUAIS else None
    caixa = caixa if isinstance(caixa, bool) else None
    if _estado["desativado"]:
        _estado["config_teste"] = {**(_estado.get("config_teste") or {}), "tipo_aparelho": tipo,
                                   "maquina_de_caixa": caixa}
        return True
    arq = _arquivo_config()
    if not arq:
        return False
    cfg = _ler_config()
    cfg["tipo_aparelho"] = tipo
    cfg["maquina_de_caixa"] = caixa
    try:
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        tmp = arq + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, arq)
    except OSError as e:
        logger.info("Hardware Analyzer", f"não foi possível gravar o tipo do PC: {e}")
        return False
    logger.info("Hardware Analyzer", f"tipo do PC marcado: tipo={tipo or 'automático'}, "
                                     f"caixa={'automático' if caixa is None else ('sim' if caixa else 'não')}")
    atualizar_em_segundo_plano(forcar=True)
    return True


def resumo() -> dict:
    """Para a interface: o que o analisador concluiu sobre este PC."""
    doc = carregar()
    manual = ler_manual()
    if not doc:
        return {"disponivel": False, "encontrado": pasta() is not None, "manual": manual, **_ao_vivo()}
    disp, des, perf = doc.get("dispositivo") or {}, doc.get("desempenho") or {}, doc.get("perfil") or {}
    prot = doc.get("protecoes") or {}
    det = disp.get("detectado") or {}
    sit_pdv = ((doc.get("uso") or {}).get("pdv") or {}).get("situacao")
    return {"disponivel": True, "encontrado": True, **_ao_vivo(), "gerado_em": doc.get("gerado_em"),
            "manual": manual, "tipo": disp.get("tipo"), "tipo_manual": bool(disp.get("manual")),
            "aparelho_detectado": det.get("rotulo"),
            "caixa_manual": sit_pdv in ("declarado", "descartado_pelo_usuario"),
            "aparelho": disp.get("rotulo"), "confianca": disp.get("confianca_rotulo"),
            "classe": des.get("classe_rotulo"), "perfil": perf.get("nome"), "modo_pdv": modo_pdv(),
            "hardware_mudou": doc.get("hardware_mudou"),
            "gargalos": [g.get("titulo") for g in des.get("gargalos", []) if g.get("gravidade") == "critico"],
            "protegidos": [{"nome": p.get("processo"), "motivo": p.get("motivo")}
                           for p in prot.get("processos_nunca_fechar", []) or [] if p.get("processo")],
            "servicos_protegidos": len(prot.get("servicos_nunca_desativar", []) or [])}


def _ao_vivo() -> dict:
    ini = _estado["inicio"]
    return {"rodando": _estado["rodando"], "motivo": _estado["motivo"], "resultado": _estado["resultado"],
            "segundos": int(time.time() - ini) if ini and _estado["rodando"] else 0,
            "desativado": _estado["desativado"]}


_ROTULOS = {"compativel": "compatível", "compativel_com_ressalvas": "compatível com ressalvas",
            "desnecessaria": "desnecessário nesta máquina", "incompativel": "incompatível",
            "potencialmente_prejudicial": "potencialmente prejudicial", "indeterminada": "indeterminado"}


def _rotulo(status: str | None) -> str:
    return _ROTULOS.get(status or "", status or "?")


# ------------------------------------------------------------------ quando analisar
def _norm(txt) -> str:
    return " ".join(str(txt or "").split()).lower()


def impressao_rapida() -> dict:
    """Identidade do PC em milissegundos (registro + GlobalMemoryStatusEx, sem PowerShell)."""
    import ctypes
    import winreg
    r = {"cpu": None, "placa": None, "ram_gb": None}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            r["cpu"] = _norm(winreg.QueryValueEx(k, "ProcessorNameString")[0])
    except OSError:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as k:
            r["placa"] = _norm(winreg.QueryValueEx(k, "BaseBoardProduct")[0])
    except OSError:
        pass

    class _M(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + \
                   [(n, ctypes.c_ulonglong) for n in ("tf", "af", "tp", "ap", "tv", "av", "ae")]
    m = _M()
    m.dwLength = ctypes.sizeof(m)
    try:
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            r["ram_gb"] = round(m.tf / 1024 ** 3, 1)
    except (OSError, AttributeError):
        pass
    return r


def pc_mudou(doc: dict, agora: dict | None = None) -> str | None:
    """Compara o perfil salvo com a identidade instantânea. Devolve o que mudou, ou None.
    Campo que não pôde ser lido (None) nunca conta como mudança."""
    agora = agora or impressao_rapida()
    agora = {k: (_norm(v) if isinstance(v, str) else v) for k, v in agora.items()}
    inv = doc.get("inventario") or {}
    cpu_salvo = _norm(inv.get("cpu"))
    if agora.get("cpu") and cpu_salvo and agora["cpu"] != cpu_salvo:
        return f"processador diferente ({inv.get('cpu')} → {agora['cpu']})"
    placa_salva = _norm(inv.get("placa"))
    if agora.get("placa") and placa_salva and agora["placa"] not in placa_salva:
        return f"placa-mãe diferente ({inv.get('placa')} → {agora['placa']})"
    ram_salva = (((doc.get("componentes") or {}).get("memoria") or {}).get("dados") or {}).get("total_gb")
    if agora.get("ram_gb") and ram_salva and abs(agora["ram_gb"] - ram_salva) > 0.6:
        return f"memória diferente ({ram_salva} GB → {agora['ram_gb']} GB)"
    return None


def precisa_atualizar() -> str | None:
    """'primeira vez neste PC', o que mudou no hardware, ou None (o perfil salvo ainda vale)."""
    if not pasta():
        return None
    doc = carregar()
    if doc is None:
        return "primeira vez neste PC"
    return pc_mudou(doc)


# ------------------------------------------------------------------ rodar o analisador
def analisar_agora(timeout: int = 300) -> bool:
    """Roda o analisador (ele só LÊ o Windows) com prioridade baixa e espera. True se o JSON foi gerado."""
    p = None if _estado["desativado"] else pasta()
    if not p:
        if _estado["rodando"]:             # chamado pela thread: não deixar os botões esperando à toa
            _estado.update(rodando=False, inicio=None, resultado="falhou")
            _terminou.set()
        return False
    exe = os.path.join(p, NOME_EXE)
    if os.path.isfile(exe):
        cmd = [exe, "--json"]
    else:
        import sys
        py = sys.executable if not getattr(sys, "frozen", False) else "python"
        cmd = [py, os.path.join(p, "analisar.py"), "--json"]
    _estado["rodando"] = True
    _estado["inicio"] = _estado["inicio"] or time.time()
    _terminou.clear()
    ok = False
    try:
        subprocess.run(cmd, cwd=p, capture_output=True, timeout=timeout,
                       creationflags=CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS)
    except (OSError, subprocess.TimeoutExpired) as e:
        logger.info("Hardware Analyzer", f"não foi possível rodar: {e}")
        return False
    else:
        ok = carregar() is not None
    finally:
        _estado["resultado"] = "ok" if ok else "falhou"
        _estado["inicio"] = None
        _estado["rodando"] = False
        _terminou.set()
    logger.info("Hardware Analyzer", "perfil deste PC pronto" if ok else "rodou, mas não gerou um perfil válido")
    return ok


def atualizar_em_segundo_plano(forcar: bool = False) -> None:
    """Na abertura do app: analisa só na primeira vez neste PC ou se o hardware mudou (checagem instantânea)."""
    if _estado["desativado"] or _estado["rodando"]:
        return
    motivo = "pedido pelo usuário" if forcar else precisa_atualizar()
    if not motivo:
        return
    _estado["motivo"] = motivo
    logger.info("Hardware Analyzer", f"analisando este PC em segundo plano: {motivo}")
    _estado["rodando"] = True          # já conta como rodando: os botões de otimizar esperam desde agora
    _estado["inicio"] = time.time()
    _estado["resultado"] = None
    _terminou.clear()
    threading.Thread(target=analisar_agora, name="hardware-analyzer", daemon=True).start()


def aguardar_analise(timeout: float = ESPERA_PRIMEIRA_ANALISE_S) -> bool:
    """Se uma análise está em andamento, espera ela terminar (chamar FORA da thread da interface).
    True = não havia análise rodando ou ela terminou a tempo."""
    if not _estado["rodando"]:
        return True
    logger.info("Hardware Analyzer", "esperando a análise deste PC antes de otimizar")
    return _terminou.wait(timeout)


# ------------------------------------------------------------------ testes
def definir_para_teste(doc: dict | None) -> None:
    """Testes: usa este documento (ou nenhum) e nunca procura/roda o analisador real."""
    with _lock:
        _estado.update(doc=doc, mtime=None, arquivo=None, desativado=True, rodando=False, motivo=None,
                       inicio=None, resultado=None, config_teste={})
    _terminou.set()
