"""Guided calibration: learns YOUR pinch size and YOUR comfortable reach box in a minute."""
from __future__ import annotations

import statistics
import time

import customtkinter as ctk

import config as cfgmod

STEPS = [
    ("pinch_closed", "Step 1 of 6 - Pinch", "Touch your thumb and index finger together and hold still."),
    ("pinch_open", "Step 2 of 6 - Spread", "Spread your thumb and index finger wide apart and hold still."),
    ("tl", "Step 3 of 6 - Top-left", "Point at the TOP-LEFT of the area you want to use, as far as is comfortable."),
    ("tr", "Step 4 of 6 - Top-right", "Move your hand to the TOP-RIGHT of your comfortable area."),
    ("br", "Step 5 of 6 - Bottom-right", "Move your hand to the BOTTOM-RIGHT of your comfortable area."),
    ("bl", "Step 6 of 6 - Bottom-left", "Move your hand to the BOTTOM-LEFT of your comfortable area."),
]


class CalibrationWizard(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.engine, self.cfg = app, app.engine, app.cfg
        self.title("Calibration")
        self.geometry("520x330")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.results: dict = {}
        self._step = 0
        self._was_practice = self.engine.practice
        self._started_engine = False

        self.h = ctk.CTkLabel(self, text="Calibration", font=ctk.CTkFont(size=22, weight="bold"))
        self.h.pack(pady=(22, 6))
        self.msg = ctk.CTkLabel(self, text="", wraplength=450, font=ctk.CTkFont(size=15), justify="center")
        self.msg.pack(pady=8, padx=20)
        self.big = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=54, weight="bold"))
        self.big.pack(pady=4)
        self.bar = ctk.CTkProgressBar(self, width=380)
        self.bar.set(0)
        self.bar.pack(pady=8)
        self.btn = ctk.CTkButton(self, text="Start", command=self._begin, width=160, height=36)
        self.btn.pack(pady=10)
        self.protocol("WM_DELETE_WINDOW", self._close)

        self.engine.practice = True  # nothing you do during calibration clicks anything
        if not self.engine.running:
            self.engine.start()
            self._started_engine = True
        self.msg.configure(text="Sit where you normally would, with your hand visible to the webcam.\n"
                                "Nothing will click while calibrating.")

    def _close(self) -> None:
        self.engine.practice = self._was_practice or self.app.practice_var.get()
        if self._started_engine and not self.app.switch_var.get():
            self.engine.stop()
        self.destroy()

    def _begin(self) -> None:
        self.btn.configure(state="disabled")
        self._run_step(self._step)

    def _run_step(self, i: int) -> None:
        key, title, text = STEPS[i]
        self.h.configure(text=title)
        self.msg.configure(text=text)
        self._countdown(3)

    def _countdown(self, n: int) -> None:
        if n > 0:
            self.big.configure(text=str(n))
            self.bar.set(0)
            self.after(1000, lambda: self._countdown(n - 1))
        else:
            self.big.configure(text="Hold")
            self._samples: list = []
            self._t_end = time.perf_counter() + 1.3
            self._sample()

    def _sample(self) -> None:
        live = self.engine.live
        if live.get("hand"):
            self._samples.append((live["knuckle"], live["pinch_ratio"]))
        left = self._t_end - time.perf_counter()
        self.bar.set(max(0.0, min(1.0, 1 - left / 1.3)))
        if left > 0:
            self.after(30, self._sample)
            return
        if len(self._samples) < 12:
            self.big.configure(text="?")
            self.msg.configure(text="I could not see your hand. Make sure it is in view and good light - retrying...")
            self.after(1800, lambda: self._run_step(self._step))
            return
        key = STEPS[self._step][0]
        self.results[key] = (statistics.median(s[0][0] for s in self._samples),
                             statistics.median(s[0][1] for s in self._samples),
                             statistics.median(s[1] for s in self._samples))
        self._step += 1
        if self._step < len(STEPS):
            self.after(300, lambda: self._run_step(self._step))
        else:
            self._finish()

    def _finish(self) -> None:
        r, c = self.results, self.cfg
        closed, opened = r["pinch_closed"][2], r["pinch_open"][2]
        c.pinch_on = round(min(max(min(closed * 1.7 + 0.05, opened * 0.4), 0.16), 0.42), 3)
        x0 = (r["tl"][0] + r["bl"][0]) / 2
        x1 = (r["tr"][0] + r["br"][0]) / 2
        y0 = (r["tl"][1] + r["tr"][1]) / 2
        y1 = (r["bl"][1] + r["br"][1]) / 2
        if x1 - x0 >= 0.15 and y1 - y0 >= 0.10:
            c.region_x0, c.region_x1 = round(max(0.0, x0), 3), round(min(1.0, x1), 3)
            c.region_y0, c.region_y1 = round(max(0.0, y0), 3), round(min(1.0, y1), 3)
            note = "Your reach box and pinch size were saved."
        else:
            note = "Pinch size saved. The reach box looked too small, so it was left unchanged - try again."
        cfgmod.save(c)
        self.app.refresh_controls()
        self.h.configure(text="Calibration complete")
        self.big.configure(text="OK")
        self.msg.configure(text=note + "\nTip: use Practice mode to try it without clicking anything.")
        self.bar.set(1)
        self.btn.configure(text="Close", state="normal", command=self._close)
