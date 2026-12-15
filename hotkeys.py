"""System-wide hotkeys (work even when the app is in the background or covered by other windows)."""
from __future__ import annotations

import sys
import threading

IS_WIN = sys.platform == "win32"
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012


class HotkeyManager:
    """bindings: {id: (vk_code, callback)}  -- all use Ctrl+Alt+<key>. Callbacks run on the hotkey thread."""

    def __init__(self, bindings: dict):
        self.bindings = bindings
        self._tid = None
        self._thread = None
        self.registered = []

    def start(self) -> None:
        if not IS_WIN:
            return
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        self._tid = kernel32.GetCurrentThreadId()
        for hid, (vk, _) in self.bindings.items():
            if user32.RegisterHotKey(None, hid, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, vk):
                self.registered.append(hid)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in self.bindings:
                try:
                    self.bindings[msg.wParam][1]()
                except Exception:
                    pass
        for hid in self.registered:
            user32.UnregisterHotKey(None, hid)

    def stop(self) -> None:
        if IS_WIN and self._tid:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
