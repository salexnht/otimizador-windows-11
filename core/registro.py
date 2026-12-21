"""Leitura e escrita no registro (sempre na visão de 64 bits)."""

import winreg

HIVES = {
    "HKLM": winreg.HKEY_LOCAL_MACHINE,
    "HKCU": winreg.HKEY_CURRENT_USER,
    "HKCR": winreg.HKEY_CLASSES_ROOT,
    "HKU": winreg.HKEY_USERS,
}

NOMES_TIPO = {
    winreg.REG_DWORD: "REG_DWORD",
    winreg.REG_QWORD: "REG_QWORD",
    winreg.REG_SZ: "REG_SZ",
    winreg.REG_EXPAND_SZ: "REG_EXPAND_SZ",
    winreg.REG_MULTI_SZ: "REG_MULTI_SZ",
    winreg.REG_BINARY: "REG_BINARY",
}

_VISAO = winreg.KEY_WOW64_64KEY


def caminho_completo(hive: str, caminho: str, nome: str = "") -> str:
    base = f"{hive}\\{caminho}"
    return f"{base}\\{nome}" if nome else base


def _para_json(valor, tipo):
    if tipo == winreg.REG_BINARY and isinstance(valor, (bytes, bytearray)):
        return bytes(valor).hex()
    return valor


def _de_json(valor, tipo):
    if tipo == winreg.REG_BINARY and isinstance(valor, str):
        return bytes.fromhex(valor)
    return valor


def ler(hive: str, caminho: str, nome: str) -> dict:
    """{"existe": bool, "tipo": int|None, "valor": ...} — formato serializável em JSON."""
    try:
        with winreg.OpenKey(HIVES[hive], caminho, 0, winreg.KEY_READ | _VISAO) as k:
            valor, tipo = winreg.QueryValueEx(k, nome)
            return {"existe": True, "tipo": tipo, "valor": _para_json(valor, tipo)}
    except FileNotFoundError:
        return {"existe": False, "tipo": None, "valor": None}


def escrever(hive: str, caminho: str, nome: str, tipo: int, valor) -> None:
    with winreg.CreateKeyEx(HIVES[hive], caminho, 0, winreg.KEY_SET_VALUE | _VISAO) as k:
        winreg.SetValueEx(k, nome, 0, tipo, _de_json(valor, tipo))


def apagar_valor(hive: str, caminho: str, nome: str) -> None:
    """Remove o valor; não faz nada se a chave ou o valor não existirem."""
    try:
        with winreg.OpenKey(HIVES[hive], caminho, 0, winreg.KEY_SET_VALUE | _VISAO) as k:
            winreg.DeleteValue(k, nome)
    except FileNotFoundError:
        pass


def listar_valores(hive: str, caminho: str) -> list[tuple[str, object, int]]:
    """[(nome, valor, tipo)] de uma chave; lista vazia se a chave não existir."""
    saida = []
    try:
        with winreg.OpenKey(HIVES[hive], caminho, 0, winreg.KEY_READ | _VISAO) as k:
            i = 0
            while True:
                try:
                    nome, valor, tipo = winreg.EnumValue(k, i)
                except OSError:
                    break
                saida.append((nome, valor, tipo))
                i += 1
    except FileNotFoundError:
        pass
    return saida


def chave_existe(hive: str, caminho: str) -> bool:
    try:
        with winreg.OpenKey(HIVES[hive], caminho, 0, winreg.KEY_READ | _VISAO):
            return True
    except FileNotFoundError:
        return False
