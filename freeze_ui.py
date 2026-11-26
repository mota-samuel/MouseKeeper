"""Janelas do MouseKeeper: dialogo de senha, overlay e captura de combo.

O pystray ocupa a thread principal no icon.run(), entao o Tkinter vive em
uma thread propria e recebe trabalho por fila.
"""

import queue
import threading
import tkinter as tk

from pynput import keyboard

from input_freeze import (
    MAX_COMBO_KEYS,
    combo_label,
    key_token,
)


class FreezeUI:

    def __init__(self):
        self._q = queue.Queue()
        self._ready = threading.Event()
        self._root = None
        self._overlay = None
        self._dots = None
        self._msg = None
        self._draining = False

        threading.Thread(target=self._loop, daemon=True).start()

        if not self._ready.wait(10):
            raise RuntimeError("Tkinter nao inicializou")
        if self._root is None:
            raise RuntimeError("Nao foi possivel criar a janela raiz")

    # ---------------- THREAD TK ----------------

    def _loop(self):
        try:
            root = tk.Tk()
        except Exception:
            self._ready.set()
            return

        root.withdraw()
        self._root = root
        self._ready.set()
        root.after(60, self._drain)
        root.mainloop()

    def _drain(self):
        if self._draining or self._root is None:
            return

        self._draining = True
        try:
            while True:
                try:
                    job = self._q.get_nowait()
                except queue.Empty:
                    break
                try:
                    job()
                except Exception:
                    pass
        finally:
            self._draining = False
            try:
                self._root.after(60, self._drain)
            except Exception:
                pass

    def _submit(self, fn):
        if self._root is None:
            return
        self._q.put(lambda: fn(self._root))

    def _call_and_wait(self, fn, timeout=600):
        if self._root is None:
            return None

        done = threading.Event()
        box = {}

        def job(root):
            try:
                box["value"] = fn(root)
            finally:
                done.set()

        self._q.put(lambda: job(self._root))
        done.wait(timeout)
        return box.get("value")

    # ---------------- DIALOGO DE SENHA ----------------

    def ask_password(self, title, prompt, confirm=False):
        return self._call_and_wait(
            lambda root: self._password_dialog(
                root, title, prompt, confirm
            )
        )

    def _password_dialog(self, root, title, prompt, confirm):
        dialog = tk.Toplevel(root)
        dialog.title(title)
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)

        tk.Label(dialog, text=prompt, padx=16, pady=8).pack(anchor="w")

        first = tk.Entry(dialog, show="\u2022", width=32)
        first.pack(padx=16, pady=4)

        second = None
        if confirm:
            tk.Label(dialog, text="Repita a senha:", padx=16).pack(anchor="w")
            second = tk.Entry(dialog, show="\u2022", width=32)
            second.pack(padx=16, pady=4)

        error = tk.Label(dialog, text="", fg="red", padx=16)
        error.pack(anchor="w")

        result = {}

        def ok(event=None):
            value = first.get()
            if len(value) < 4:
                error.config(text="Minimo de 4 caracteres.")
                return
            if second is not None and value != second.get():
                error.config(text="As senhas nao coincidem.")
                return
            result["value"] = value
            dialog.destroy()

        first.bind("<Return>", ok)
        if second is not None:
            second.bind("<Return>", ok)
        dialog.bind("<Escape>", lambda e: dialog.destroy())

        tk.Button(
            dialog, text="OK", width=10, command=ok
        ).pack(side="left", padx=16, pady=12)

        tk.Button(
            dialog, text="Cancelar", width=10, command=dialog.destroy
        ).pack(side="right", padx=16, pady=12)

        first.focus_set()
        dialog.grab_set()
        root.wait_window(dialog)

        return result.get("value")

    # ---------------- CAPTURA DE COMBINACAO ----------------

    def capture_combo(self, current, title="Tecla de emergencia"):
        return self._call_and_wait(
            lambda root: self._combo_dialog(root, current, title)
        )

    def _combo_dialog(self, root, current, title):

        dialog = tk.Toplevel(root)
        dialog.withdraw()
        dialog.title(title)
        dialog.resizable(False, False)
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)

        corpo = tk.Frame(dialog, padx=18, pady=14)
        corpo.pack(fill="both", expand=True)

        atual = combo_label(current) if current else "(nenhuma)"

        tk.Label(
            corpo, text=f"Atual: {atual}",
            font=("Segoe UI", 10, "bold")
        ).pack(anchor="w")

        tk.Label(
            corpo,
            text=(
                "Pressione a combinacao desejada (1 ou 2 teclas).\n"
                "Clique em Salvar para confirmar."
            ),
            justify="left"
        ).pack(anchor="w", pady=(6, 10))

        display = tk.Label(
            corpo, text="(nenhuma)", font=("Consolas", 16),
            fg="#0A7A3D"
        )
        display.pack(anchor="w", pady=(0, 6))

        aviso = tk.Label(corpo, text="", fg="#B00020")
        aviso.pack(anchor="w")

        botoes = tk.Frame(corpo)
        botoes.pack(fill="x", pady=(14, 0))

        tokens = []
        pendente = queue.Queue()
        result = {}

        def on_press(key):
            token = key_token(key)
            if token:
                pendente.put(token)

        listener = keyboard.Listener(on_press=on_press)
        listener.start()

        def refresh():
            display.config(
                text=combo_label(tokens) if tokens else "(nenhuma)"
            )

        def poll():
            try:
                if not dialog.winfo_exists():
                    return
            except Exception:
                return

            mudou = False

            while True:
                try:
                    token = pendente.get_nowait()
                except queue.Empty:
                    break

                if token in tokens:
                    continue
                if len(tokens) >= MAX_COMBO_KEYS:
                    aviso.config(
                        text="Maximo de 2 teclas. Use Limpar."
                    )
                    continue

                tokens.append(token)
                aviso.config(text="")
                mudou = True

            if mudou:
                refresh()

            dialog.after(80, poll)

        def limpar():
            tokens.clear()
            refresh()
            aviso.config(text="")

        def salvar():
            if not tokens:
                aviso.config(text="Pressione ao menos uma tecla.")
                return
            result["value"] = list(tokens)
            dialog.destroy()

        tk.Button(
            botoes, text="Limpar", width=9, command=limpar
        ).pack(side="left")

        tk.Button(
            botoes, text="Cancelar", width=9, command=dialog.destroy
        ).pack(side="left", padx=6)

        tk.Button(
            botoes, text="Salvar", width=9, command=salvar
        ).pack(side="right")

        # Sem bind de <Escape>: Esc e uma tecla valida de emergencia.

        try:
            dialog.update_idletasks()
            largura = dialog.winfo_reqwidth()
            altura = dialog.winfo_reqheight()
            x = (dialog.winfo_screenwidth() - largura) // 2
            y = (dialog.winfo_screenheight() - altura) // 3
            dialog.geometry(f"{largura}x{altura}+{x}+{y}")
        except Exception:
            pass

        try:
            dialog.deiconify()
            dialog.attributes("-topmost", True)
            dialog.lift()
            dialog.focus_force()
            dialog.wait_visibility()
            dialog.grab_set()
        except Exception as e:
            # Segue sem grab em vez de falhar silenciosamente
            print(f"[MouseKeeper] grab do dialogo falhou: {e}")

        dialog.after(80, poll)

        try:
            root.wait_window(dialog)
        finally:
            try:
                listener.stop()
            except Exception:
                pass

        return result.get("value")
    # ---------------- OVERLAY ----------------

    def show_overlay(self, hint=""):
        self._submit(lambda root: self._build_overlay(root, hint))

    def _build_overlay(self, root, hint):
        if self._overlay is not None:
            return

        win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="black")
        win.geometry(
            f"{root.winfo_screenwidth()}x"
            f"{root.winfo_screenheight()}+0+0"
        )

        tk.Label(
            win, text="SISTEMA CONGELADO", fg="white", bg="black",
            font=("Segoe UI", 26, "bold"),
        ).pack(pady=(120, 20))

        self._dots = tk.Label(
            win, text="", fg="#7CFC00", bg="black",
            font=("Consolas", 22),
        )
        self._dots.pack(pady=10)

        self._msg = tk.Label(
            win, text="Digite a senha e pressione Enter",
            fg="#AAAAAA", bg="black", font=("Segoe UI", 13),
        )
        self._msg.pack(pady=10)

        if hint:
            tk.Label(
                win, text=hint,
                fg="#666666", bg="black", font=("Segoe UI", 11),
            ).pack(side="bottom", pady=20)

        win.lift()
        self._overlay = win

    def set_progress(self, count, message=""):
        self._submit(lambda root: self._apply_progress(count, message))

    def _apply_progress(self, count, message):
        if self._overlay is None:
            return
        try:
            self._dots.config(text="\u25CF" * count)
            if self._msg is not None:
                self._msg.config(
                    text=message or "Digite a senha e pressione Enter"
                )
        except Exception:
            pass

    def hide_overlay(self):
        self._submit(self._destroy_overlay)

    def _destroy_overlay(self, root):
        if self._overlay is not None:
            try:
                self._overlay.destroy()
            except Exception:
                pass
        self._overlay = None
        self._dots = None
        self._msg = None