"""Reducao das saidas da tela de seguranca durante o congelamento.

FATO: Ctrl+Alt+Del (Secure Attention Sequence) nao pode ser interceptado
por um processo de usuario. Este modulo nao bloqueia a combinacao; ele
reduz o que a tela de seguranca oferece, aplicando politicas por usuario
em HKCU:

- DisableTaskMgr: remove o Gerenciador de Tarefas, o unico caminho
  pratico para encerrar o MouseKeeper.
- NoLogoff: remove a opcao "Sair", que encerraria a sessao e mataria
  o processo.
- HideFastUserSwitching: remove "Trocar usuario", que permitiria a outra
  sessao encerrar o processo.

A opcao "Desligar" e mantida de proposito: reiniciar sempre resolve o
estado e exige acesso fisico.

Cada valor tem seu proprio tipo de registro (SZ ou DWORD). O estado
original e salvo antes da alteracao e restaurado no desbloqueio. Se o
processo morrer no meio, recover_pending_lock() desfaz tudo no proximo
inicio.
"""

import json
import winreg

REG_ROOT = winreg.HKEY_CURRENT_USER
POLICY_KEY = r"Software\Microsoft\Windows\CurrentVersion\Policies\System"
STATE_KEY = r"Software\MouseKeeper"
STATE_VALUE = "_security_backup"

# nome: (tipo de registro, valor a aplicar)
LOCKED_VALUES = {
    "DisableTaskMgr": (winreg.REG_SZ, "1"),
    "NoLogoff": (winreg.REG_SZ, "1"),
    "HideFastUserSwitching": (winreg.REG_DWORD, 1),
}


# ============================================================
# ACESSO AO REGISTRO
# ============================================================

def _read_value(name):

    try:
        key = winreg.OpenKey(REG_ROOT, POLICY_KEY, 0, winreg.KEY_READ)
    except OSError:
        return None

    try:
        value, vtype = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    finally:
        winreg.CloseKey(key)

    return {"value": value, "type": int(vtype)}


def _write_value(name, value, vtype):

    key = winreg.CreateKeyEx(REG_ROOT, POLICY_KEY, 0, winreg.KEY_WRITE)

    try:
        winreg.SetValueEx(key, name, 0, vtype, value)
    finally:
        winreg.CloseKey(key)


def _delete_value(name):

    try:
        key = winreg.OpenKey(REG_ROOT, POLICY_KEY, 0, winreg.KEY_SET_VALUE)
    except OSError:
        return

    try:
        winreg.DeleteValue(key, name)
    except OSError:
        pass
    finally:
        winreg.CloseKey(key)


def _read_backup():

    try:
        key = winreg.OpenKey(REG_ROOT, STATE_KEY, 0, winreg.KEY_READ)
    except OSError:
        return None

    try:
        raw, _ = winreg.QueryValueEx(key, STATE_VALUE)
    except OSError:
        return None
    finally:
        winreg.CloseKey(key)

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None

    return data if isinstance(data, dict) else None


def _write_backup(data):

    key = winreg.CreateKeyEx(REG_ROOT, STATE_KEY, 0, winreg.KEY_WRITE)

    try:
        winreg.SetValueEx(
            key, STATE_VALUE, 0, winreg.REG_SZ, json.dumps(data)
        )
    finally:
        winreg.CloseKey(key)


def _delete_backup():

    try:
        key = winreg.OpenKey(REG_ROOT, STATE_KEY, 0, winreg.KEY_SET_VALUE)
    except OSError:
        return

    try:
        winreg.DeleteValue(key, STATE_VALUE)
    except OSError:
        pass
    finally:
        winreg.CloseKey(key)


# ============================================================
# API
# ============================================================

def apply_security_policies():

    """Aplica as politicas. Retorna True se aplicou agora.

    Se ja existir um backup pendente, nao sobrescreve: significa que um
    congelamento anterior nao foi desfeito e o estado atual ja esta
    alterado.
    """

    if _read_backup() is not None:
        return False

    backup = {name: _read_value(name) for name in LOCKED_VALUES}
    _write_backup(backup)

    try:
        for name, (vtype, value) in LOCKED_VALUES.items():
            _write_value(name, value, vtype)
    except OSError:
        release_security_policies()
        raise

    return True


def release_security_policies():

    """Restaura o estado original. Retorna True se havia o que restaurar."""

    backup = _read_backup()

    if backup is None:
        return False

    for name, (default_type, _ignore) in LOCKED_VALUES.items():

        entry = backup.get(name)

        if not isinstance(entry, dict) or entry.get("value") is None:
            _delete_value(name)
            continue

        try:
            vtype = int(entry.get("type", default_type))
            _write_value(name, entry["value"], vtype)
        except (OSError, TypeError, ValueError):
            _delete_value(name)

    _delete_backup()
    return True


def recover_pending_lock():

    """Chamado no inicio: desfaz um congelamento interrompido a forca."""

    try:
        return release_security_policies()
    except OSError:
        return False