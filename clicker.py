"""
CRK clicker в фоне: не двигает твою мышь и не лезет в параллельную игру.
Остановка: Ctrl+C в консоли.

pip install -r requirements.txt
Рядом должны лежать все png-шаблоны (battle, next_stage, victory, defeat, clear, to_episode, stage_*)
"""
import ctypes
import glob
import os
import sys
import time

import cv2
import mss
import numpy as np
import pyautogui
import win32api
import win32con
import win32gui
import win32ui

try:  # чтобы эмодзи в названиях окон не роняли print
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

WINDOW_TITLE = "CookieRun"   # часть названия окна игры
BATTLE_TPL = "battle.png"        # кнопка BATTLE! (кликаем всегда, когда видна)
NEXT_TPL = "next_stage.png"      # кнопка Next Stage
VICTORY_TPL = "victory.png"      # надпись VICTORY = бой закончен
VICTORY_THRESHOLD = 0.70
CLEAR_TPL = "clear.png"          # экран завершения этапа/эпизода
OK_TPL = "ok!.png"               # необязательная кнопка после финального CLEAR
CLEAR_NEXT_STAGE_GRACE = 1.5
OK_SEARCH_TIMEOUT = 2.0          # ограниченное ожидание кнопки OK
READY_TPL = "ready.png"          # кнопка Ready! в окне уровня
DEFEAT_TPL = "defeat.png"        # надпись DEFEAT = поражение, скрипт замирает
DEFEAT_THRESHOLD = 0.70

EPISODE_TPL = "to_episode.png"   # стрелка "To Episode N" (без номера)
STAGE_GLOB = "stage_*.png"       # метки уровня N-1 (можно докидывать: stage_4-1.png и т.д.)
MAP_THRESHOLD = 0.75             # стрелки эпизодов
STAGE_THRESHOLD = 0.85           # метки уровней (выше, чтобы не путать с фоном)

# папка, где лежат картинки (рядом с exe или со скриптом)
BASE_DIR = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
THRESHOLD = 0.80
SCALES = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.4]
CHECK_DELAY = 0.3
# куда тапать на экране победы, пока Next Stage не появился (доли окна: x, y)
TAP_SPOT = (0.5, 0.35)
CLICK_COOLDOWN = 1.0

# "post"  = клик сообщением окну, мышь и фокус не трогаются (лучший вариант)
# "quick" = реальный клик, но курсор мгновенно возвращается назад (запасной)
CLICK_MODE = "post"
# "printwindow" = снимок окна даже если оно перекрыто другим (лучший вариант)
# "screen"      = обычный скрин экрана, окно игры должно быть видно
CAPTURE_MODE = "printwindow"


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


def capture_printwindow(hwnd):
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    w, h = r - l, b - t
    hdc = win32gui.GetWindowDC(hwnd)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)
    ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), 2)  # 2 = FULLCONTENT
    raw = bmp.GetBitmapBits(True)
    img = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
    win32gui.DeleteObject(bmp.GetHandle())
    mem.DeleteDC()
    src.DeleteDC()
    win32gui.ReleaseDC(hwnd, hdc)
    return img


def capture_screen(hwnd, sct):
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    return np.array(sct.grab({"left": l, "top": t, "width": r - l, "height": b - t}))


def grab(hwnd, sct):
    if CAPTURE_MODE == "printwindow":
        img = capture_printwindow(hwnd)
        if img.mean() > 3:  # не чёрный кадр
            return img
        print("PrintWindow вернул чёрный кадр, переключаюсь на screen (окно должно быть видно)")
    return capture_screen(hwnd, sct)


