"""Congelamento de interacao do MouseKeeper.

Bloqueia mouse e teclado em todo o sistema usando hooks de baixo nivel
(pynput). A senha de desbloqueio e digitada com a entrada suprimida e
validada dentro do proprio callback.
"""

import hashlib
import hmac
import secrets
import threading
import time

from pynput import keyboard, mouse

PBKDF2_ROUNDS = 200_000
MAX_BUFFER = 64

# Combinacao mestre. Fixa no codigo, sem entrada em menu, dialogo,
# notificacao ou documentacao. Segure as tres teclas por 3 segundos.
MASTER_COMBO = frozenset({"ctrl", "alt", "shift"})
MASTER_HOLD_SECONDS = 3.0

DEFAULT_EMERGENCY_COMBO = ["esc"]
EMERGENCY_HOLD_SECONDS = 5.0
MAX_COMBO_KEYS = 2

MODIFIER_TOKENS = frozenset({"ctrl", "alt", "shift", "win"})

_MODIFIER_MAP = {
    keyboard.Key.ctrl: "ctrl",
    keyboard.Key.ctrl_l: "ctrl",
    keyboard.Key.ctrl_r: "ctrl",
    keyboard.Key.alt: "alt",
    keyboard.Key.alt_l: "alt",
    keyboard.Key.alt_r: "alt",
    keyboard.Key.alt_gr: "alt",
    keyboard.Key.shift: "shift",
    keyboard.Key.shift_l: "shift",
    keyboard.Key.shift_r: "shift",
    keyboard.Key.cmd: "win",
    keyboard.Key.cmd_l: "win",
    keyboard.Key.cmd_r: "win",
}

DISPLAY_NAMES = {
    "ctrl": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
    "win": "Win",
    "esc": "Esc",
    "enter": "Enter",
    "space": "Espaco",
    "tab": "Tab",
    "backspace": "Backspace",
    "insert": "Insert",
    "delete": "Delete",
    "home": "Home",
    "end": "End",
    "page_up": "PgUp",
    "page_down": "PgDn",
}


def key_token(key):
    """Converte uma tecla do pynput em um token normalizado."""

    if key in _MODIFIER_MAP:
        return _MODIFIER_MAP[key]

    char = getattr(key, "char", None)

    if char:
        if char == " ":
            return "space"
        if char.isprintable():
            return char.lower()

    name = getattr(key, "name", None)

    if isinstance(name, str) and name:
        return name.lower()

    return None


def combo_label(combo):
    return " + ".join(
        DISPLAY_NAMES.get(token, token.upper())
        for token in combo
    )


def normalize_combo(combo):
    """Valida a combinacao definida pelo usuario: 1 ou 2 teclas."""

    if not isinstance(combo, (list, tuple)):
        return list(DEFAULT_EMERGENCY_COMBO)

    tokens = []

    for token in combo:
        if not isinstance(token, str):
            continue
        token = token.strip().lower()
        if not token or token in tokens:
            continue
        tokens.append(token)
        if len(tokens) >= MAX_COMBO_KEYS:
            break

    return tokens or list(DEFAULT_EMERGENCY_COMBO)


def hash_password(password, salt, rounds=PBKDF2_ROUNDS):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, rounds
    )


def create_credential(password):
    salt = secrets.token_bytes(16)
    return {
        "salt": salt.hex(),
        "hash": hash_password(password, salt).hex(),
        "rounds": PBKDF2_ROUNDS,
    }


def verify_password(password, credential):
    try:
        salt = bytes.fromhex(credential["salt"])
        expected = bytes.fromhex(credential["hash"])
        rounds = int(credential.get("rounds", PBKDF2_ROUNDS))
    except (KeyError, TypeError, ValueError):
        return False
    return hmac.compare_digest(
        hash_password(password, salt, rounds), expected
    )


