from __future__ import annotations

import ctypes
from ctypes import wintypes
from collections import deque
import math
import random
import re
import sys
import threading
import time

from botwithus.api import (BotScript, EntityDefs, SceneObjects, Skill, Tile,
                           StopRequested, component_click, item_name, script_manifest)
from botwithus.api.interact import interact
from botwithus.api.banking import TransferAmount, WithdrawMode
from botwithus.core.walk import moves_mask

ON_FOOT = moves_mask(*range(4, 13))
HZ_MAX_STEP_S = 5.0


def distance(a, b):
    return max(abs(a.x-b.x), abs(a.y-b.y)) if a.plane == b.plane else 99999


def name_of(item):
    return (item_name(item.item_id) or "").casefold().strip()


TITLE = 'Construction'
CATEGORY = 'Construction'
SKILL = Skill.CONSTRUCTION
DESCRIPTION = 'Process logs, planks and limestone or work on an active Fort Forinthry project.'

from botwithus.api import ComponentQuery
from botwithus.api.input import KeyStroke, key_action
CON_WOODS = ("Wooden", "Oak", "Willow", "Teak", "Maple", "Acadia", "Mahogany", "Yew",
             "Magic", "Elder", "Eternal", "Limestone")
CON_LIMESTONE = 11
# search order: "eternal magic" must be seen before "magic"
CON_WOOD_WORDS = (("eternal", 10), ("elder", 9), ("acadia", 5), ("mahogany", 6),
                  ("magic", 8), ("maple", 4), ("teak", 3), ("yew", 7), ("willow", 2),
                  ("oak", 1))
CON_SAW_OPTION = "process"        # the Sawmill: "Process planks"
CON_PLANK_OPTIONS = ("process", "cut plank")   # logs -> planks only: some sawmills only offer "Cut plank"
CON_BENCH_OPTION = "construct"    # the Woodworking bench: "Construct frames"
CON_CUT_OPTION = "cut"            # the Stonecutter: "Cut stone"
CON_RADIUS = 30                   # the closest Sawmill / bench within this many tiles
CON_IDLE_S = 9.0                  # no XP for this long while a batch is going: start again
CON_OUT = {"log": "plank", "plank": "refined", "refined": "frame", "stone": "brick",
           "brick": "wall"}       # what a job makes from its input
CON_STATIONS = {"saw": ("sawmill", CON_SAW_OPTION), "bench": ("woodworking bench",
                                                              CON_BENCH_OPTION),
                "cut": ("stonecutter", CON_CUT_OPTION)}


def con_classify(name: str):
    """(wood index, kind) of an item name ("Willow logs", "Oak plank", "Refined maple
    planks", "Teak frame"), None when it is none of these."""
    text = (name or "").casefold().strip()
    if not text:
        return None
    if text in ("limestone", "limestone brick", "limestone bricks", "stone wall segment",
                "stone wall segments"):
        return CON_LIMESTONE, ("stone" if text == "limestone" else
                               "brick" if "brick" in text else "wall")
    if text.startswith("refined"):
        kind, rest = "refined", text[7:]
    elif text.endswith(" frame") or text == "frame":
        kind, rest = "frame", text[:-5]
    elif text.endswith(" planks") or text.endswith(" plank") or text in ("plank", "planks"):
        kind, rest = "plank", text.rsplit("plank", 1)[0]
    elif text.endswith(" logs") or text == "logs":
        kind, rest = "log", text[:-4]
    else:
        return None
    for word, index in CON_WOOD_WORDS:
        if word in rest:
            return index, kind
    rest = rest.replace("planks", "").replace("plank", "").strip()
    if rest in ("", "wooden"):
        return 0, kind
    return None
MARK_RECT_KEYS = (("screen_x", "screen_y", "width", "height"),
                  ("screen_x", "screen_y", "w", "h"),
                  ("abs_x", "abs_y", "width", "height"),
                  ("x", "y", "width", "height"), ("x", "y", "w", "h"))
def component_point(data):
    """A point inside a visible component. Ignore missing, off-screen or empty bounds."""
    if not isinstance(data, dict) or not data.get("visible_global", True):
        return None
    for keys in MARK_RECT_KEYS:
        x, y, width, height = (data.get(key) for key in keys)
        if all(type(v) is int for v in (x, y, width, height)):
            if x < 0 or y < 0 or width <= 0 or height <= 0:
                return None
            return x + width // 2, y + height // 2
    return None


JOBS = [(f"{wood} · {name}",i,steps) for i,wood in enumerate(CON_WOODS[:11])
        for name,steps in (("Logs to planks",("log",)),("Planks to refined",("plank",)),
                           ("Refined to frames",("refined",)),("Logs to frames",("log","plank","refined")))]
