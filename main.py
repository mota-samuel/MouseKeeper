import ctypes
import threading
import time
import winreg
import os
import sys

import pyautogui
import pystray
from pystray import MenuItem as item
from PIL import Image, ImageDraw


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
# MOUSEKEEPER
# ============================================================

class MouseKeeper:

    def __init__(self):

        self.running = True
        self.enabled = True

        self.status = "Inicializando"

        self.idle_time = 30
        self.move_interval = 30
        self.move_pixels = 1

        self.icon = None

    # ========================================================
    # STATUS
    # ========================================================

    def set_idle(self, seconds):

        self.idle_time = seconds

    def set_interval(self, seconds):

        self.move_interval = seconds

    def set_pixels(self, pixels):

        self.move_pixels = pixels

    def toggle_enabled(self):

        self.enabled = not self.enabled

        if self.enabled:
            self.status = "Monitorando"
        else:
            self.status = "Pausado"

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
    # ÍCONES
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

        if not self.enabled:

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
                f"Status: {self.status}",
                lambda: None,
                enabled=False
            ),

            pystray.Menu.SEPARATOR,

            item(
                f"{'✓ ' if self.startup_enabled() else ''}Iniciar com Windows",
                lambda icon, item: self.toggle_startup()
            ),

            pystray.Menu.SEPARATOR,



            pystray.Menu.SEPARATOR,

            item(
                f"{'✓ ' if self.enabled else ''}Ativo",
                lambda icon, item: self.enable()
            ),

            item(
                f"{'✓ ' if not self.enabled else ''}Pausado",
                lambda icon, item: self.disable()
            ),

            pystray.Menu.SEPARATOR,

            item(
                "Inatividade",
                pystray.Menu(

                    item(
                        f"{'✓ ' if self.idle_time == 15 else ''}15 seg.",
                        lambda icon, item: self.set_idle(15)
                    ),

                    item(
                        f"{'✓ ' if self.idle_time == 30 else ''}30 seg.",
                        lambda icon, item: self.set_idle(30)
                    ),

                    item(
                        f"{'✓ ' if self.idle_time == 60 else ''}1 minuto",
                        lambda icon, item: self.set_idle(60)
                    ),

                    item(
                        f"{'✓ ' if self.idle_time == 120 else ''}2 minutos",
                        lambda icon, item: self.set_idle(120)
                    )
                )
            ),

            item(
                "Intervalo Movimento",
                pystray.Menu(

                    item(
                        f"{'✓ ' if self.move_interval == 30 else ''}30 segundos",
                        lambda icon, item:
                        self.set_interval(30)
                    ),

                    item(
                        f"{'✓ ' if self.move_interval == 60 else ''}1 minuto",
                        lambda icon, item:
                        self.set_interval(60)
                    ),

                    item(
                        f"{'✓ ' if self.move_interval == 120 else ''}2 minutos",
                        lambda icon, item:
                        self.set_interval(120)
                    ),

                    item(
                        f"{'✓ ' if self.move_interval == 300 else ''}5 minutos",
                        lambda icon, item:
                        self.set_interval(300)
                    )
                )
            ),

            item(
                "Distância Movimento",
                pystray.Menu(

                    item(
                        f"{'✓ ' if self.move_pixels == 1 else ''}1 pixel",
                        lambda icon, item:
                        self.set_pixels(1)
                    ),

                    item(
                        f"{'✓ ' if self.move_pixels == 50 else ''}50 pixels",
                        lambda icon, item:
                        self.set_pixels(50)
                    ),

                    item(
                        f"{'✓ ' if self.move_pixels == 100 else ''}100 pixels",
                        lambda icon, item:
                        self.set_pixels(100)
                    ),

                    item(
                        f"{'✓ ' if self.move_pixels == 200 else ''}200 pixels",
                        lambda icon, item:
                        self.set_pixels(200)
                    )
                )
            ),

            pystray.Menu.SEPARATOR,

            item(
                "Sobre",
                self.about
            ),

            pystray.Menu.SEPARATOR,

            item(
                "Sair",
                self.exit
            )
        )

    # ========================================================
    # AÇÕES
    # ========================================================

    def enable(self):

        self.enabled = True

    def disable(self):

        self.enabled = False

    def exit(self, icon, menu_item):

        self.running = False

        icon.stop()

    def about(self, icon, menu_item):

        try:

            self.icon.notify(
                message=
                "MouseKeeper v1.0\n\n"
                "Desenvolvido por:\n"
                "Samuel Henrique Pereira Mota\n\n"
                "© 2026",
                title="Sobre"
            )

        except Exception as e:

            print(e)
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

                    remaining = int(
                        self.move_interval
                        - elapsed
                    )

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

                    self.icon.menu = (
                        self.create_menu()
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

    keeper = MouseKeeper()

    keeper.run()