
"""
CRK clicker в фоне: не двигает твою мышь и не лезет в параллельную игру.
Остановка: Ctrl+C в консоли.

pip install -r requirements.txt
Рядом должны лежать все png-шаблоны.
"""

import ctypes
import glob
import math
import os
import sys
import time

import cv2
import numpy as np
import mss
import pyautogui
import win32api
import win32con
import win32gui
import win32ui


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass


# ============================================================
# SETTINGS — ORIGINAL CLAUDE VALUES
# ============================================================

WINDOW_TITLE = "CookieRun"

BATTLE_TPL = "battle.png"
NEXT_TPL = "next_stage.png"
VICTORY_TPL = "victory.png"
OK_TPL = "ok!.png"

VICTORY_THRESHOLD = 0.70
READY_TPL = "ready.png"
DEFEAT_TPL = "defeat.png"
DEFEAT_THRESHOLD = 0.70

EPISODE_TPL = "to_episode.png"
STAGE_GLOB = "stage_*.png"

MAP_THRESHOLD = 0.75
STAGE_THRESHOLD = 0.85

BASE_DIR = os.path.dirname(
    sys.executable
    if getattr(sys, "frozen", False)
    else os.path.abspath(__file__)
)

THRESHOLD = 0.80

SCALES = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.4, 1.6, 1.8, 2.0, 2.3, 2.6]

CHECK_DELAY = 0.3

TAP_SPOT = (0.5, 0.35)

DEBUG = True
CLICK_COOLDOWN = 1.0

CLICK_MODE = "post"
CAPTURE_MODE = "printwindow"

# Дополнительная кнопка OK
OK_CONFIRM_FRAMES = 2
OK_POSITION_TOLERANCE = 35


# ============================================================
# WINDOW
# ============================================================

def find_hwnd():
    found = []

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and not win32gui.IsIconic(h):
            if WINDOW_TITLE.lower() in win32gui.GetWindowText(h).lower():
                l, t, r, b = win32gui.GetWindowRect(h)
                if r - l > 200:
                    found.append(h)

    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


# ============================================================
# CAPTURE
# ============================================================

def capture_printwindow(hwnd):
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    w, h = r - l, b - t

    hdc = win32gui.GetWindowDC(hwnd)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()

    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)

    try:
        ctypes.windll.user32.PrintWindow(
            hwnd,
            mem.GetSafeHdc(),
            2
        )

        raw = bmp.GetBitmapBits(True)
        img = np.frombuffer(
            raw,
            dtype=np.uint8
        ).reshape(h, w, 4)

        return img

    finally:
        win32gui.DeleteObject(bmp.GetHandle())
        mem.DeleteDC()
        src.DeleteDC()
        win32gui.ReleaseDC(hwnd, hdc)


def capture_screen(hwnd, sct):
    l, t, r, b = win32gui.GetWindowRect(hwnd)

    return np.array(
        sct.grab({
            "left": l,
            "top": t,
            "width": r - l,
            "height": b - t
        })
    )


def grab(hwnd, sct):
    if CAPTURE_MODE == "printwindow":
        img = capture_printwindow(hwnd)

        if img.mean() > 3:
            return img

        print(
            "PrintWindow вернул чёрный кадр, "
            "переключаюсь на screen"
        )

    return capture_screen(hwnd, sct)


# ============================================================
# CLICK
# ============================================================

def click(hwnd, x, y):
    """x, y в координатах окна."""

    l, t, _, _ = win32gui.GetWindowRect(hwnd)

    sx, sy = l + x, t + y

    if CLICK_MODE == "post":

        target = hwnd

        cx, cy = win32gui.ScreenToClient(
            hwnd,
            (sx, sy)
        )

        child = win32gui.ChildWindowFromPointEx(
            hwnd,
            (cx, cy),
            win32con.CWP_SKIPTRANSPARENT
        )

        if child:
            target = child

            cx, cy = win32gui.ScreenToClient(
                child,
                (sx, sy)
            )

        lp = win32api.MAKELONG(cx, cy)

        win32gui.PostMessage(
            target,
            win32con.WM_MOUSEMOVE,
            0,
            lp
        )

        win32gui.PostMessage(
            target,
            win32con.WM_LBUTTONDOWN,
            win32con.MK_LBUTTON,
            lp
        )

        time.sleep(0.05)

        win32gui.PostMessage(
            target,
            win32con.WM_LBUTTONUP,
            0,
            lp
        )

    else:

        old_pos = pyautogui.position()
        old_fg = win32gui.GetForegroundWindow()

        pyautogui.click(sx, sy)
        pyautogui.moveTo(old_pos)

        try:
            win32gui.SetForegroundWindow(old_fg)
        except Exception:
            pass


