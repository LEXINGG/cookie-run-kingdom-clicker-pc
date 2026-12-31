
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
import re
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
# SETTINGS
# ============================================================

WINDOW_TITLE = "CookieRun"

BATTLE_TPL = "battle.png"
STORAGE_CHECKBOX_TPL = "storage_checkbox.png"
STORAGE_START_TPL = "storage_start.png"
NEXT_TPL = "next_stage.png"
VICTORY_TPL = "victory.png"
OK_TPL = "ok!.png"

VICTORY_THRESHOLD = 0.70
SKIP_TPL = "skip.png"             # кнопка пропуска заставки (справа вверху)
SKIP_THRESHOLD = 0.88
SKIP_ENABLED = True               # пропускать заставки и диалоги (в окошке есть галочка)
READY_TPL = "ready.png"
DEFEAT_TPL = "defeat.png"
DEFEAT_THRESHOLD = 0.70

EPISODE_TPL = "to_episode.png"
STAGE_GLOB = "stage_*.png"

ARROW_TPL = "arrow.png"           # стрелка эпизода (форма с обводкой)
ARROW_MASK = "arrow_mask.png"     # маска: только стрелка, без фона
ARROW_FILL = "arrow_fill.png"     # белая заливка стрелки (для проверки яркости)
ARROW_SCORE = 0.75                # минимальное совпадение формы
ARROW_WHITE = 238                 # вперёд = яркая белая стрелка, назад = серая (около 220)
MAP_THRESHOLD = 0.75
STAGE_THRESHOLD = 0.90

BASE_DIR = os.path.dirname(
    sys.executable
    if getattr(sys, "frozen", False)
    else os.path.abspath(__file__)
)

# Картинки ищутся сначала рядом с программой (можно подменить свои),
# потом внутри exe (они вшиты при сборке).
RESOURCE_DIRS = [BASE_DIR]

if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
    RESOURCE_DIRS.append(sys._MEIPASS)


def resource_path(name):
    """Полный путь к картинке: рядом с программой или внутри exe."""
    for d in RESOURCE_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p

    return os.path.join(BASE_DIR, name)


def resource_glob(pattern):
    """Все картинки по маске из обоих мест (одноимённые: приоритет у внешних)."""
    found = {}

    for d in reversed(RESOURCE_DIRS):
        for p in glob.glob(os.path.join(d, pattern)):
            found[os.path.basename(p)] = p

    return [found[k] for k in sorted(found)]


THRESHOLD = 0.80

# Масштаб подбирается автоматически (окно или полный экран, любое разрешение).
# Сетка масштабов для шаблонов: от 0.4x до 2.6x с шагом ~3.5%.
SCALES = [round(float(x), 3) for x in np.geomspace(0.4, 2.6, 56)]
PRE = 0.5               # поиск идёт на картинке, уменьшенной вдвое (быстрее в 4 раза)
SCALES_PER_FRAME = 8    # сколько новых масштабов пробуем за кадр, пока шаблон не найден
KEEP_SCORE = 0.78       # с какого балла запоминаем найденный масштаб
REF_WIDTH = 1852        # ширина кадра, с которого вырезано большинство шаблонов

CHECK_DELAY = 0.3

TAP_SPOT = (0.5, 0.35)

DEBUG = True
CLICK_COOLDOWN = 1.0

CLICK_MODE = "post"
CAPTURE_MODE = "printwindow"

# Дополнительная кнопка OK
OK_CONFIRM_FRAMES = 2
OK_RETRY_SECONDS = 3      # если окно OK всё ещё на экране через столько секунд -> жмём ещё раз
OK_MAX_RETRIES = 4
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
            p if os.path.isabs(p) else resource_path(p),
            cv2.IMREAD_GRAYSCALE
        )

        if img is None:
            raise FileNotFoundError(
                f"Не найден шаблон: {p}"
            )

        out.append((p, img))

    return out


_cache = {"src": None, "small": None, "shape": None}
_known = {}    # id(шаблона) -> масштаб, на котором он находился
_cursor = {}   # id(шаблона) -> позиция в сетке масштабов
LAST = {}      # id(шаблона) -> последний балл (для отладки)