def click(hwnd, x, y):
    """x, y в координатах окна (как на снимке)."""
    l, t, _, _ = win32gui.GetWindowRect(hwnd)
    sx, sy = l + x, t + y  # экранные координаты
    if CLICK_MODE == "post":
        # ищем самое вложенное дочернее окно под точкой (у Chromium/Qt рендер в дочернем)
        target = hwnd
        cx, cy = win32gui.ScreenToClient(hwnd, (sx, sy))
        child = win32gui.ChildWindowFromPointEx(hwnd, (cx, cy), win32con.CWP_SKIPTRANSPARENT)
        if child:
            target = child
            cx, cy = win32gui.ScreenToClient(child, (sx, sy))
        lp = win32api.MAKELONG(cx, cy)
        win32gui.PostMessage(target, win32con.WM_MOUSEMOVE, 0, lp)
        win32gui.PostMessage(target, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
        time.sleep(0.05)
        win32gui.PostMessage(target, win32con.WM_LBUTTONUP, 0, lp)
    else:
        old_pos = pyautogui.position()
        old_fg = win32gui.GetForegroundWindow()
        pyautogui.click(sx, sy)
        pyautogui.moveTo(old_pos)
        try:
            win32gui.SetForegroundWindow(old_fg)
        except Exception:
            pass


def load_templates(paths):
    out = []
    for p in paths:
        candidates = [p] if os.path.isabs(p) else [
            os.path.join(directory, p) for directory in dict.fromkeys((BASE_DIR, RESOURCE_DIR))
        ]
        path = next((candidate for candidate in candidates if os.path.isfile(candidate)), candidates[0])
        img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise FileNotFoundError(f"Не найден шаблон: {path}")
        out.append((os.path.basename(p), img))
    return out


def find_best(screen, tpl):
    best = (0.0, None)
    for s in SCALES:
        t = cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        th, tw = t.shape
        if th >= screen.shape[0] or tw >= screen.shape[1]:
            continue
        res = cv2.matchTemplate(screen, t, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if score > best[0]:
            best = (score, (loc[0] + tw // 2, loc[1] + th // 2))
    return best


def make_ctx():
    tpls = dict(load_templates([
        BATTLE_TPL, NEXT_TPL, VICTORY_TPL, CLEAR_TPL, OK_TPL, DEFEAT_TPL, EPISODE_TPL, READY_TPL,
    ]))
    stage_files = []
    seen_stages = set()
    for directory in dict.fromkeys((BASE_DIR, RESOURCE_DIR)):
        for path in sorted(glob.glob(os.path.join(directory, STAGE_GLOB))):
            name = os.path.basename(path)
            if name not in seen_stages:
                stage_files.append(path)
                seen_stages.add(name)
    return {
        "tpls": tpls,
        "stages": load_templates(stage_files),
        "flip": cv2.flip(tpls[EPISODE_TPL], 1),
        "clear_started_at": None,
        "ok_search_deadline": None,
        "episode_ok_attempted": False,
        "skip_clear": False,
    }


def decide(gray, ctx, now=None):
    """Возвращает (состояние, цель). Состояние: defeat / victory / clear / other.
    Цель: (имя, балл, (x, y)) или None."""
    now = time.monotonic() if now is None else now
    tpls = ctx["tpls"]

    d_score, _ = find_best(gray, tpls[DEFEAT_TPL])
    if d_score >= DEFEAT_THRESHOLD:
        return "defeat", None  # поражение: ничего не делаем

    clear_score, _ = find_best(gray, tpls[CLEAR_TPL])
    clear_visible = clear_score >= THRESHOLD
    if ctx["skip_clear"] and not clear_visible:
        ctx["skip_clear"] = False

    if clear_visible and ctx["episode_ok_attempted"]:
        ctx["clear_started_at"] = None
        ctx["ok_search_deadline"] = None

    if clear_visible and not ctx["skip_clear"]:
        next_score, next_center = find_best(gray, tpls[NEXT_TPL])
        if next_score >= THRESHOLD and next_center:
            ctx["clear_started_at"] = None
            ctx["ok_search_deadline"] = None
            return "victory", (NEXT_TPL, next_score, next_center)

        if not ctx["episode_ok_attempted"]:
            if ctx["clear_started_at"] is None:
                ctx["clear_started_at"] = now
                return "clear", None

            if now - ctx["clear_started_at"] < CLEAR_NEXT_STAGE_GRACE:
                return "clear", None

            if ctx["ok_search_deadline"] is None:
                ctx["ok_search_deadline"] = now + OK_SEARCH_TIMEOUT
            ok_score, ok_center = find_best(gray, tpls[OK_TPL])
            if ok_score >= THRESHOLD and ok_center:
                return "clear", (OK_TPL, ok_score, ok_center)
            if now < ctx["ok_search_deadline"]:
                return "clear", None
            ctx["episode_ok_attempted"] = True
            ctx["clear_started_at"] = None
            ctx["ok_search_deadline"] = None
    elif not clear_visible:
        ctx["clear_started_at"] = None
        ctx["ok_search_deadline"] = None

    v_score, _ = find_best(gray, tpls[VICTORY_TPL])
    if v_score >= VICTORY_THRESHOLD:
        score, center = find_best(gray, tpls[NEXT_TPL])
        if score >= THRESHOLD and center:
            return "victory", (NEXT_TPL, score, center)
        if not ctx["episode_ok_attempted"]:
            h, w = gray.shape
            return "victory", ("tap", 0.0, (int(w * TAP_SPOT[0]), int(h * TAP_SPOT[1])))

    score, center = find_best(gray, tpls[BATTLE_TPL])
    if score >= THRESHOLD and center:
        return "other", (BATTLE_TPL, score, center)

    score, center = find_best(gray, tpls[READY_TPL])
    if score >= THRESHOLD and center:
        return "other", (READY_TPL, score, center)

    # карта: сначала светящийся уровень N-1 (текущий эпизод)
    for name, tpl in ctx["stages"]:
        score, center = find_best(gray, tpl)
        if score >= STAGE_THRESHOLD and center:
            return "other", (os.path.basename(name), score, center)

    # уровней нет -> эпизод пройден, идём ТОЛЬКО вперёд (стрелка ">")
    fwd, center = find_best(gray, tpls[EPISODE_TPL])
    back, _ = find_best(gray, ctx["flip"])  # стрелка "<" = назад
    if fwd >= MAP_THRESHOLD and center and fwd > back + 0.05:
        return "other", (EPISODE_TPL, fwd, center)

    return "other", None


def record_click(ctx, name):
    """Запоминает клики, влияющие на обработку CLEAR и границы эпизода."""
    if name == NEXT_TPL:
        ctx["skip_clear"] = True
        ctx["clear_started_at"] = None
        ctx["ok_search_deadline"] = None
    elif name == OK_TPL:
        ctx["episode_ok_attempted"] = True
        ctx["skip_clear"] = True
        ctx["clear_started_at"] = None
        ctx["ok_search_deadline"] = None
    elif name == EPISODE_TPL:
        ctx["episode_ok_attempted"] = False
        ctx["skip_clear"] = False
        ctx["clear_started_at"] = None
        ctx["ok_search_deadline"] = None


def main():
    ctx = make_ctx()
    Maker = getattr(mss, "MSS", None) or mss.mss
    print(f"Запущено. Режим клика: {CLICK_MODE}, захват: {CAPTURE_MODE}. Стоп: Ctrl+C")
    with Maker() as sct:
        while True:
            hwnd = find_hwnd()
            if hwnd is None:
                print(f'Окно с "{WINDOW_TITLE}" не найдено')
                time.sleep(3)
                continue
            gray = cv2.cvtColor(grab(hwnd, sct), cv2.COLOR_BGRA2GRAY)
            state, target = decide(gray, ctx)
            if target:
                name, score, center = target
                print(f"{name}: {score:.2f} -> клик {center}")
                click(hwnd, *center)
                record_click(ctx, name)
                time.sleep(CLICK_COOLDOWN)
            else:
                time.sleep(CHECK_DELAY)


if __name__ == "__main__":
    main()
