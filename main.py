import ctypes
import os
import sys
import threading
import time
import winreg

import pyautogui
import pystray
from PIL import Image, ImageDraw
from pystray import MenuItem as item

from cad_lock import (
    apply_security_policies,
    recover_pending_lock,
    release_security_policies,
)
from freeze_ui import FreezeUI
from input_freeze import (
    InputFreezer,
    combo_label,
    create_credential,
    normalize_combo,
    verify_password,
)
from settings_store import (
    delete_config_value,
    load_config,
    save_config,
)


# ============================================================
# WINDOWS IDLE API
# ============================================================

class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ('cbSize', ctypes.c_uint),
        ('dwTime', ctypes.c_uint)
    ]


def get_idle_seconds():

    last_input = LASTINPUTINFO()
    last_input.cbSize = ctypes.sizeof(last_input)

    ctypes.windll.user32.GetLastInputInfo(
        ctypes.byref(last_input)
    )

    millis = (
        ctypes.windll.kernel32.GetTickCount()
        - last_input.dwTime
    )

    return millis / 1000.0


# ============================================================
# INTERFACE DO SISTEMA
# ============================================================

def message_box(text, title="MouseKeeper", flags=0x40):

    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, flags)
    except Exception:
        print(text)


# ============================================================
# MOUSEKEEPER
# ============================================================