def _small(screen):
    if _cache["shape"] != screen.shape:   # окно изменило размер -> учим масштабы заново
        _known.clear()
        _cursor.clear()
        _cache["shape"] = screen.shape
    if _cache["src"] is not screen:
        _cache["small"] = cv2.resize(
            screen, None, fx=PRE, fy=PRE, interpolation=cv2.INTER_AREA
        )
        _cache["src"] = screen
    return _cache["small"]


def _match(img, tpl, s):
    t = cv2.resize(tpl, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    th, tw = t.shape

    if th < 10 or tw < 10 or th >= img.shape[0] or tw >= img.shape[1]:
        return None

    res = cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(res)

    return float(score), (loc[0] + tw // 2, loc[1] + th // 2)


def find_best(screen, tpl):
    """Возвращает (балл, (x, y) центра) лучшего совпадения шаблона."""

    key = id(tpl)
    small = _small(screen)
    known = _known.get(key)

    # какие масштабы пробуем в этом кадре
    if known:
        scales = [known * 0.97, known, known * 1.03]
        n_new = 2
    else:
        scales = []
        n_new = SCALES_PER_FRAME

    if key not in _cursor:
        # начинаем с масштабов, ожидаемых для такого размера окна
        g = screen.shape[1] / REF_WIDTH
        nearest = min(range(len(SCALES)), key=lambda j: abs(SCALES[j] - g))
        _cursor[key] = (nearest - SCALES_PER_FRAME // 2) % len(SCALES)

    i = _cursor[key]
    scales += [SCALES[(i + k) % len(SCALES)] for k in range(n_new)]
    _cursor[key] = (i + n_new) % len(SCALES)

    # быстрый проход по уменьшенной картинке
    best_s, best_score = None, 0.0

    for s in scales:
        r = _match(small, tpl, s * PRE)

        if r and r[0] > best_score:
            best_score, best_s = r[0], s

    result = (0.0, None)

    if best_s is not None and best_score >= 0.5:

        # перепроверка в полном размере с уточнением масштаба
        for f in (0.985, 1.0, 1.015):
            r = _match(screen, tpl, best_s * f)

            if r and r[0] > result[0]:
                result = (r[0], r[1])
                best_s_final = best_s * f

        if result[0] >= KEEP_SCORE:
            _known[key] = best_s_final

    LAST[key] = result
    return result


def _arrow_match(img, parts, s):
    t = cv2.resize(parts[0], None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    m = cv2.resize(parts[1], None, fx=s, fy=s, interpolation=cv2.INTER_NEAREST)
    th, tw = t.shape

    if th < 12 or tw < 12 or th >= img.shape[0] or tw >= img.shape[1]:
        return None

    res = cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED, mask=m)
    res = np.nan_to_num(res, nan=-1.0, posinf=-1.0, neginf=-1.0)
    _, score, _, loc = cv2.minMaxLoc(res)

    return float(score), (loc[0] + tw // 2, loc[1] + th // 2)


def _arrow_white(img, center, s, fill):
    f = cv2.resize(fill, None, fx=s, fy=s, interpolation=cv2.INTER_NEAREST) > 0
    h, w = f.shape
    xa, ya = center[0] - w // 2, center[1] - h // 2

    if xa < 0 or ya < 0 or ya + h > img.shape[0] or xa + w > img.shape[1]:
        return 0.0

    return float(img[ya:ya + h, xa:xa + w][f].mean())


def find_arrow(screen, ctx, need_white=True):
    """Ищет стрелку эпизода (любое направление).
    need_white=True: только яркая (запасной способ без OCR);
    need_white=False: любая, какую-то из двух (куда жать, решает OCR)."""

    key = "arrow"
    small = _small(screen)
    known = _known.get(key)

    if known:
        scales = [known * 0.97, known, known * 1.03]
        n_new = 2
    else:
        scales = []
        n_new = SCALES_PER_FRAME

    if key not in _cursor:
        g = screen.shape[1] / REF_WIDTH
        nearest = min(range(len(SCALES)), key=lambda j: abs(SCALES[j] - g))
        _cursor[key] = (nearest - SCALES_PER_FRAME // 2) % len(SCALES)

    i = _cursor[key]
    scales += [SCALES[(i + k) % len(SCALES)] for k in range(n_new)]
    _cursor[key] = (i + n_new) % len(SCALES)

    best = (0.0, None, None)

    for s in scales:
        for parts in ctx["arrows"]:
            r = _arrow_match(small, parts, s * PRE)

            if r and r[0] > best[0]:
                best = (r[0], s, parts)

    if best[1] is None or best[0] < 0.5:
        LAST[key] = (0.0, None)
        return 0.0, None

    result = (0.0, None, 0.0)

    for f in (0.985, 1.0, 1.015):
        r = _arrow_match(screen, best[2], best[1] * f)

        if r and r[0] > result[0]:
            result = (r[0], r[1], best[1] * f)

    if result[0] >= 0.7:
        _known[key] = result[2]

    white = _arrow_white(screen, result[1], result[2], best[2][2]) if result[1] else 0.0
    LAST[key] = (result[0], white)

    if result[0] >= ARROW_SCORE and (not need_white or white >= ARROW_WHITE):
        return result[0], result[1]

    return 0.0, None


# ------------------------------------------------------------
# OCR: читаем номер эпизода в подписях "To Episode N"
# Стрелки вперёд и назад выглядят одинаково (переливаются), поэтому
# жмём ту, где номер больше (или равен текущий эпизод + 1).
# ------------------------------------------------------------

OCR_INTERVAL = 2.5      # OCR кадра не чаще, чем раз в столько секунд
STAGE_TRIES = 3         # сколько раз жать метку N-1 в одном эпизоде
STAGE_RETRY_SECONDS = 20
STAGE_CLICK_UP = 1.2    # клик на площадку над меткой: высота строки * это число
STAGE_NAME = "stage_ocr"
OCR_MAX_WIDTH = 1280    # кадр для OCR уменьшается до этой ширины

_ocr = {"engine": None, "failed": False, "time": 0.0}


def get_ocr():
    if _ocr["engine"] is None and not _ocr["failed"]:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _ocr["engine"] = RapidOCR()
        except Exception as e:
            print(f"OCR недоступен ({e}): стрелки различаю по яркости")
            _ocr["failed"] = True

    return _ocr["engine"]


def read_episode_texts(gray):
    """Возвращает (подписи "To Episode N", текущий эпизод или None, метки уровней N-1)."""
    eng = get_ocr()

    if eng is None:
        return None

    w = gray.shape[1]
    f = min(1.0, OCR_MAX_WIDTH / w)
    img = gray

    if f < 1.0:
        img = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)

    res, _ = eng(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR))

    labels, stages, current = [], [], None

    for box, text, _conf in (res or []):

        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        rect = (min(xs) / f, min(ys) / f, max(xs) / f, max(ys) / f)

        m = re.search(r"to\s*episode\s*(\d+)", text, re.I)

        if m:
            labels.append({"n": int(m.group(1)), "box": rect})
            continue

        m = re.match(r"\s*episode\s*(\d+)", text, re.I)

        if m:
            current = int(m.group(1))
            continue

        # метка уровня "3-1 Название" (тире бывает прочитано как "=")
        m = re.match(r"\s*(\d{1,2})\s*[-\u2013\u2014\u2212=]\s*(\d{1,3})(?!\d)", text)

        if m and int(m.group(2)) == 1:
            stages.append({"ep": int(m.group(1)), "box": rect})

    return labels, current, stages


def choose_forward(labels, current, ctx):
    """Выбирает подпись следующего эпизода."""

    if current is not None:
        ctx["episode"] = current

    cur = ctx.get("episode")

    if cur is not None:
        for lab in labels:
            if lab["n"] == cur + 1:
                return lab

    if len(labels) >= 2:
        return max(labels, key=lambda lab: lab["n"])

    return None


def locate_arrow(gray, ctx, box):
    """Находит стрелку рядом с подписью; если не нашли, клик по самой подписи."""

    x0, y0, x1, y1 = box
    h = max(y1 - y0, 1.0)

    rx0 = int(max(0, x0 - 3 * h))
    rx1 = int(min(gray.shape[1], x1 + 3 * h))
    ry0 = int(max(0, y0 - 1.5 * h))
    ry1 = int(min(gray.shape[0], y1 + 1.5 * h))

    roi = gray[ry0:ry1, rx0:rx1]
    base_h = ctx["arrows"][0][0].shape[0]

    best = (0.0, None)

    for s in SCALES:

        if not (1.2 * h <= base_h * s <= 4.0 * h):
            continue

        for parts in ctx["arrows"]:
            r = _arrow_match(roi, parts, s)

            if r and r[0] > best[0]:
                best = (r[0], (r[1][0] + rx0, r[1][1] + ry0))

    if best[0] >= 0.6:
        return best

    return 0.0, (int((x0 + x1) / 2), int((y0 + y1) / 2))


def choose_stage(stages, ctx):
    """Метка первого уровня эпизода (N-1), на которую ещё не нажимали слишком много раз."""
    cur = ctx.get("episode")
    tries = ctx.setdefault("stage_tries", {})

    for st in stages:

        if cur is not None and st["ep"] != cur:
            continue

        n, last = tries.get(st["ep"], (0, 0.0))

        if n >= STAGE_TRIES or time.time() - last < STAGE_RETRY_SECONDS:
            continue

        return st

    return None


def scan_map(gray, ctx):
    """OCR карты раз в OCR_INTERVAL секунд.
    Возвращает цель (имя, балл, (x, y)) или None."""

    now = time.time()

    if now - _ocr["time"] < OCR_INTERVAL:
        return None

    _ocr["time"] = now

    texts = read_episode_texts(gray)

    if texts is None:
        return None

    labels, current, stages = texts

    if current is not None:
        ctx["episode"] = current

    # 1) эпизод пройден: жмём стрелку на следующий
    lab = choose_forward(labels, current, ctx)

    if lab is not None:
        score, center = locate_arrow(gray, ctx, lab["box"])
        ctx["pending_episode"] = lab["n"]
        return EPISODE_TPL, max(score, 0.01), center

    # 2) новый эпизод: жмём площадку первого уровня N-1 (цвет площадки неважен)
    st = choose_stage(stages, ctx)

    if st is not None:
        x0, y0, x1, y1 = st["box"]
        h = max(y1 - y0, 1.0)
        point = (int((x0 + x1) / 2), int(max(0, y0 - STAGE_CLICK_UP * h)))
        ctx["pending_stage_ep"] = st["ep"]
        return STAGE_NAME, 0.01, point

    return None


# ============================================================
# CONTEXT
# ============================================================

def make_ctx():

    tpls = dict(
        load_templates([
            BATTLE_TPL,
            STORAGE_CHECKBOX_TPL,
            STORAGE_START_TPL,
            NEXT_TPL,
            VICTORY_TPL,
            DEFEAT_TPL,
            READY_TPL,
            OK_TPL,
            SKIP_TPL
        ])
    )

    arrow, mask, fill = (
        t for _, t in load_templates([ARROW_TPL, ARROW_MASK, ARROW_FILL])
    )

    stage_files = resource_glob(STAGE_GLOB)

    return {
        "tpls": tpls,
        "stages": load_templates(stage_files),
        # стрелки "<" и ">" : (картинка, маска, заливка)
        "arrows": [
            (arrow, mask, fill),
            (cv2.flip(arrow, 1), cv2.flip(mask, 1), cv2.flip(fill, 1)),
        ],

        # Только для дополнительной кнопки OK
        "ok_clicked": False,
        "ok_match_count": 0,
        "ok_last_center": None,
        "ok_click_time": 0.0,
        "ok_retries": 0,
        "ok_dismissed": True,
        "storage_checkbox_clicked": False
    }


# ============================================================
# DECISION
# ============================================================

def decide(gray, ctx):
    """
    Возвращает:
        defeat / victory / clear / other
        target: (имя, балл, координаты) или None.

    """

    tpls = ctx["tpls"]

    # --------------------------------------------------------
    # DEFEAT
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

    elif not ctx["ok_dismissed"]:

        # OK уже нажимали: проверяем, что окно закрылось
        ok_score, ok_center = find_best(
            gray,
            tpls[OK_TPL]
        )

        if ok_score >= THRESHOLD and ok_center:

            if (
                time.time() - ctx["ok_click_time"] >= OK_RETRY_SECONDS
                and ctx["ok_retries"] < OK_MAX_RETRIES
            ):
                ctx["ok_retries"] += 1

                return "clear", (
                    OK_TPL,
                    ok_score,
                    ok_center
                )

        else:
            # окно пропало -> клик сработал
            ctx["ok_dismissed"] = True

    # --------------------------------------------------------
    # SKIP — пропуск заставок/диалогов
    # --------------------------------------------------------

    if SKIP_ENABLED:

        score, center = find_best(
            gray,
            tpls[SKIP_TPL]
        )

        if score >= SKIP_THRESHOLD and center:
            return "cutscene", (
                SKIP_TPL,
                score,
                center
            )

    # --------------------------------------------------------
    # VICTORY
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

        # Кнопки ещё нет: тап по пустому месту (TAP_SPOT).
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
    # BATTLE
    # --------------------------------------------------------

    # После BATTLE! иногда появляется предупреждение о заполненном хранилище.
    # Сначала отмечаем чекбокс, затем нажимаем Start.
    if not ctx["storage_checkbox_clicked"]:
        score, center = find_best(gray, tpls[STORAGE_CHECKBOX_TPL])
        if score >= THRESHOLD and center:
            ctx["storage_checkbox_clicked"] = True
            return "other", (STORAGE_CHECKBOX_TPL, score, center)

    score, center = find_best(gray, tpls[STORAGE_START_TPL])
    if score >= THRESHOLD and center:
        ctx["storage_checkbox_clicked"] = False
        return "other", (STORAGE_START_TPL, score, center)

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
    # READY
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
    # STAGE MARKERS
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
    # EPISODE ARROW
    # --------------------------------------------------------

    if get_ocr() is not None:

        # карта: OCR читает подписи (номер эпизода и метку N-1)
        target = scan_map(gray, ctx)

        if target:
            return "other", target

    else:

        # запасной вариант без OCR: яркая стрелка
        score, center = find_arrow(gray, ctx)

        if center:
            return "other", (EPISODE_TPL, score, center)

    return "other", None


# ============================================================
# REGISTER CLICKS
# ============================================================

def record_click(ctx, name):
    """Состояние дополнительной кнопки."""

    if name == OK_TPL:

        if not ctx["ok_clicked"]:
            ctx["ok_retries"] = 0

        ctx["ok_clicked"] = True
        ctx["ok_click_time"] = time.time()
        ctx["ok_dismissed"] = False
        ctx["ok_match_count"] = 0
        ctx["ok_last_center"] = None

    elif name == STAGE_NAME:

        tries = ctx.setdefault("stage_tries", {})
        ep = ctx.get("pending_stage_ep")
        n, _ = tries.get(ep, (0, 0.0))
        tries[ep] = (n + 1, time.time())

    elif name == EPISODE_TPL:

        if ctx.get("pending_episode") is not None:
            ctx["episode"] = ctx["pending_episode"]

        # Новый эпизод: снова разрешаем поиск OK.
        ctx["ok_clicked"] = False
        ctx["ok_match_count"] = 0
        ctx["ok_last_center"] = None


# ============================================================
# DEBUG
# ============================================================

def debug_scores(gray, ctx):
    """Печатает последние баллы (без повторного поиска)."""
    t = ctx["tpls"]

    def last(tpl):
        return LAST.get(id(tpl), (0.0, None))[0]

    stage = max([last(x) for _, x in ctx["stages"]] or [0])

    return (
        f"battle={last(t[BATTLE_TPL]):.2f} "
        f"ready={last(t[READY_TPL]):.2f} "
        f"next={last(t[NEXT_TPL]):.2f} "
        f"victory={last(t[VICTORY_TPL]):.2f} "
        f"OK={last(t[OK_TPL]):.2f} "
        f"уровень={stage:.2f} "
        f"стрелка={LAST.get('arrow', (0.0, 0.0))[0]:.2f}"
        f"(белизна {LAST.get('arrow', (0.0, 0.0))[1] or 0:.0f}) "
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
    last_save = 0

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

            if DEBUG and time.time() - last_save > 10:
                # то, что реально видит скрипт (для проверки захвата)
                last_save = time.time()
                cv2.imwrite(os.path.join(BASE_DIR, "debug_frame.png"), gray)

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
