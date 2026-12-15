"""Win32 layer: real OS-level mouse / keyboard injection (SendInput), window control, app launching.

On non-Windows platforms every function is a harmless no-op so the logic can be unit-tested anywhere.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading

IS_WIN = sys.platform == "win32"

VK_SHIFT, VK_CONTROL, VK_MENU, VK_TAB, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x12, 0x09, 0x5B, 0x5C
MEDIA = {"mute": 0xAD, "vol_down": 0xAE, "vol_up": 0xAF, "next": 0xB0, "prev": 0xB1, "stop": 0xB2, "play": 0xB3}
_EXTENDED = {0x5B, 0x5C, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3, 0x25, 0x26, 0x27, 0x28}

_ME = {"left": (0x0002, 0x0004, 0x01), "right": (0x0008, 0x0010, 0x02), "middle": (0x0020, 0x0040, 0x04)}
_WHEEL = 0x0800
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}

if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
    user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.IsZoomed.argtypes = (wintypes.HWND,)
    user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_long)
    user32.GetParent.argtypes = (wintypes.HWND,)
    user32.GetParent.restype = wintypes.HWND
    user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)

    def _send(*items) -> None:
        arr = (INPUT * len(items))(*items)
        user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))

    def _mouse(flags: int, data: int = 0):
        return INPUT(type=0, mi=MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0))

    def _key(vk: int, up: bool = False):
        flags = (0x0002 if up else 0) | (0x0001 if vk in _EXTENDED else 0)
        return INPUT(type=1, ki=KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0))


# ---------------------------------------------------------------- setup
def set_dpi_aware() -> None:
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def timer_resolution(on: bool) -> None:
    """Ask Windows for 1 ms timers so the cursor-smoothing thread really runs at ~120 Hz."""
    if IS_WIN:
        try:
            (ctypes.windll.winmm.timeBeginPeriod if on else ctypes.windll.winmm.timeEndPeriod)(1)
        except Exception:
            pass


def acquire_single_instance() -> bool:
    if not IS_WIN:
        return True
    kernel32.CreateMutexW(None, False, "Local\\GestureControlSingleInstance")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def screen_size() -> tuple:
    if IS_WIN:
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    return 1920, 1080


# ---------------------------------------------------------------- mouse
def cursor_pos() -> tuple:
    if not IS_WIN:
        return (0, 0)
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def move_cursor(x: int, y: int) -> None:
    if IS_WIN:
        user32.SetCursorPos(int(x), int(y))


def mouse_down(btn: str = "left") -> None:
    if IS_WIN:
        _send(_mouse(_ME[btn][0]))


def mouse_up(btn: str = "left") -> None:
    if IS_WIN:
        _send(_mouse(_ME[btn][1]))


def click(btn: str = "left") -> None:
    if IS_WIN:
        _send(_mouse(_ME[btn][0]), _mouse(_ME[btn][1]))


def wheel(delta: int) -> None:
    if IS_WIN and delta:
        _send(_mouse(_WHEEL, int(delta)))


def ctrl_wheel(delta: int) -> None:
    """Ctrl + wheel in one atomic batch: zooms browsers, PDF viewers, Office, image viewers, maps..."""
    if IS_WIN and delta:
        _send(_key(VK_CONTROL), _mouse(_WHEEL, int(delta)), _key(VK_CONTROL, up=True))


# ---------------------------------------------------------------- keyboard
def tap(vk: int) -> None:
    if IS_WIN:
        _send(_key(vk), _key(vk, up=True))


def media(name: str) -> None:
    vk = MEDIA.get(name)
    if vk:
        tap(vk)


def alt_tab(reverse: bool = False) -> None:
    if not IS_WIN:
        return
    import time
    _send(_key(VK_MENU))
    time.sleep(0.02)
    if reverse:
        _send(_key(VK_SHIFT))
    _send(_key(VK_TAB), _key(VK_TAB, up=True))
    time.sleep(0.03)
    if reverse:
        _send(_key(VK_SHIFT, up=True))
    _send(_key(VK_MENU, up=True))


# ---------------------------------------------------------------- windows
def _foreground():
    if not IS_WIN:
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return None if buf.value in _SHELL_CLASSES else hwnd


def window_up() -> None:
    """Maximize the active window (never touches the desktop / taskbar)."""
    hwnd = _foreground()
    if not hwnd:
        return
    style = user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
    if (style & 0x10000) and not user32.IsZoomed(hwnd):  # WS_MAXIMIZEBOX
        user32.ShowWindow(hwnd, 3)


def window_down() -> None:
    """Restore a maximized window; minimize a normal one."""
    hwnd = _foreground()
    if not hwnd:
        return
    if user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, 9)
        return
    style = user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
    if style & 0x20000:  # WS_MINIMIZEBOX
        user32.ShowWindow(hwnd, 6)


def launch(cmd: str) -> None:
    cmd = (cmd or "").strip()
    if not cmd or not IS_WIN:
        return
    try:
        if os.path.exists(cmd):
            os.startfile(cmd)  # noqa: S606 - user-configured app / file
        else:
            subprocess.Popen(f'start "" {cmd}', shell=True, creationflags=0x08000000)  # noqa: S602
    except Exception:
        pass


# ---------------------------------------------------------------- safety
def release_all() -> None:
    """Release any mouse button / modifier that might be logically stuck down."""
    if not IS_WIN:
        return
    items = []
    for btn, (_, up, vk) in _ME.items():
        if user32.GetAsyncKeyState(vk) & 0x8000:
            items.append(_mouse(up))
    for vk in (VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            items.append(_key(vk, up=True))
    if items:
        _send(*items)


# ---------------------------------------------------------------- overlays / feedback
def toplevel_hwnd(widget) -> int:
    wid = widget.winfo_id()
    return (user32.GetParent(wid) or wid) if IS_WIN else wid


def make_overlay(widget, click_through: bool = True) -> None:
    """Make a Tk toplevel never take focus and (optionally) let mouse clicks pass through it."""
    if not IS_WIN:
        return
    try:
        hwnd = toplevel_hwnd(widget)
        ex = user32.GetWindowLongW(hwnd, -20) | 0x80000 | 0x80 | 0x08000000  # LAYERED|TOOLWINDOW|NOACTIVATE
        if click_through:
            ex |= 0x20  # TRANSPARENT
        user32.SetWindowLongW(hwnd, -20, ex)
    except Exception:
        pass


def beep(kind: str = "tick") -> None:
    if not IS_WIN:
        return
    pattern = {"on": [(880, 80), (1320, 110)], "off": [(1320, 80), (660, 120)],
               "stop": [(500, 150), (400, 150), (300, 250)], "tick": [(1000, 40)]}.get(kind, [(1000, 40)])

    def _run():
        try:
            import winsound
            for f, d in pattern:
                winsound.Beep(f, d)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()