JOBS += [("Limestone bricks",11,("stone",)),("Stone wall segments",11,("brick",)),
         ("Fort · active building hotspots",None,())]
METHODS = [j[0] for j in JOBS]
SIZES = (1, 2, 5, 10, 25, 50)
OPTION = "Loads · 1"
HINT = "Start at the Fort workshop with the bank open."
COST = {"log":1,"plank":4,"refined":3,"stone":1,"brick":1}


def colour(hexcode):
    return int.from_bytes(bytes.fromhex(hexcode), "little")


WIDTH, HEIGHT = 460, 466
BG, TEXT, MUTED, CARD, ACTIVE, GREEN, GOLD = map(
    colour, ("101A23", "EFF6FA", "B5C9D4", "1D2D3C", "19494B", "75E3C3", "FFD184"))
TOGGLE_RECT = (18, 409, 442, 450)


def hz_lognormal(median: float, sigma: float, low: float, high: float, rng=random) -> float:
    """Right-skewed like human timings: most values near the median, a few far above it."""
    return min(max(median * math.exp(rng.gauss(0.0, sigma)), low), high)

class Persona:
    """How this session's player behaves. Drawn again for every session."""

    def __init__(self, **values) -> None:
        self.speed = 1.0                # every delay is this much longer (>1) or shorter
        self.sigma = 0.10               # spread of the delays (log scale)
        self.outlier_p = 0.008          # chance that a delay of 0.3 s or more is a long, distracted one
        self.outlier_x = 3.0            # how long such a delay can get, times normal
        self.fatigue_h = 0.02           # slower by this much per hour of the session (up to 22%)
        self.react_s = 0.9              # median time to notice something (full backpack, low health)
        self.react_sigma = 0.5
        self.micro_gap_s = 240.0        # median time between micro-pauses
        self.micro_len_s = 8.0          # median length of one
        self.long_pause_p = 0.08        # chance that a pause is a long one (40-150 s)
        for key, value in values.items():
            setattr(self, key, value)
class Humanizer:
    """Space actions and short rests independently per session."""

    def __init__(self, rng=None) -> None:
        self.rng = rng or random
        self.enabled = False
        self.safe = False
        self.persona = Persona()
        self.session_s = 0.0
        self.micro_in: float | None = None
        self.micro_until = 0.0            # monotonic end of the pause in progress
        self.recent: deque = deque(maxlen=60)
        self.stats = {"shaped": 0, "outliers": 0, "lags": 0, "lag_total": 0.0, "pauses": 0, "pause_total": 0.0,
                      "radius": 0, "breaks": 0}
        self.last = {"factor": 1.0, "outlier": None, "lag": None, "pause": None, "break": None}

    @property
    def active(self) -> bool:
        return self.enabled

    def fatigue(self) -> float:
        return 1.0 + min(0.22, self.persona.fatigue_h * self.session_s / 3600.0)

    def factor(self, pct: float = 0.05, value: float | None = None) -> float:
        """One delay multiplier: log-normal noise x persona speed x tiredness, rarely a long one.
        ``value`` is unused (the callers mix seconds and milliseconds): a long delay is at most x3."""
        p = self.persona
        sigma = max(p.sigma, 0.58 * pct)
        f = math.exp(self.rng.gauss(0.0, sigma)) * p.speed * self.fatigue()
        if not self.safe and self.rng.random() < p.outlier_p:
            extra = self.rng.uniform(1.5, p.outlier_x)
            if extra > f:
                f = extra
                self.stats["outliers"] += 1
                self.last["outlier"] = (round(f, 2), time.time())
        f = min(max(f, 0.6), 3.0)
        self.stats["shaped"] += 1
        self.last["factor"] = f
        self.recent.append(f)
        return f

    def _micro_gap(self) -> float:
        return hz_lognormal(self.persona.micro_gap_s, 0.55, 45.0, 1500.0, self.rng)

    def micro_tick(self, playing: bool, dt: float) -> float:
        """Seconds of a micro-pause that is due now, else 0. Counted in play time only."""
        if not self.enabled or self.safe or not playing:
            return 0.0
        if self.micro_in is None:
            self.micro_in = self._micro_gap()
        self.micro_in -= min(max(dt, 0.0), HZ_MAX_STEP_S)
        if self.micro_in > 0:
            return 0.0
        self.micro_in = self._micro_gap()
        p = self.persona
        if self.rng.random() < p.long_pause_p:
            length = self.rng.uniform(40.0, 150.0)
        else:
            length = hz_lognormal(p.micro_len_s, 0.6, 2.0, 35.0, self.rng)
        self.stats["pauses"] += 1
        self.stats["pause_total"] += length
        self.last["pause"] = (round(length, 1), time.time())
        return length


