"""Persistencia de configuracao do MouseKeeper no registro do Windows.

Substitui o antigo config.json: nada e gravado no diretorio do executavel.
"""

import json
import os
import sys

import winreg

REG_ROOT = winreg.HKEY_CURRENT_USER
REG_PATH = r"Software\MouseKeeper"
REG_VALUE = "settings"

DEFAULT_CONFIG = {
    "idle_time": 60,
    "move_interval": 30,
    "move_pixels": 1,
    "emergency_combo": ["esc"],
}


def _read_registry():

    try:
        key = winreg.OpenKey(REG_ROOT, REG_PATH, 0, winreg.KEY_READ)
    except OSError:
        return None

    try:
        raw, _ = winreg.QueryValueEx(key, REG_VALUE)
    except OSError:
        return None
    finally:
        winreg.CloseKey(key)

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None

    return data if isinstance(data, dict) else None


def _write_registry(data):

    key = winreg.CreateKeyEx(REG_ROOT, REG_PATH, 0, winreg.KEY_WRITE)

    try:
        winreg.SetValueEx(
            key, REG_VALUE, 0, winreg.REG_SZ, json.dumps(data)
        )
    finally:
        winreg.CloseKey(key)


def legacy_config_path():

    # Usado apenas para importar o config.json antigo, uma unica vez
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))

    return os.path.join(base, "config.json")


def _migrate_legacy_file():

    path = legacy_config_path()

    if not os.path.exists(path):
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    try:
        _write_registry(data)
    except OSError:
        pass

    return data


def load_config():

    data = _read_registry()

    if data is None:
        data = _migrate_legacy_file() or {}

    config = dict(DEFAULT_CONFIG)
    config.update(
        {k: v for k, v in data.items() if v is not None}
    )

    return config


def save_config(data):

    _write_registry(data)


def delete_config_value(name):

    """Remove uma chave da configuracao (ex: password)."""

    data = _read_registry()

    if not data or name not in data:
        return

    data.pop(name, None)
    _write_registry(data)