class MouseKeeper:

    def __init__(self):

        self.running = True
        self.enabled = True

        self.status = "Inicializando"

        self.config = load_config()

        # Desfaz politicas de uma execucao interrompida a forca
        recover_pending_lock()

        self.idle_time = int(self.config.get("idle_time", 60))
        self.move_interval = int(self.config.get("move_interval", 30))
        self.move_pixels = int(self.config.get("move_pixels", 1))

        self.emergency_combo = normalize_combo(
            self.config.get("emergency_combo")
        )

        self.frozen = False
        self.freezer = None

        self.icon = None

        try:
            self.ui = FreezeUI()
        except Exception as e:
            self.ui = None
            print(f"Interface de congelamento indisponivel: {e}")

    # ========================================================
    # CONFIGURACAO PERSISTENTE
    # ========================================================

    def _persist(self, **values):

        self.config.update(values)

        try:
            save_config(self.config)
        except OSError as e:
            self.status = f"Erro ao salvar: {e}"

    def _current_credential(self):

        # Relido do armazenamento para respeitar --reset-password externo
        data = load_config()

        if "password" in data:
            self.config["password"] = data["password"]
            return data["password"]

        self.config.pop("password", None)
        return None

    # ========================================================
    # STATUS
    # ========================================================

    def set_idle(self, seconds):

        self.idle_time = seconds
        self._persist(idle_time=seconds)

    def set_interval(self, seconds):

        self.move_interval = seconds
        self._persist(move_interval=seconds)

    def set_pixels(self, pixels):

        self.move_pixels = pixels
        self._persist(move_pixels=pixels)

    def toggle_enabled(self):

        self.enabled = not self.enabled

        if self.enabled:
            self.status = "Monitorando"
        else:
            self.status = "Pausado"

    def notify(self, message, title="MouseKeeper"):

        if not self.icon:
            return

        try:
            self.icon.notify(message, title)
        except Exception:
            pass

    # ========================================================
    # STARTUP WINDOWS
    # ========================================================

    def startup_enabled(self):

        try:

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run"
            )

            winreg.QueryValueEx(
                key,
                "MouseKeeper"
            )

            winreg.CloseKey(key)

            return True

        except:

            return False

    def add_to_startup(self):

        try:

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE
            )

            app_path = os.path.abspath(
                sys.executable
            )

            winreg.SetValueEx(
                key,
                "MouseKeeper",
                0,
                winreg.REG_SZ,
                app_path
            )

            winreg.CloseKey(key)

        except Exception as e:

            self.status = f"Erro Startup"

    def remove_from_startup(self):

        try:

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE
            )

            winreg.DeleteValue(
                key,
                "MouseKeeper"
            )

            winreg.CloseKey(key)

        except:
            pass

    def toggle_startup(self):

        if self.startup_enabled():

            self.remove_from_startup()

        else:

            self.add_to_startup()

    # ========================================================
    # ICONES
    # ========================================================

    def create_icon(self, color):

        img = Image.new(
            "RGB",
            (64, 64),
            "white"
        )

        draw = ImageDraw.Draw(img)

        draw.ellipse(
            (12, 12, 52, 52),
            fill=color
        )

        return img

    def update_icon(self):

        if not self.icon:
            return

        if self.frozen:

            self.icon.icon = self.create_icon(
                "blue"
            )

        elif not self.enabled:

            self.icon.icon = self.create_icon(
                "red"
            )

        elif "Movendo" in self.status:

            self.icon.icon = self.create_icon(
                "yellow"
            )

        else:

            self.icon.icon = self.create_icon(
                "green"
            )

    # ========================================================
    # MENU
    # ========================================================

    def create_menu(self):

        return pystray.Menu(

            item(
                lambda i: f"Status: {self.status}",
                None,
                enabled=False
            ),

            pystray.Menu.SEPARATOR,

            item(
                lambda i: (
                    ("✓ " if self.startup_enabled() else "")
                    + "Iniciar com Windows"
                ),
                lambda icon, it: self.toggle_startup()
            ),

            pystray.Menu.SEPARATOR,

            item(
                "Ativo",
                lambda icon, it: self.enable(),
                checked=lambda i: self.enabled,
                radio=True
            ),

            item(
                "Pausado",
                lambda icon, it: self.disable(),
                checked=lambda i: not self.enabled,
                radio=True
            ),

            pystray.Menu.SEPARATOR,

            item(
                "Inatividade",
                pystray.Menu(
                    item("15 seg.", lambda icon, it: self.set_idle(15),
                         checked=lambda i: self.idle_time == 15, radio=True),
                    item("30 seg.", lambda icon, it: self.set_idle(30),
                         checked=lambda i: self.idle_time == 30, radio=True),
                    item("1 minuto", lambda icon, it: self.set_idle(60),
                         checked=lambda i: self.idle_time == 60, radio=True),
                    item("2 minutos", lambda icon, it: self.set_idle(120),
                         checked=lambda i: self.idle_time == 120, radio=True)
                )
            ),

            item(
                "Intervalo Movimento",
                pystray.Menu(
                    item("30 segundos",
                         lambda icon, it: self.set_interval(30),
                         checked=lambda i: self.move_interval == 30,
                         radio=True),
                    item("1 minuto",
                         lambda icon, it: self.set_interval(60),
                         checked=lambda i: self.move_interval == 60,
                         radio=True),
                    item("2 minutos",
                         lambda icon, it: self.set_interval(120),
                         checked=lambda i: self.move_interval == 120,
                         radio=True),
                    item("5 minutos",
                         lambda icon, it: self.set_interval(300),
                         checked=lambda i: self.move_interval == 300,
                         radio=True)
                )
            ),

            item(
                "Distância Movimento",
                pystray.Menu(
                    item("1 pixel", lambda icon, it: self.set_pixels(1),
                         checked=lambda i: self.move_pixels == 1, radio=True),
                    item("50 pixels", lambda icon, it: self.set_pixels(50),
                         checked=lambda i: self.move_pixels == 50, radio=True),
                    item("100 pixels", lambda icon, it: self.set_pixels(100),
                         checked=lambda i: self.move_pixels == 100, radio=True),
                    item("200 pixels", lambda icon, it: self.set_pixels(200),
                         checked=lambda i: self.move_pixels == 200, radio=True)
                )
            ),

            pystray.Menu.SEPARATOR,

            item("Congelar interação", self.freeze),

            item(
                lambda i: (
                    "Tecla de emergência "
                    f"({combo_label(self.emergency_combo)})"
                ),
                self.configure_emergency
            ),

            item("Redefinir senha", self.reset_password),

            pystray.Menu.SEPARATOR,

            item("Sobre", self.about),

            pystray.Menu.SEPARATOR,

            item("Sair", self.exit)
        )

    # ========================================================
    # AÇÕES
    # ========================================================

    def enable(self):

        self.enabled = True

    def disable(self):

        self.enabled = False

    def exit(self, icon, menu_item):

        if self.freezer is not None:
            self.freezer.stop()
            self.freezer = None
            self.frozen = False

        try:
            release_security_policies()
        except OSError:
            pass

        self.running = False

        icon.stop()

    def about(self, icon, menu_item):

        self.notify(
            "MouseKeeper v1.5\n\n"
            "Desenvolvido por:\n"
            "Samuel Henrique Pereira Mota\n\n"
            "© 2026",
            "Sobre"
        )

    # ========================================================
    # CONGELAMENTO
    # ========================================================

    def freeze(self, icon=None, menu_item=None):

        if self.frozen:
            return

        if self.ui is None:
            self.notify(
                "Interface indisponível. Congelamento não iniciado."
            )
            return

        credential = self._current_credential()

        if credential is not None:

            senha = self.ui.ask_password(
                "MouseKeeper - Congelar",
                "Confirme a senha para congelar a interação:"
            )

            if senha is None:
                return

            if not verify_password(senha, credential):
                self.notify("Senha incorreta. Congelamento cancelado.")
                return

        else:

            senha = self.ui.ask_password(
                "MouseKeeper - Definir senha",
                "Defina a senha de desbloqueio:",
                confirm=True
            )

            if not senha:
                return

            credential = create_credential(senha)
            self._persist(password=credential)

        freezer = InputFreezer(
            credential,
            emergency_combo=self.emergency_combo,
            on_mask=lambda n: self.ui.set_progress(n),
            on_unlock=self._on_unlock,
            on_error=lambda: self.ui.set_progress(
                0, "Senha incorreta. Tente novamente."
            ),
        )

        self.freezer = freezer
        self.frozen = True
        self.status = "Congelado"

        self.ui.show_overlay(
            "Segure "
            f"{combo_label(self.emergency_combo)} "
            "por 5 segundos para liberar"
        )

        try:
            freezer.start()
        except Exception as e:
            self.frozen = False
            self.freezer = None
            self.status = f"Erro ao congelar: {e}"
            self.ui.hide_overlay()
            self.notify(f"Não foi possível congelar: {e}")
            return

        # Somente depois que o bloqueio de entrada funcionou
        try:
            apply_security_policies()
        except OSError as e:
            self.notify(
                "Congelado, mas a tela de seguranca nao foi "
                f"restringida: {e}"
            )

    def _on_unlock(self, reason):

        self.frozen = False
        self.freezer = None

        try:
            release_security_policies()
        except OSError:
            pass

        if self.ui is not None:
            self.ui.hide_overlay()

        if reason == "master":

            # Combinacao mestre: libera e volta ao primeiro acesso,
            # exigindo uma nova senha no proximo congelamento.
            self.config.pop("password", None)
            self._persist()
            self.status = "Monitorando"
            self.notify(
                "Interacao liberada.\n"
                "Nova senha sera pedida no proximo congelamento."
            )
            return

        if reason == "emergencia":

            self.status = "Emergencia liberada"
            self.notify("Interacao liberada pela tecla de emergencia.")

        else:

            self.status = "Monitorando"
            self.notify("Interacao liberada.")

    def configure_emergency(self, icon=None, menu_item=None):

        if self.frozen:
            return

        if self.ui is None:
            return

        novo = self.ui.capture_combo(
            self.emergency_combo,
            "MouseKeeper - Tecla de emergencia"
        )

        if not novo:
            return

        self.emergency_combo = normalize_combo(novo)
        self._persist(emergency_combo=self.emergency_combo)

        self.notify(
            "Tecla de emergência: "
            f"{combo_label(self.emergency_combo)}"
        )

    def reset_password(self, icon=None, menu_item=None):

        if self.frozen:
            return

        if self.ui is None:
            return

        credential = self._current_credential()

        if credential is not None:

            atual = self.ui.ask_password(
                "MouseKeeper - Redefinir senha",
                "Senha atual:"
            )

            if atual is None:
                return

            if not verify_password(atual, credential):
                self.notify("Senha atual incorreta.")
                return

        nova = self.ui.ask_password(
            "MouseKeeper - Redefinir senha",
            "Nova senha:",
            confirm=True
        )

        if not nova:
            return

        self._persist(password=create_credential(nova))
        self.notify("Senha redefinida com sucesso.")

    # ========================================================
    # MOVIMENTO
    # ========================================================

    def move_mouse(self):

        x, y = pyautogui.position()

        pyautogui.moveTo(
            x + self.move_pixels,
            y,
            duration=1
        )

        pyautogui.moveTo(
            x,
            y,
            duration=1
        )

        pyautogui.keyDown('shift')
        pyautogui.keyUp('shift')

    # ========================================================
    # MONITOR
    # ========================================================

    def monitor(self):

        last_move = 0

        while self.running:

            if not self.enabled:

                self.status = "Pausado"

                time.sleep(1)
                continue

            if self.frozen:

                time.sleep(1)
                continue

            idle = get_idle_seconds()

            if idle >= self.idle_time:

                elapsed = (
                    time.time()
                    - last_move
                )

                if elapsed >= self.move_interval:

                    self.status = "Movendo mouse"

                    try:

                        self.move_mouse()
                        last_move = time.time()

                    except Exception as e:

                        self.status = (
                            f"Erro: {e}"
                        )

                else:

                    self.status = (
                        f"Inativo ({int(idle)}s)"
                    )

            else:

                self.status = (
                    f"Monitorando ({int(idle)}s)"
                )

            time.sleep(1)

    # ========================================================
    # INTERFACE
    # ========================================================

    def refresh_ui(self):

        while self.running:

            if self.icon:

                try:
                    self.icon.title = (
                        f"MouseKeeper - "
                        f"{self.status}"
                    )
                    self.update_icon()
                    self.icon.update_menu()

                except:
                    pass

            time.sleep(1)

    # ========================================================
    # START
    # ========================================================

    def run(self):

        threading.Thread(
            target=self.monitor,
            daemon=True
        ).start()

        threading.Thread(
            target=self.refresh_ui,
            daemon=True
        ).start()

        self.icon = pystray.Icon(
            "MouseKeeper",
            self.create_icon("green"),
            "MouseKeeper",
            self.create_menu()
        )

        self.icon.run()


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    if "--reset-password" in sys.argv:

        try:
            delete_config_value("password")
            message_box(
                "Senha removida do registro do Windows.\n"
                "A proxima vez que congelar, uma nova senha sera pedida."
            )
        except OSError as e:
            message_box(
                f"Erro ao acessar o registro:\n{e}",
                flags=0x10
            )

        sys.exit(0)

    keeper = MouseKeeper()
    keeper.run()