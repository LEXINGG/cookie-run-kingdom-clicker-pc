"""
CRK Clicker: мини-приложение со Start/Stop и статусом окна игры.
Вся логика берётся из clicker.py (он должен лежать рядом).
Сборка в exe: build_exe.bat
"""
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import cv2
import mss

import clicker as c

STATE_TEXT = {"defeat": "поражение (жду)", "victory": "победа", "clear": "эпизод пройден (OK)", "cutscene": "заставка (пропуск)", "other": "бой / меню / карта"}


def short_scores(ctx):
    """Последние баллы совпадения основных кнопок (для лога)."""
    t = ctx["tpls"]

    def last(key):
        return c.LAST.get(id(t[key]), (0.0, None))[0]

    return (
        f"battle={last(c.BATTLE_TPL):.2f} ready={last(c.READY_TPL):.2f} "
        f"next={last(c.NEXT_TPL):.2f} win={last(c.VICTORY_TPL):.2f}"
    )


class Bot(threading.Thread):
    def __init__(self, out_q):
        super().__init__(daemon=True)
        self.out = out_q
        self.stop_evt = threading.Event()
        self.last_dbg = 0.0

    def log(self, msg):
        self.out.put(("log", msg))

    def run(self):
        try:
            ctx = c.make_ctx()
        except Exception as e:  # нет картинок-шаблонов
            self.log(f"Ошибка: {e}")
            self.out.put(("stopped", None))
            return
        Maker = getattr(mss, "MSS", None) or mss.mss
        self.log("Запущено")
        last_err = ("", 0.0)
        try:
            with Maker() as sct:
                while not self.stop_evt.is_set():
                    try:
                        hwnd = c.find_hwnd()
                        if hwnd is None:
                            self.stop_evt.wait(1.0)
                            continue
                        gray = cv2.cvtColor(c.grab(hwnd, sct), cv2.COLOR_BGRA2GRAY)
                        state, target = c.decide(gray, ctx)
                        self.out.put(("state", state))
                        if target:
                            name, score, center = target
                            self.log(f"{name} ({score:.2f}) -> клик {center}")
                            c.click(hwnd, *center)
                            c.record_click(ctx, name)
                            self.stop_evt.wait(c.CLICK_COOLDOWN)
                        else:
                            if time.time() - self.last_dbg > 6:
                                self.last_dbg = time.time()
                                self.log("ничего не нашёл: " + short_scores(ctx))
                                # что именно видит бот (для проверки захвата)
                                cv2.imwrite(os.path.join(c.BASE_DIR, "debug_frame.png"), gray)
                            self.stop_evt.wait(c.CHECK_DELAY)
                    except Exception as e:
                        # одна ошибка (окно закрылось, сбой захвата) не должна останавливать бота
                        msg = f"{type(e).__name__}: {e}"
                        if msg != last_err[0] or time.time() - last_err[1] > 10:
                            self.log("Ошибка, продолжаю: " + msg)
                            last_err = (msg, time.time())
                        self.stop_evt.wait(1.0)
        except Exception as e:
            self.log(f"Ошибка: {e}")
        self.log("Остановлено")
        self.out.put(("stopped", None))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("CRK Clicker")
        self.geometry("360x360")
        self.resizable(False, False)
        self.q = queue.Queue()
        self.bot = None

        pad = {"padx": 12, "pady": 4}
        ttk.Label(self, text="Часть названия окна игры:").pack(anchor="w", **pad)
        self.title_var = tk.StringVar(value=c.WINDOW_TITLE)
        ttk.Entry(self, textvariable=self.title_var).pack(fill="x", padx=12)

        self.win_lbl = tk.Label(self, text="Игра: ищу...", font=("Segoe UI", 11, "bold"), anchor="w")
        self.win_lbl.pack(fill="x", **pad)
        self.state_lbl = tk.Label(self, text="Состояние: —", anchor="w")
        self.state_lbl.pack(fill="x", padx=12)

        self.mode_var = tk.StringVar(value="post")
        row = ttk.Frame(self)
        row.pack(fill="x", padx=12, pady=4)
        ttk.Label(row, text="Клик:").pack(side="left")
        ttk.Radiobutton(row, text="в фоне", variable=self.mode_var, value="post").pack(side="left", padx=6)
        ttk.Radiobutton(row, text="обычный (быстрый)", variable=self.mode_var, value="quick").pack(side="left")

        self.skip_var = tk.BooleanVar(value=c.SKIP_ENABLED)
        ttk.Checkbutton(
            self, text="Пропускать диалоги и заставки",
            variable=self.skip_var, command=self.on_skip_toggle,
        ).pack(anchor="w", padx=12, pady=2)

        self.btn = ttk.Button(self, text="Старт", command=self.toggle)
        self.btn.pack(fill="x", padx=12, pady=6, ipady=6)

        self.log_box = tk.Text(self, height=8, state="disabled", font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        self.after(200, self.poll)
        self.after(500, self.check_window)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def add_log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", time.strftime("%H:%M:%S ") + msg + "\n")
        self.log_box.see("end")
        lines = int(self.log_box.index("end-1c").split(".")[0])
        if lines > 200:
            self.log_box.delete("1.0", "50.0")
        self.log_box.configure(state="disabled")

    def check_window(self):
        c.WINDOW_TITLE = self.title_var.get().strip() or c.WINDOW_TITLE
        hwnd = c.find_hwnd()
        if hwnd:
            import win32gui
            self.win_lbl.config(text=f"Игра: найдена ✔  ({win32gui.GetWindowText(hwnd)[:28]})", fg="#1a8f3c")
        else:
            self.win_lbl.config(text="Игра: не найдена ✖", fg="#c0392b")
        self.after(1000, self.check_window)

    def poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.add_log(val)
                elif kind == "state":
                    self.state_lbl.config(text="Состояние: " + STATE_TEXT.get(val, val))
                elif kind == "stopped":
                    self.btn.config(text="Старт")
                    self.state_lbl.config(text="Состояние: остановлено")
        except queue.Empty:
            pass
        self.after(200, self.poll)

    def on_skip_toggle(self):
        c.SKIP_ENABLED = self.skip_var.get()
        self.add_log("Пропуск диалогов: " + ("включён" if c.SKIP_ENABLED else "выключен"))

    def toggle(self):
        if self.bot and self.bot.is_alive():
            self.bot.stop_evt.set()
            self.btn.config(text="Останавливаю...")
            return
        c.WINDOW_TITLE = self.title_var.get().strip() or c.WINDOW_TITLE
        c.CLICK_MODE = self.mode_var.get()
        self.bot = Bot(self.q)
        self.bot.start()
        self.btn.config(text="Стоп")

    def on_close(self):
        if self.bot and self.bot.is_alive():
            self.bot.stop_evt.set()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
