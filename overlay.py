"""Click-through, never-focused overlays: a tiny status HUD and the app-launcher menu."""
from __future__ import annotations

import tkinter as tk

import winput

BG, FG, ACCENT, DIM = "#14171f", "#e8ecf4", "#3b82f6", "#8a93a6"


class HUD:
    """Small pill at the top-centre of the screen showing the live gesture / last action."""

    def __init__(self, root: tk.Misc):
        self.root = root
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.88)
        self.win.configure(bg=BG)
        self.lbl = tk.Label(self.win, text="", bg=BG, fg=FG, font=("Segoe UI", 11, "bold"), padx=16, pady=6)
        self.lbl.pack()
        self.win.withdraw()
        self._styled = False
        self._shown = False
        self._text = ""

    def show(self, text: str, color: str = FG) -> None:
        if text != self._text:
            self._text = text
            self.lbl.configure(text=text, fg=color)
            self.win.update_idletasks()
            w = self.win.winfo_reqwidth()
            sw = self.win.winfo_screenwidth()
            self.win.geometry(f"+{(sw - w) // 2}+10")
        if not self._shown:
            self.win.deiconify()
            self._shown = True
            if not self._styled:
                self.win.update_idletasks()
                winput.make_overlay(self.win, click_through=True)
                self._styled = True

    def hide(self) -> None:
        if self._shown:
            self.win.withdraw()
            self._shown = False
            self._text = ""


class LauncherOverlay:
    HINTS = ["1 finger", "2 fingers", "3 fingers", "4 fingers, thumb in", "open palm"]

    def __init__(self, root: tk.Misc):
        self.root = root
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.95)
        self.win.configure(bg=BG)
        tk.Label(self.win, text="Open an app", bg=BG, fg=FG, font=("Segoe UI", 15, "bold"),
                 padx=24, pady=(14)).pack(fill="x")
        self.rows = []
        for i in range(5):
            row = tk.Frame(self.win, bg=BG)
            row.pack(fill="x", padx=14, pady=3)
            badge = tk.Label(row, text=str(i + 1), bg="#232938", fg=FG, width=3,
                             font=("Segoe UI", 14, "bold"))
            badge.pack(side="left", padx=(0, 10), ipady=4)
            name = tk.Label(row, text="", bg=BG, fg=FG, font=("Segoe UI", 14), anchor="w", width=18)
            name.pack(side="left")
            hint = tk.Label(row, text=self.HINTS[i], bg=BG, fg=DIM, font=("Segoe UI", 10), anchor="e", width=18)
            hint.pack(side="right")
            self.rows.append((row, badge, name, hint))
        self.bar = tk.Canvas(self.win, height=6, bg="#232938", highlightthickness=0)
        self.bar.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(self.win, text="Hold the gesture to choose  -  fist = cancel", bg=BG, fg=DIM,
                 font=("Segoe UI", 10), pady=8).pack()
        self.win.withdraw()
        self._styled = False
        self._open = False

    def open(self, items: list) -> None:
        for i, (_, _, name, _) in enumerate(self.rows):
            name.configure(text=items[i] if i < len(items) and items[i] else "(empty)")
        self.hover(None, 0.0)
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry(f"+{(sw - w) // 2}+{(sh - h) // 3}")
        self.win.deiconify()
        self._open = True
        if not self._styled:
            self.win.update_idletasks()
            winput.make_overlay(self.win, click_through=True)
            self._styled = True

    def hover(self, sel, prog: float) -> None:
        for i, (row, badge, name, hint) in enumerate(self.rows):
            on = sel == i + 1
            col = ACCENT if on else BG
            row.configure(bg=col)
            name.configure(bg=col)
            hint.configure(bg=col)
            badge.configure(bg="#ffffff" if on else "#232938", fg="#14171f" if on else FG)
        self.bar.delete("all")
        w = self.bar.winfo_width() or 300
        color = "#ef4444" if sel == "cancel" else ACCENT
        self.bar.create_rectangle(0, 0, int(w * max(0.0, min(1.0, prog))), 6, fill=color, width=0)

    def close(self) -> None:
        if self._open:
            self.win.withdraw()
            self._open = False