class ControlWindow:
    """A small always-on-top Windows window: Start/Pause and live statistics.

    Runs its own message loop on a separate thread. The button callbacks must only
    set flags. Closing the window counts as Stop.
    """

    _WM_DESTROY, _WM_CLOSE, _WM_SETFONT, _WM_COMMAND = 0x0002, 0x0010, 0x0030, 0x0111
    _WM_QUIT_SCRIPT = 0x8001              # private: close without calling on_stop
    _WM_PAINT, _WM_ERASEBKGND, _WM_LBUTTONUP = 0x000F, 0x0014, 0x0202

    def __init__(self, on_toggle, on_stop, choices, on_select, selected=-1) -> None:
        self.choices = choices
        self.page = 0
        self.selected = selected
        self.on_select = on_select
        self.on_toggle = on_toggle
        self.on_stop = on_stop
        self.hwnd = None
        self.error: Exception | None = None
        self.data: dict = {}
        self.running = False
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def open(self) -> bool:
        if sys.platform != "win32":
            return False
        self._thread.start()
        self._ready.wait(3)
        return bool(self.hwnd)

    def update(self, data: dict, running: bool) -> None:
        if not self.hwnd or (data == self.data and running == self.running):
            return
        self.data, self.running = data, running
        self._user32.InvalidateRect(self.hwnd, None, False)

    def close(self) -> None:
        if self.hwnd:
            self._user32.PostMessageW(self.hwnd, self._WM_QUIT_SCRIPT, 0, 0)
            self._thread.join(2)

    def _run(self) -> None:
        try:
            self._build_and_pump()
        except Exception as exc:          # reported by the script thread
            self.error = exc
        finally:
            self.hwnd = None
            self._ready.set()

    def _build_and_pump(self) -> None:
        user32 = self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        lresult = wintypes.LPARAM
        wndproc_type = ctypes.WINFUNCTYPE(lresult, wintypes.HWND, wintypes.UINT,
                                          wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", wndproc_type),
                        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR),
                        ("lpszClassName", wintypes.LPCWSTR)]

        def declare(func, restype, *argtypes):
            func.restype, func.argtypes = restype, list(argtypes)

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [("hdc", wintypes.HDC), ("fErase", wintypes.BOOL),
                        ("rcPaint", wintypes.RECT), ("fRestore", wintypes.BOOL),
                        ("fIncUpdate", wintypes.BOOL),
                        ("rgbReserved", ctypes.c_byte * 32)]

        handle, number, hdc = wintypes.HANDLE, ctypes.c_int, wintypes.HDC
        prect = ctypes.POINTER(wintypes.RECT)
        declare(kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
        declare(gdi32.GetStockObject, handle, number)
        declare(gdi32.CreateSolidBrush, handle, wintypes.DWORD)
        declare(gdi32.CreateFontW, handle, number, number, number, number, number,
                *([wintypes.DWORD] * 8), wintypes.LPCWSTR)
        declare(gdi32.SelectObject, handle, hdc, handle)
        declare(gdi32.DeleteObject, wintypes.BOOL, handle)
        declare(gdi32.CreateCompatibleDC, hdc, hdc)
        declare(gdi32.CreateCompatibleBitmap, handle, hdc, number, number)
        declare(gdi32.DeleteDC, wintypes.BOOL, hdc)
        declare(gdi32.BitBlt, wintypes.BOOL, hdc, number, number, number, number,
                hdc, number, number, wintypes.DWORD)
        declare(gdi32.RoundRect, wintypes.BOOL, hdc, *([number] * 6))
        declare(gdi32.SetBkMode, number, hdc, number)
        declare(gdi32.SetTextColor, wintypes.DWORD, hdc, wintypes.DWORD)
        declare(user32.FillRect, number, hdc, prect, handle)
        declare(user32.DrawTextW, number, hdc, wintypes.LPCWSTR, number, prect,
                wintypes.UINT)
        declare(user32.BeginPaint, hdc, wintypes.HWND, ctypes.POINTER(PAINTSTRUCT))
        declare(user32.EndPaint, wintypes.BOOL, wintypes.HWND,
                ctypes.POINTER(PAINTSTRUCT))
        declare(user32.InvalidateRect, wintypes.BOOL, wintypes.HWND, prect,
                wintypes.BOOL)
        declare(user32.AdjustWindowRectEx, wintypes.BOOL, prect, wintypes.DWORD,
                wintypes.BOOL, wintypes.DWORD)
        declare(user32.LoadCursorW, wintypes.HANDLE, wintypes.HINSTANCE, ctypes.c_void_p)
        declare(user32.RegisterClassW, wintypes.ATOM, ctypes.POINTER(WNDCLASSW))
        declare(user32.UnregisterClassW, wintypes.BOOL, wintypes.LPCWSTR,
                wintypes.HINSTANCE)
        declare(user32.CreateWindowExW, wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR,
                wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                wintypes.HINSTANCE, wintypes.LPVOID)
        declare(user32.DefWindowProcW, lresult, wintypes.HWND, wintypes.UINT,
                wintypes.WPARAM, wintypes.LPARAM)
        declare(user32.SendMessageW, lresult, wintypes.HWND, wintypes.UINT,
                wintypes.WPARAM, wintypes.LPARAM)
        declare(user32.PostMessageW, wintypes.BOOL, wintypes.HWND, wintypes.UINT,
                wintypes.WPARAM, wintypes.LPARAM)
        declare(user32.DestroyWindow, wintypes.BOOL, wintypes.HWND)
        declare(user32.PostQuitMessage, None, ctypes.c_int)
        declare(user32.GetMessageW, wintypes.BOOL, ctypes.POINTER(wintypes.MSG),
                wintypes.HWND, wintypes.UINT, wintypes.UINT)
        declare(user32.TranslateMessage, wintypes.BOOL, ctypes.POINTER(wintypes.MSG))
        declare(user32.DispatchMessageW, lresult, ctypes.POINTER(wintypes.MSG))

        fonts: dict[str, int] = {}

        def font_of(key):
            height, weight = {"small": (-12, 400), "label": (-11, 700),
                              "body": (-14, 400), "bold": (-14, 700),
                              "big": (-28, 700)}[key]
            if key not in fonts:       # 5 = ClearType
                fonts[key] = gdi32.CreateFontW(height, 0, 0, 0, weight, 0, 0, 0,
                                               1, 0, 0, 5, 0, "Segoe UI")
            return fonts[key]

        def box(dc, rect, colour, radius=10):
            brush = gdi32.CreateSolidBrush(colour)
            old_brush = gdi32.SelectObject(dc, brush)
            old_pen = gdi32.SelectObject(dc, gdi32.GetStockObject(8))    # no outline
            gdi32.RoundRect(dc, rect[0], rect[1], rect[2] + 1, rect[3] + 1,
                            radius, radius)
            gdi32.SelectObject(dc, old_brush)
            gdi32.SelectObject(dc, old_pen)
            gdi32.DeleteObject(brush)

        def text(dc, value, rect, font="body", colour=TEXT, align=0):
            old = gdi32.SelectObject(dc, font_of(font))
            gdi32.SetTextColor(dc, colour)
            # single line, vertically centred, no "&" handling, "..." when too long
            user32.DrawTextW(dc, value, -1, ctypes.byref(wintypes.RECT(*rect)),
                             align | 0x4 | 0x20 | 0x800 | 0x8000)
            gdi32.SelectObject(dc, old)
        def render(dc):
            data = self.data
            background = gdi32.CreateSolidBrush(BG)
            user32.FillRect(dc, ctypes.byref(wintypes.RECT(0, 0, WIDTH, HEIGHT)), background)
            gdi32.DeleteObject(background)
            gdi32.SetBkMode(dc, 1)
            text(dc, TITLE, (18, 8, 440, 46), "big")
            text(dc, "SELECT METHOD" if not self.running else "ACTIVE METHOD",
                 (20, 42, 320, 63), "label", GREEN)
            text(dc, f"{self.page+1} / {(len(self.choices)+3)//4}", (305,42,438,63), "label", MUTED, 2)
            for i, method in enumerate(self.choices[self.page*4:self.page*4+4]):
                top = 72+40*i
                selected = i+self.page*4 == self.selected
                box(dc, (18,top,442,top+35), ACTIVE if selected else CARD)
                text(dc, "●" if selected else "○", (30,top,50,top+35), "bold", GREEN)
                text(dc, method, (55,top,435,top+35), "body")
            for i,label in enumerate(("Previous",data.get("option",OPTION),"Next")):
                x = (18,129,337)[i]
                right = (123,331,442)[i]
                box(dc, (x,237,right,271), CARD)
                text(dc, label, (x,237,right,271), "body", MUTED if self.running else GREEN, 1)
            text(dc, data.get("hint",HINT), (19,275,442,308), "body", GOLD)
            box(dc, (18, 316, 442, 397), CARD)
            text(dc, data.get("status", "Select a method and press Start"),
                 (29, 320, 433, 346), "bold", GREEN if self.running else GOLD)
            text(dc, data.get("detail", "Choose a method."),
                 (29, 345, 433, 368), "body", TEXT)
            text(dc, data.get("stats", ""), (29, 369, 433, 393), "body", MUTED)
            box(dc, TOGGLE_RECT, GOLD if self.running else GREEN)
            text(dc, "Pause" if self.running else data.get("button", "Start"),
                 TOGGLE_RECT, "bold", BG, 1)

        def paint(hwnd):
            """Draw off screen first, then copy in one go (no flicker)."""
            info = PAINTSTRUCT()
            screen = user32.BeginPaint(hwnd, ctypes.byref(info))
            memory = gdi32.CreateCompatibleDC(screen)
            bitmap = gdi32.CreateCompatibleBitmap(screen, WIDTH, HEIGHT)
            old = gdi32.SelectObject(memory, bitmap)
            try:
                render(memory)
                gdi32.BitBlt(screen, 0, 0, WIDTH, HEIGHT, memory, 0, 0, 0x00CC0020)
            except Exception as exc:          # logged by the script thread
                self.error = exc
            finally:
                gdi32.SelectObject(memory, old)
                gdi32.DeleteObject(bitmap)
                gdi32.DeleteDC(memory)
                user32.EndPaint(hwnd, ctypes.byref(info))

        def inside(rect, x, y):
            return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]

        def wndproc(hwnd, message, wparam, lparam):
            if message == self._WM_PAINT:
                paint(hwnd)
                return 0
            if message == self._WM_ERASEBKGND:
                return 1
            if message == self._WM_LBUTTONUP:
                x, y = lparam & 0xFFFF, (lparam >> 16) & 0xFFFF
                if inside(TOGGLE_RECT, x, y):
                    self.on_toggle()
                elif not self.running:
                    if 237 <= y <= 271:
                        if 18 <= x <= 123:
                            self.page = (self.page-1) % ((len(self.choices)+3)//4)
                        elif 337 <= x <= 442:
                            self.page = (self.page+1) % ((len(self.choices)+3)//4)
                        elif 129 <= x <= 331:
                            self.on_select(-1)
                    for i in range(4):
                        index = self.page*4+i
                        if index < len(self.choices) and inside((18,72+40*i,442,107+40*i),x,y):
                            self.on_select(index)
                user32.InvalidateRect(hwnd,None,False)
                return 0
            elif message == self._WM_CLOSE:
                self.on_stop()
                user32.DestroyWindow(hwnd)
                return 0
            elif message == self._WM_QUIT_SCRIPT:
                user32.DestroyWindow(hwnd)
                return 0
            elif message == self._WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)

        instance = kernel32.GetModuleHandleW(None)
        name = "SkillWindow%d" % id(self)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc = wndproc_type(wndproc)
        wc.hInstance = instance
        wc.hCursor = user32.LoadCursorW(None, 32512)       # arrow
        wc.lpszClassName = name
        if not user32.RegisterClassW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())

        # title bar with close and minimise, visible, children not painted over
        style = 0x10CA0000 | 0x02000000
        outer = wintypes.RECT(0, 0, WIDTH, HEIGHT)
        user32.AdjustWindowRectEx(ctypes.byref(outer), style, False, 0x8)
        window = user32.CreateWindowExW(0x8, name, TITLE, style, 60, 60,
                                        outer.right - outer.left,
                                        outer.bottom - outer.top,
                                        None, None, instance, None)        # 0x8 = topmost
        if not window:
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = window
        self._ready.set()

        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        user32.UnregisterClassW(name, instance)
        for created in fonts.values():
            gdi32.DeleteObject(created)