# ============================================================
# TEMPLATE LOADING
# ============================================================

def load_templates(paths):
    out = []

    for p in paths:

        img = cv2.imread(
            p if os.path.isabs(p) else os.path.join(BASE_DIR, p),
            cv2.IMREAD_GRAYSCALE
        )

        if img is None:
            raise FileNotFoundError(
                f"Не найден шаблон: {p}"
            )

        out.append((p, img))

    return out


def find_best(screen, tpl):
    best = (0.0, None)

    for s in SCALES:

        t = cv2.resize(
            tpl,
            None,
            fx=s,
            fy=s,
            interpolation=cv2.INTER_AREA
        )

        th, tw = t.shape

        if th >= screen.shape[0] or tw >= screen.shape[1]:
            continue

        res = cv2.matchTemplate(
            screen,
            t,
            cv2.TM_CCOEFF_NORMED
        )

        _, score, _, loc = cv2.minMaxLoc(res)

        if score > best[0]:
            best = (
                float(score),
                (
                    loc[0] + tw // 2,
                    loc[1] + th // 2
                )
            )

    return best


# ============================================================
# CONTEXT
# ============================================================

def make_ctx():

    tpls = dict(
        load_templates([
            BATTLE_TPL,
            NEXT_TPL,
            VICTORY_TPL,
            DEFEAT_TPL,
            EPISODE_TPL,
            READY_TPL,
            OK_TPL
        ])
    )

    stage_files = sorted(
        glob.glob(os.path.join(BASE_DIR, STAGE_GLOB))
    )

    return {
        "tpls": tpls,
        "stages": load_templates(stage_files),
        "flip": cv2.flip(tpls[EPISODE_TPL], 1),

        # Только для дополнительной кнопки OK
        "ok_clicked": False,
        "ok_match_count": 0,
        "ok_last_center": None
    }


# ============================================================
# DECISION
# ============================================================

def decide(gray, ctx):
    """
    Возвращает:
        defeat / victory / clear / other
        target: (имя, балл, координаты) или None.

    Основная логика сохранена из оригинального Claude-кода.
    """

    tpls = ctx["tpls"]

    # --------------------------------------------------------
    # DEFEAT — original
    # --------------------------------------------------------

    d_score, _ = find_best(
        gray,
        tpls[DEFEAT_TPL]
    )

    if d_score >= DEFEAT_THRESHOLD:
        return "defeat", None

    # --------------------------------------------------------
    # OPTIONAL OK — independent detector
    # --------------------------------------------------------

    if not ctx["ok_clicked"]:

        ok_score, ok_center = find_best(
            gray,
            tpls[OK_TPL]
        )

        if ok_score >= THRESHOLD and ok_center:

            previous = ctx["ok_last_center"]

            if (
                previous is not None
                and math.dist(previous, ok_center)
                <= OK_POSITION_TOLERANCE
            ):
                ctx["ok_match_count"] += 1
            else:
                ctx["ok_match_count"] = 1

            ctx["ok_last_center"] = ok_center

            if ctx["ok_match_count"] >= OK_CONFIRM_FRAMES:

                return "clear", (
                    OK_TPL,
                    ok_score,
                    ok_center
                )

            return "clear", None

        else:

            ctx["ok_match_count"] = 0
            ctx["ok_last_center"] = None

    # --------------------------------------------------------
    # VICTORY — ORIGINAL, UNCHANGED
    # --------------------------------------------------------

    v_score, _ = find_best(
        gray,
        tpls[VICTORY_TPL]
    )

    if v_score >= VICTORY_THRESHOLD:

        score, center = find_best(
            gray,
            tpls[NEXT_TPL]
        )

        if score >= THRESHOLD and center:

            return "victory", (
                NEXT_TPL,
                score,
                center
            )

        # Original TAP_SPOT behavior.
        h, w = gray.shape

        return "victory", (
            "tap",
            0.0,
            (
                int(w * TAP_SPOT[0]),
                int(h * TAP_SPOT[1])
            )
        )

    # --------------------------------------------------------
    # BATTLE — ORIGINAL
    # --------------------------------------------------------

    score, center = find_best(
        gray,
        tpls[BATTLE_TPL]
    )

    if score >= THRESHOLD and center:
        return "other", (
            BATTLE_TPL,
            score,
            center
        )

    # --------------------------------------------------------
    # READY — ORIGINAL
    # --------------------------------------------------------

    score, center = find_best(
        gray,
        tpls[READY_TPL]
    )

    if score >= THRESHOLD and center:
        return "other", (
            READY_TPL,
            score,
            center
        )

    # --------------------------------------------------------
    # STAGE MARKERS — ORIGINAL
    # --------------------------------------------------------

    for name, tpl in ctx["stages"]:

        score, center = find_best(
            gray,
            tpl
        )

        if score >= STAGE_THRESHOLD and center:

            return "other", (
                os.path.basename(name),
                score,
                center
            )

    # --------------------------------------------------------
    # EPISODE ARROW — ORIGINAL
    # --------------------------------------------------------

    fwd, center = find_best(
        gray,
        tpls[EPISODE_TPL]
    )

    back, _ = find_best(
        gray,
        ctx["flip"]
    )

    if (
        fwd >= MAP_THRESHOLD
        and center
        and fwd > back + 0.05
    ):

        return "other", (
            EPISODE_TPL,
            fwd,
            center
        )

    return "other", None