class InputFreezer:

    def __init__(self, credential, emergency_combo=None, on_mask=None,
                 on_unlock=None, on_error=None):
        self._credential = credential
        self._emergency_combo = normalize_combo(emergency_combo)
        self._on_mask = on_mask
        self._on_unlock = on_unlock
        self._on_error = on_error
        self._lock = threading.Lock()
        self._active = False
        self._buffer = ""
        self._held = set()
        self._combo_timers = {}
        self._targets = {}
        self._kb = None
        self._ms = None

    @property
    def active(self):
        with self._lock:
            return self._active

    def update_credential(self, credential):
        self._credential = credential

    def update_emergency_combo(self, combo):
        self._emergency_combo = normalize_combo(combo)
        with self._lock:
            self._targets["emergencia"] = frozenset(self._emergency_combo)

    # ---------------- CICLO DE VIDA ----------------

    def start(self):
        with self._lock:
            if self._active:
                return
            self._active = True
            self._buffer = ""
            self._held = set()
            self._combo_timers = {}
            self._targets = {
                "master": MASTER_COMBO,
                "emergencia": frozenset(self._emergency_combo),
            }

        try:
            self._kb = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
                suppress=True,
            )
            self._ms = mouse.Listener(suppress=True)
            self._kb.start()
            self._ms.start()
        except Exception:
            self._release()
            raise

        threading.Thread(
            target=self._watch_combos, daemon=True
        ).start()

    def stop(self):
        self._release()

    def _release(self):
        with self._lock:
            self._active = False
            self._buffer = ""
            self._held = set()
            self._combo_timers = {}
            self._targets = {}

        for listener in (self._kb, self._ms):
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass

        self._kb = None
        self._ms = None

    def _do_unlock(self, reason):
        if not self.active:
            return
        self._release()
        self._safe(self._on_unlock, reason)

    # ---------------- COMBINACOES ----------------

    def _evaluate_locked(self):
        """Compara o conjunto de teclas pressionadas com os alvos.

        Deve ser chamado com self._lock adquirido. Retorna True quando
        alguma combinacao esta completa neste instante.
        """

        active = frozenset(self._held)
        now = time.monotonic()
        matched = False

        for name, target in self._targets.items():
            if target and active == target:
                self._combo_timers.setdefault(name, now)
                matched = True
            else:
                self._combo_timers.pop(name, None)

        return matched

    def _watch_combos(self):

        while self.active:

            hit = None
            now = time.monotonic()

            with self._lock:
                for name, started in list(self._combo_timers.items()):
                    limite = (
                        MASTER_HOLD_SECONDS
                        if name == "master"
                        else EMERGENCY_HOLD_SECONDS
                    )
                    if (now - started) >= limite:
                        hit = name
                        break

            if hit is not None:
                self._do_unlock(hit)
                return

            time.sleep(0.1)

    # ---------------- HOOKS ----------------

    def _on_press(self, key):
        try:
            token = key_token(key)

            if token is None:
                return

            char = getattr(key, "char", None)

            with self._lock:
                self._held.add(token)
                combo_ativo = self._evaluate_locked()

                if combo_ativo:
                    return

                if token == "backspace":
                    self._buffer = self._buffer[:-1]
                    self._safe(self._on_mask, len(self._buffer))
                    return

                if token == "enter":
                    attempt = self._buffer
                    self._buffer = ""
                    self._safe(self._on_mask, 0)
                else:
                    attempt = None
                    if char and char.isprintable():
                        if len(self._buffer) < MAX_BUFFER:
                            self._buffer += char
                        self._safe(
                            self._on_mask, len(self._buffer)
                        )

            if attempt:
                # O KDF roda fora do hook: callback lento faz o Windows
                # remover o hook (LowLevelHooksTimeout).
                threading.Thread(
                    target=self._verify,
                    args=(attempt,),
                    daemon=True,
                ).start()

        except Exception:
            pass

    def _on_release(self, key):
        token = key_token(key)

        if token is None:
            return

        try:
            with self._lock:
                self._held.discard(token)
                self._evaluate_locked()
        except Exception:
            pass

    def _verify(self, attempt):
        if verify_password(attempt, self._credential):
            self._do_unlock("senha")
        else:
            self._safe(self._on_error)

    @staticmethod
    def _safe(callback, *args):
        if callback is None:
            return
        try:
            callback(*args)
        except Exception:
            pass