class Hold(Exception):
    """Wait for the player to correct a specific condition."""


@script_manifest(name='Construction', version="1.0", description='Process logs, planks and limestone or work on an active Fort Forinthry project.', category='Construction')
class Trainer(BotScript):
    def on_start(self, ctx):
        self.ctx, self.game = ctx, ctx.game
        self.defs = EntityDefs()
        self.timer = Humanizer(random.Random())
        self.timer.enabled = True
        self.running = self.closed = self.mark = self.cancel_due = False
        self.method = self.revision = self.limit_index = 0
        self.loaded = -1
        self.bank_tile = self.route = None
        self.started = False
        self.last = time.monotonic()
        self.until = self.elapsed = self.xp = self.errors = 0
        self.status, self.detail = "Ready", HINT
        self.window = ControlWindow(self.toggle, self.stop, METHODS, self.choose, 0)
        if not self.window.open():
            ctx.log.warn("Window unavailable: %s", self.window.error)
            self.closed = True
        self.refresh()

    def choose(self, i):
        if self.running or self.closed:
            return
        if i == -1:
            self.option()
        elif i != self.method:
            self.window.selected = self.method = i
            self.revision += 1
            self.started = False
            self.detail = "Press Start for the new method."
        self.status = METHODS[self.method]

    def toggle(self):
        if self.closed or self.mark:
            return
        self.running = not self.running
        if not self.running:
            self.cancel_due = True
            self.status = "Paused"

    def stop(self):
        self.running, self.closed = False, True

    def on_stop(self):
        self.stop()
        try:
            self._cancel_walk()
        finally:
            self.window.close()

    def refresh(self):
        rate = f"{round(self.xp*3600/self.elapsed):,} XP/h" if self.elapsed >= 30 else "XP/h after 30s"
        self.window.update(dict(status=self.status, detail=self.detail,
            hint=self.hint(), option=self.option_label(),
            stats=f"{self.count()}   ·   {self.xp:,} XP   ·   {rate}",
            button="Resume" if self.started else "Start"), self.running)

    def _pause(self, reason):
        self.status, self.detail = "Check setup", str(reason)
        self.running = False
        self.cancel_due = True
        self.waiting = None
        self.ctx.log.warn("%s paused: %s", TITLE, reason)
        return 800

    def wait(self, reason, seconds=15):
        if not self.waiting or self.waiting[0] != reason:
            self.waiting = reason, self.now+seconds
        if self.now >= self.waiting[1]:
            raise Hold(reason)
        self.detail = reason

    def _cancel_walk(self):
        if self.route is not None:
            self.ctx.navigation.cancel()
            self.route = None

    def allowed(self):
        if not self.running or self.closed or self.cancel_due or self.ctx.stopping or self.loaded != self.revision:
            return False
        snap = self.ctx.snapshot()
        me = snap.self_player
        return (snap.game_state == 30 and me.has_tile and not me.moving
                and me.tile == self.me.tile and not snap.is_interface_open(1265)
                and not self.game.target_mode().active)

    def action(self, text, send, event=None, timeout=14):
        if not self.allowed():
            return False
        self.waiting = None
        self.detail = text
        if event:
            self.pending = event, self.now+timeout, text
        if send() is False:
            self.pending = None
            raise Hold(text + " refused. Check and resume.")
        self.ctx.log.info("%s: %s", TITLE, text)
        return True

    def _walk(self, tile, radius=3):
        if distance(self.me.tile, tile) <= radius:
            return True
        if self.route:
            return None
        nav = self.ctx.navigation
        if not nav or not nav.has_progress or distance(self.me.tile,tile)>250:
            return False
        if self.last_goal != tile:
            self.last_goal, self.tries = tile, 0
        if self.tries >= 3:
            self.tries = 0
            return False
        if self.action("Walking", lambda: nav.start(tile,radius=radius,disabled_moves=ON_FOOT)):
            self.route = tile,radius,self.now+130
            self.tries += 1
        return None

    def poll(self):
        tile,radius,end = self.route
        self.detail = "Walking · %d tiles away" % distance(self.me.tile,tile)
        if distance(self.me.tile,tile) <= radius:
            self._cancel_walk()
            self.tries = 0
        elif self.now >= end:
            self._cancel_walk()
        else:
            result = self.ctx.navigation.wait(300)
            if result is None or not result.is_running:
                self.route = None

    def on_loop(self):
        if self.closed or self.ctx.stopping or not self.window.hwnd:
            return -1
        self.now = time.monotonic()
        dt, self.last = max(0,self.now-self.last),self.now
        try:
            if self.cancel_due:
                self._cancel_walk()
                self.cancel_due = False
            if not self.running and not self.mark:
                return 300
            self.snap = self.ctx.snapshot()
            self.me = self.snap.self_player
            if self.snap.game_state != 30 or not self.me.has_tile:
                self.mark = False
                raise Hold("Log in and check your location before resuming.")
            self.bank = self.game.bank()
            if self.mark:
                self.mark = False
                if not self.bank.is_open() or self.me.moving:
                    raise Hold("Open a nearby bank before marking it.")
                self.bank_tile = self.me.tile
                self.status, self.detail = "Bank marked", "Close the bank and walk to the work site."
                return 400
            self.pack = self.game.backpack().view()
            stat = next((v for v in self.me.skills or () if v.type_id == SKILL),None)
            if not self.pack.present or not stat:
                self.detail = "Waiting for backpack and levels."
                return 900
            if self.loaded != self.revision:
                revision = self.revision
                self.last_goal = self.pending = self.waiting = None
                self.tries = self.elapsed = self.xp = 0
                self.last_xp = stat.experience
                self.reset()
                self.loaded = revision
            if self.cancel_due or not self.running or self.loaded != self.revision:
                return 300
            self.started = True
            self.elapsed += min(dt,5)
            self.timer.session_s = self.elapsed
            if stat.experience > self.last_xp:
                self.xp += stat.experience-self.last_xp
                self.last_xp = stat.experience
                self.attempts = 0
                self.gain = self.now
            if self.route:
                self.poll()
                return 450
            if self.now < self.until:
                return 250
            if self.me.moving:
                self.detail = "Waiting for movement to finish."
                return 450
            if self.snap.is_interface_open(1265) or self.game.target_mode().active:
                self.wait("Close shop or clear the selected item.")
                return 850
            if any(self.snap.is_interface_open(i) for i in (1184,1186,1189,1191)):
                self.wait("Finish the dialogue and resume.")
                return 850
            pause = self.timer.micro_tick(True,self.now-getattr(self,"last_check",self.now))
            self.last_check = self.now
            if pause and not self.pending and self.me.animation_id == -1 and self.can_rest():
                self.until = self.now+pause
                self.detail = "Short rest · %d seconds" % math.ceil(pause)
                return 450
            self.until = self.now + max(1.25,1.55*self.timer.factor())
            delay = self.step(stat.actual_level)
            if delay:
                self.until = max(self.until,self.now+delay/1000)
            self.errors = 0
        except StopRequested:
            raise
        except Hold as exc:
            self._pause(str(exc))
        except Exception as exc:
            self.errors += 1
            self.ctx.log.warn("%s: %s",TITLE,exc)
            self.detail = "Waiting for the client."
            if self.errors >= 4:
                self.errors = 0
                self._pause("Check the client and resume.")
            return 1800
        finally:
            self.refresh()
        return 350

    def option(self):
        if not JOBS[self.method][2]:
            return
        self.limit_index = (self.limit_index+1) % len(SIZES)
        self.revision += 1
        self.started = False
        self.detail = "New order · open the workshop bank."

    def option_label(self):
        return "Active project" if not JOBS[self.method][2] else "Loads · %d" % SIZES[self.limit_index]

    def count(self):
        return "%d loads" % getattr(self,"done",0) if JOBS[self.method][2] else "Fort"

    def hint(self):
        return HINT if JOBS[self.method][2] else "Start your blueprint and stand by its hotspots."

    def can_rest(self):
        return self.phase=="load"

    def reset(self):
        self.label,self.wood,self.steps = JOBS[self.method]
        self.done = self.index = self.cursor = self.attempts = self.last_click = 0
        self.hot = self.bank_tile = None
        self.phase = "load"
        self.total_loads = SIZES[self.limit_index]
        self.status = self.label

    def items(self,view,kind):
        return [i for i in view.occupied() if con_classify(name_of(i))==(self.wood,kind)]

    def amount(self,kind):
        return sum(i.quantity for i in self.items(self.pack,kind))

    def step(self, level):
        self.status = self.label
        if not self.steps:
            return self.build()
        if self.pending:
            return self.receipt()
        if self.me.animation_id != -1 or self.snap.is_interface_open(1251):
            return self.wait("Waiting for production to finish",160)
        if self.bank.is_open():
            if self.phase not in ("load","deposit"):
                return self.wait("Close the bank to process this load.")
            return self.banking()
        if self.phase in ("deposit","load"):
            if not self.bank_tile:
                raise Hold("Open the workshop bank to begin.")
            if distance(self.me.tile,self.bank_tile)>3:
                if self._walk(self.bank_tile,2) is False:
                    raise Hold("Return to the workshop bank.")
                return
            return self.action("Opening bank",self.bank.open,("open",))
        source = self.steps[self.index]
        if self.amount(source)<COST[source]:
            raise Hold("Check materials before continuing.")
        if self.snap.is_interface_open(1370):
            return self.make(source)
        station,verbs = {"log":("sawmill",("process","cut plank")),
                         "plank":("sawmill",("process",)),
                         "refined":("woodworking bench",("construct",)),
                         "stone":("stonecutter",("cut",)),
                         "brick":("stonecutter",("cut",))}[source]
        for obj in self.scene(30):
            if station not in (self.defs.name(obj) or "").casefold():
                continue
            verb = next((v for v in self.defs.options(obj) or () if v and v.casefold().startswith(verbs)),None)
            if verb:
                return self.action("Opening "+station,lambda:interact(self.game,obj,verb,self.defs),
                                   ("station",source,self.amount(source),self.amount(CON_OUT[source])),25)
        self.wait("Move closer to the "+station+".")

    def scene(self,radius):
        objects = SceneObjects(self.snap).on_plane(self.me.tile.plane).within(self.me.tile,radius).all()
        return sorted((o for o in objects if not o.hidden and not getattr(o,"deleted",False)),
                      key=lambda o:distance(o.tile,self.me.tile))

    def banking(self):
        if not self.bank_tile:
            self.bank_tile = self.me.tile
        stock = self.bank.view()
        if not stock.present:
            return self.wait("Reading the bank.")
        if self.phase=="deposit":
            output = CON_OUT[self.steps[-1]]
            items = self.items(self.pack,output)
            if not items:
                raise Hold("Finished product missing. Check the backpack.")
            ident = items[0].item_id
            return self.action("Banking "+output,lambda:self.bank.deposit(ident),
                               ("deposit",ident,self.pack.count(ident),stock.count(ident)))
        if self.bank.withdraw_mode()!=WithdrawMode.ITEM:
            raise Hold("Set bank withdrawals to Item mode.")
        source = self.steps[0]
        if any(self.amount(CON_OUT[k]) for k in self.steps):
            raise Hold("Bank existing products and intermediate items.")
        items = self.items(stock,source)
        have = self.amount(source)
        available = stock.count(items[0].item_id) if items else 0
        per = 12 if len(self.steps)==3 else COST[source]
        cap = min(have+self.pack.free_slots(),have+available,28)
        needed = (cap//per)*per
        if not needed or have>needed:
            raise Hold(f"Need space and at least {per} {source} items.")
        if have==needed:
            return self.action("Closing bank", self.bank.close, ("close",))
        left = needed-have
        n,mode = ((left,TransferAmount.ALL) if left==available else (10,TransferAmount.TEN) if left>=10
                  else (5,TransferAmount.FIVE) if left>=5 else (1,TransferAmount.ONE))
        ident = items[0].item_id
        self.action(f"Taking {n} {source}",lambda:self.bank.withdraw(ident,mode),
                    ("take",ident,self.pack.count(ident)+n,available-n))

    def shown(self):
        data = self.game.component(1370,13) or {}
        return con_classify(re.sub("<[^>]+>","",str(data.get("text") or "")).strip())

    def make(self,source):
        want = self.wood,CON_OUT[source]
        if self.shown()!=want:
            slots = []
            for iface in (1370,1371):
                if not self.snap.is_interface_open(iface):
                    continue
                for node in ComponentQuery(self.game,iface).visible().all():
                    if node.sub<0:
                        continue
                    op = next((v for v in node.options() if v.casefold().startswith("select")),None)
                    if op:
                        slots.append((node,op))
            if self.cursor>=min(60,len(slots)):
                self.cursor = 0
                raise Hold("Select the correct recipe and resume.")
            node,op = slots[self.cursor]
            if self.action("Selecting "+want[1],lambda:node.interact(op)):
                self.cursor += 1
            return
        def start():
            if self.bank.is_open() or self.shown()!=want or not self.allowed():
                return False
            point = component_point(self.game.component(1370,30))
            if source=="plank" and point:
                self.game.send_click(*point)
            else:
                self.game.queue_action(key_action(1370,27,KeyStroke.character(" "),-1))
        self.action("Making "+want[1],start,("work",source,self.amount(source),self.amount(want[1])),145)

    def receipt(self):
        event,end,text = self.pending
        kind,*args = event
        self.detail = "Checking · "+text
        ok = False
        if kind=="open":
            ok = self.bank.is_open()
        elif kind=="close":
            ok = not self.bank.is_open()
            if ok:
                self.phase = "make"
        elif kind in ("take","deposit"):
            ident,count,before = args
            stock = self.bank.view()
            if kind=="take":
                ok = stock.present and self.pack.count(ident)==count and stock.count(ident)==before
            else:
                ok = stock.present and not self.pack.count(ident) and stock.count(ident)>=before+count
                if ok:
                    self.done += 1
                    self.index,self.phase = 0,"load"
                    if self.done>=self.total_loads:
                        self.running = self.started = False
                        self.revision += 1
                        self.status,self.detail = "Complete","Output banked. Press Start for a new order."
        else:
            source,raw,output = args
            left = self.amount(source)
            if left<raw and self.amount(CON_OUT[source])>output:
                if not self.snap.is_interface_open(1251) and self.me.animation_id==-1:
                    ok = True
                    self.cursor = 0
                    if left<COST[source]:
                        self.index += 1
                        if self.index==len(self.steps):
                            self.phase = "deposit"
            elif kind=="station" and self.snap.is_interface_open(1370):
                ok = True
        if ok:
            self.pending = None
        elif self.now>=end:
            self.pending = None
            raise Hold(text+" unconfirmed. Check before resuming.")

    def build(self):
        if self.bank.is_open():
            return self.wait("Close the bank and approach your project.")
        spots = []
        for obj in self.scene(45):
            name = (self.defs.name(obj) or "").casefold()
            if "hotspot" in name or "construction" in name:
                verb = next((v for v in self.defs.options(obj) or () if v and v.casefold().startswith("build")),None)
                if verb:
                    spots.append(("optimal" not in name,obj,verb))
        if not spots:
            return self.wait("No hotspots. Check if the project is complete.",12)
        _,obj,verb = min(spots,key=lambda x:x[0])
        if self.hot == obj.tile and self.me.animation_id!=-1:
            return self.wait("Building at the current hotspot",150)
        if self.now-self.last_click<6:
            return
        if self.attempts>=5:
            self.attempts = 0
            raise Hold("Check the active blueprint and materials.")
        if self.action("Building",lambda:interact(self.game,obj,verb,self.defs)):
            self.hot,self.last_click = obj.tile,self.now
            self.attempts += 1