# ============================================================
# REGISTER CLICKS
# ============================================================

def record_click(ctx, name):
    """Состояние дополнительной кнопки."""

    if name == OK_TPL:

        ctx["ok_clicked"] = True
        ctx["ok_match_count"] = 0
        ctx["ok_last_center"] = None

    elif name == EPISODE_TPL:

        # Новый эпизод: снова разрешаем поиск OK.
        ctx["ok_clicked"] = False
        ctx["ok_match_count"] = 0
        ctx["ok_last_center"] = None


# ============================================================
# DEBUG
# ============================================================

def debug_scores(gray, ctx):
    t = ctx["tpls"]

    stage = max(
        [
            find_best(gray, x)[0]
            for _, x in ctx["stages"]
        ] or [0]
    )

    ok_score = (
        find_best(gray, t[OK_TPL])[0]
        if not ctx["ok_clicked"]
        else 0.0
    )

    return (
        f"battle={find_best(gray, t[BATTLE_TPL])[0]:.2f} "
        f"ready={find_best(gray, t[READY_TPL])[0]:.2f} "
        f"next={find_best(gray, t[NEXT_TPL])[0]:.2f} "
        f"victory={find_best(gray, t[VICTORY_TPL])[0]:.2f} "
        f"OK={ok_score:.2f} "
        f"уровень={stage:.2f} "
        f"вперёд={find_best(gray, t[EPISODE_TPL])[0]:.2f} "
        f"назад={find_best(gray, ctx['flip'])[0]:.2f} "
        f"яркость={gray.mean():.0f}"
    )


# ============================================================
# MAIN
# ============================================================

def main():

    ctx = make_ctx()

    Maker = getattr(mss, "MSS", None) or mss.mss

    print(
        f"Запущено. Режим клика: {CLICK_MODE}, "
        f"захват: {CAPTURE_MODE}. Стоп: Ctrl+C"
    )

    last_dbg = 0

    with Maker() as sct:

        while True:

            hwnd = find_hwnd()

            if hwnd is None:
                print(
                    f'Окно с "{WINDOW_TITLE}" не найдено'
                )

                time.sleep(3)
                continue

            gray = cv2.cvtColor(
                grab(hwnd, sct),
                cv2.COLOR_BGRA2GRAY
            )

            state, target = decide(
                gray,
                ctx
            )

            if target:

                name, score, center = target

                print(
                    f"{name}: {score:.2f} -> клик {center}"
                )

                click(hwnd, *center)

                record_click(ctx, name)

                time.sleep(CLICK_COOLDOWN)

            else:

                if DEBUG and time.time() - last_dbg > 2:
                    last_dbg = time.time()

                    print(
                        f"[{state}] {debug_scores(gray, ctx)}"
                    )

                time.sleep(CHECK_DELAY)


if __name__ == "__main__":
    main()
