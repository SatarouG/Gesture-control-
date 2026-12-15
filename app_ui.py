"""Main window: enable/disable, emergency stop, live preview, tuning, calibration, gesture guide, app slots."""
from __future__ import annotations

import queue
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk
from PIL import Image

import config as cfgmod
import winput
from calibration import CalibrationWizard
from engine import GestureEngine
from hotkeys import HotkeyManager
from overlay import HUD, LauncherOverlay

POSE_NAMES = {
    "NONE": "No gesture", "POINT": "Pointer - moving cursor", "PINCH": "Pinch - click / drag",
    "RPINCH": "Right click", "SCROLL": "Scroll", "ZOOM3": "Zoom (one hand)", "ZOOM2": "Zoom (two hands)",
    "OPEN": "Open palm - swipe for windows", "FOUR": "Four fingers - hold for launcher",
    "FIST": "Fist - resting", "THUMB_UP": "Volume up", "THUMB_DOWN": "Volume down",
    "HORNS": "Media (hold = play/pause)", "SHAKA": "Mute (hold)", "LAUNCHER": "App launcher",
}

GUIDE = [
    ("Mouse", None, None),
    ("☝", "Index finger up, others curled", "Move the cursor (hand position maps to the whole screen)"),
    ("🤏", "Quick pinch: thumb + index", "Left click. Two quick pinches = double-click"),
    ("🤏", "Pinch and hold (or pinch and move)", "Drag and drop - release the pinch to drop"),
    ("🤌", "Thumb touches middle finger (index stays up)", "Right click"),
    ("✌", "Two fingers up, move hand up / down", "Scroll"),
    ("🙌", "Pinch with BOTH hands, move hands apart / together", "Zoom in / out (Ctrl + wheel: browsers, PDF, Office, images)"),
    ("3️⃣", "Three fingers up, move hand up / down", "Zoom with one hand"),
    ("Windows", None, None),
    ("🖐", "Open palm, pause briefly, swipe right / left", "Switch window (Alt+Tab / Alt+Shift+Tab)"),
    ("🖐", "Open palm, pause briefly, swipe up", "Maximize the active window"),
    ("🖐", "Open palm, pause briefly, swipe down", "Restore, then minimize"),
    ("🖖", "Four fingers (thumb tucked), hold still ~1.2 s", "App launcher: then hold 1-5 fingers to pick an app; fist = cancel"),
    ("Media", None, None),
    ("👍", "Thumb up / thumb down (fist), hold", "Volume up / down (repeats while held)"),
    ("🤘", "Index + pinky, hold still", "Play / pause"),
    ("🤘", "Index + pinky, swipe right / left", "Next / previous track"),
    ("🤙", "Thumb + pinky, hold still", "Mute"),
    ("Safety", None, None),
    ("✊", "Fist or hand out of view", "Rest - nothing happens, any held button is released"),
    ("🙌", "Both open palms held 2.5 s", "EMERGENCY STOP"),
    ("⌨", "Ctrl+Alt+X  /  Ctrl+Alt+G", "Emergency stop  /  toggle control on-off (works from anywhere)"),
]

GREEN, AMBER, RED, GREY = "#16a34a", "#d97706", "#dc2626", "#4b5563"
HK_TOGGLE, HK_STOP = 1, 2


class App(ctk.CTk):
    def __init__(self, cfg: cfgmod.Config):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.cfg = cfg
        self.engine = GestureEngine(cfg)
        self.title("Gesture Control")
        self.geometry("1020x700")
        self.minsize(940, 640)
        self._save_job = None
        self._sliders: dict = {}
        self._last_preview = None
        self._hk_queue: "queue.Queue" = queue.Queue()
        self._stopped_banner = False

        self.switch_var = tk.BooleanVar(value=False)
        self.practice_var = tk.BooleanVar(value=cfg.practice_mode)
        self.preview_var = tk.BooleanVar(value=cfg.show_preview)

        self.hud = HUD(self)
        self.launcher = LauncherOverlay(self)
        self._build()
        self.hotkeys = HotkeyManager({
            HK_TOGGLE: (0x47, lambda: self._hk_queue.put("toggle")),                       # Ctrl+Alt+G
            HK_STOP: (0x58, lambda: (self.engine.emergency_stop("hotkey"), self._hk_queue.put("stop"))),  # Ctrl+Alt+X
        })
        self.hotkeys.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(33, self._poll)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        side = ctk.CTkFrame(self, width=270, corner_radius=0)
        side.grid(row=0, column=0, sticky="nsw")
        side.grid_propagate(False)
        ctk.CTkLabel(side, text="Gesture Control", font=ctk.CTkFont(size=24, weight="bold")).pack(
            anchor="w", padx=22, pady=(26, 0))
        ctk.CTkLabel(side, text="Contactless laptop control", text_color="#9ca3af").pack(anchor="w", padx=22)

        self.status = ctk.CTkLabel(side, text="●  OFF", fg_color=GREY, corner_radius=14, height=34,
                                   font=ctk.CTkFont(size=14, weight="bold"))
        self.status.pack(fill="x", padx=22, pady=(22, 12))

        ctk.CTkSwitch(side, text="Gesture control", variable=self.switch_var, command=self._toggle,
                      font=ctk.CTkFont(size=15, weight="bold"), switch_width=48, switch_height=24
                      ).pack(anchor="w", padx=22, pady=8)
        ctk.CTkSwitch(side, text="Practice mode (no real clicks)", variable=self.practice_var,
                      command=self._practice).pack(anchor="w", padx=22, pady=8)

        self.stop_btn = ctk.CTkButton(side, text="⛔  EMERGENCY STOP", fg_color=RED, hover_color="#991b1b",
                                      height=52, font=ctk.CTkFont(size=16, weight="bold"), command=self._stop_click)
        self.stop_btn.pack(fill="x", padx=22, pady=(18, 8))

        ctk.CTkLabel(side, justify="left", text_color="#9ca3af", wraplength=230,
                     text=("Hotkeys (work anywhere)\nCtrl+Alt+G   on / off\nCtrl+Alt+X   emergency stop\n"
                           "Both open palms 2.5 s  =  stop")).pack(anchor="w", padx=22, pady=(14, 0))
        ctk.CTkLabel(side, justify="left", text_color="#6b7280", wraplength=230,
                     text=("Privacy: video is analysed in memory on this PC only. "
                           "It is never saved or sent anywhere.")).pack(anchor="w", padx=22, pady=(18, 0), side="bottom")

        tabs = ctk.CTkTabview(self)
        tabs.grid(row=0, column=1, sticky="nsew", padx=18, pady=(8, 16))
        for name in ("Dashboard", "Tuning", "Gestures", "Apps"):
            tabs.add(name)
        self._build_dashboard(tabs.tab("Dashboard"))
        self._build_tuning(tabs.tab("Tuning"))
        self._build_guide(tabs.tab("Gestures"))
        self._build_apps(tabs.tab("Apps"))

    def _build_dashboard(self, tab) -> None:
        self.preview = ctk.CTkLabel(tab, text="Camera is off.\nTurn on 'Gesture control' to start.",
                                    width=560, height=420, fg_color="#0f1115", corner_radius=12,
                                    text_color="#6b7280")
        self.preview.pack(pady=(10, 10))
        self.pose_lbl = ctk.CTkLabel(tab, text="—", font=ctk.CTkFont(size=22, weight="bold"))
        self.pose_lbl.pack()
        self.note_lbl = ctk.CTkLabel(tab, text="", text_color="#60a5fa", font=ctk.CTkFont(size=15))
        self.note_lbl.pack(pady=(2, 0))
        self.stat_lbl = ctk.CTkLabel(tab, text="", text_color="#9ca3af")
        self.stat_lbl.pack(pady=(2, 6))
        ctk.CTkSwitch(tab, text="Show camera preview (hand outline + your reach box)", variable=self.preview_var,
                      command=self._preview_toggle).pack()

    def _slider(self, parent, label, attr, lo, hi, fmt="{:.2f}", note="") -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=4, padx=8)
        ctk.CTkLabel(row, text=label, width=210, anchor="w").pack(side="left")
        val = ctk.CTkLabel(row, text="", width=60)
        val.pack(side="right")

        def changed(v, attr=attr, val=val, fmt=fmt):
            setattr(self.cfg, attr, float(v))
            val.configure(text=fmt.format(float(v)))
            self._schedule_save()

        s = ctk.CTkSlider(row, from_=lo, to=hi, command=changed)
        s.pack(side="left", fill="x", expand=True, padx=8)
        s.set(getattr(self.cfg, attr))
        val.configure(text=fmt.format(getattr(self.cfg, attr)))
        self._sliders[attr] = (s, val, fmt)

    def _build_tuning(self, tab) -> None:
        box = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        box.pack(fill="both", expand=True)
        ctk.CTkButton(box, text="▶  Run calibration wizard (about 1 minute)", height=40,
                      command=lambda: CalibrationWizard(self)).pack(fill="x", padx=8, pady=(6, 12))
        self._slider(box, "Cursor sensitivity", "sensitivity", 0.5, 2.5)
        self._slider(box, "Cursor smoothing", "smoothing", 0.0, 1.0)
        self._slider(box, "Pinch sensitivity (higher = easier)", "pinch_on", 0.16, 0.45)
        self._slider(box, "Hold-to-drag time (s)", "hold_to_drag", 0.15, 0.8)
        self._slider(box, "Scroll speed", "scroll_speed", 0.3, 3.0)
        self._slider(box, "Zoom speed", "zoom_speed", 0.3, 3.0)
        self._slider(box, "Swipe distance", "swipe_dist", 0.12, 0.40)
        self._slider(box, "Hold time for play / mute (s)", "dwell", 0.4, 1.5)
        self._slider(box, "Hold time to open launcher (s)", "launcher_hold", 0.6, 2.5)

        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=(14, 4))
        ctk.CTkLabel(row, text="Preferred hand", width=210, anchor="w").pack(side="left")
        self.hand_menu = ctk.CTkOptionMenu(row, values=["Either", "Right", "Left"], command=self._set_hand)
        self.hand_menu.set(self.cfg.preferred_hand)
        self.hand_menu.pack(side="left")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(row, text="Camera (applies on next start)", width=210, anchor="w").pack(side="left")
        self.cam_menu = ctk.CTkOptionMenu(row, values=["0", "1", "2", "3"], command=self._set_cam)
        self.cam_menu.set(str(self.cfg.camera_index))
        self.cam_menu.pack(side="left")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=4)
        ctk.CTkLabel(row, text="Tracking quality (next start)", width=210, anchor="w").pack(side="left")
        self.qual_menu = ctk.CTkOptionMenu(row, values=["Accurate", "Fast"], command=self._set_quality)
        self.qual_menu.set("Accurate" if self.cfg.model_complexity else "Fast")
        self.qual_menu.pack(side="left")

        self.invert_var = tk.BooleanVar(value=self.cfg.invert_scroll)
        self.beep_var = tk.BooleanVar(value=self.cfg.beep)
        self.palm_var = tk.BooleanVar(value=self.cfg.two_palm_stop)
        for text, var, attr in (("Invert scroll direction", self.invert_var, "invert_scroll"),
                                ("Sound feedback", self.beep_var, "beep"),
                                ("Two open palms = emergency stop", self.palm_var, "two_palm_stop")):
            ctk.CTkSwitch(box, text=text, variable=var,
                          command=lambda v=var, a=attr: self._set_bool(a, v.get())).pack(anchor="w", padx=8, pady=6)
        ctk.CTkButton(box, text="Reset all settings", fg_color="#374151", hover_color="#4b5563",
                      command=self._reset_cfg).pack(anchor="w", padx=8, pady=(14, 20))

    def _build_guide(self, tab) -> None:
        box = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        box.pack(fill="both", expand=True)
        for icon, how, what in GUIDE:
            if how is None:
                ctk.CTkLabel(box, text=icon.upper(), text_color="#60a5fa",
                             font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", padx=6, pady=(14, 2))
                continue
            row = ctk.CTkFrame(box, fg_color="#1b1f2a", corner_radius=8)
            row.pack(fill="x", pady=3, padx=4)
            ctk.CTkLabel(row, text=icon, width=48, font=ctk.CTkFont(size=22)).pack(side="left", padx=(8, 4), pady=6)
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, pady=4)
            ctk.CTkLabel(col, text=how, anchor="w", font=ctk.CTkFont(weight="bold")).pack(anchor="w")
            ctk.CTkLabel(col, text=what, anchor="w", text_color="#9ca3af", wraplength=560,
                         justify="left").pack(anchor="w")

    def _build_apps(self, tab) -> None:
        ctk.CTkLabel(tab, justify="left", wraplength=640, text_color="#9ca3af",
                     text=("Slots for the gesture app launcher (hold four fingers, then show 1-5 fingers). "
                           "Command can be a program name like  chrome, winword, excel, notepad, explorer, calc,  "
                           "a full path to an .exe / .lnk / file, or a folder.")).pack(anchor="w", padx=8, pady=(8, 10))
        self.app_entries = []
        for i in range(5):
            row = ctk.CTkFrame(tab, fg_color="transparent")
            row.pack(fill="x", padx=8, pady=4)
            ctk.CTkLabel(row, text=f"{i + 1}", width=28, font=ctk.CTkFont(size=16, weight="bold")).pack(side="left")
            name = ctk.CTkEntry(row, width=170, placeholder_text="Name")
            name.pack(side="left", padx=(0, 8))
            cmd = ctk.CTkEntry(row, placeholder_text="Command or path")
            cmd.pack(side="left", fill="x", expand=True)
            slot = self.cfg.launcher[i]
            name.insert(0, slot.get("name", ""))
            cmd.insert(0, slot.get("cmd", ""))
            self.app_entries.append((name, cmd))
        ctk.CTkButton(tab, text="Save app slots", command=self._save_apps).pack(anchor="w", padx=8, pady=14)

    # ------------------------------------------------------------------ actions
    def _schedule_save(self) -> None:
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(500, lambda: cfgmod.save(self.cfg))

    def refresh_controls(self) -> None:
        for attr, (slider, val, fmt) in self._sliders.items():
            slider.set(getattr(self.cfg, attr))
            val.configure(text=fmt.format(getattr(self.cfg, attr)))

    def _set_hand(self, v) -> None:
        self.cfg.preferred_hand = v
        self._schedule_save()

    def _set_cam(self, v) -> None:
        self.cfg.camera_index = int(v)
        self._schedule_save()

    def _set_quality(self, v) -> None:
        self.cfg.model_complexity = 1 if v == "Accurate" else 0
        self._schedule_save()

    def _set_bool(self, attr, v) -> None:
        setattr(self.cfg, attr, bool(v))
        self._schedule_save()

    def _reset_cfg(self) -> None:
        if messagebox.askyesno("Reset", "Reset all settings (including calibration and app slots)?"):
            cfgmod.reset(self.cfg)
            cfgmod.save(self.cfg)
            self.refresh_controls()
            for i, (n, c) in enumerate(self.app_entries):
                n.delete(0, "end")
                c.delete(0, "end")
                n.insert(0, self.cfg.launcher[i]["name"])
                c.insert(0, self.cfg.launcher[i]["cmd"])
            self.hand_menu.set(self.cfg.preferred_hand)
            self.cam_menu.set(str(self.cfg.camera_index))
            self.qual_menu.set("Accurate")

    def _save_apps(self) -> None:
        self.cfg.launcher = [{"name": n.get().strip(), "cmd": c.get().strip()} for n, c in self.app_entries]
        cfgmod.save(self.cfg)
        messagebox.showinfo("Saved", "App slots saved.")

    def _preview_toggle(self) -> None:
        self.cfg.show_preview = self.preview_var.get()
        if not self.cfg.show_preview:
            self.preview.configure(image=None, text="Preview hidden (tracking still runs)")
            self._last_preview = None
        self._schedule_save()

    def _practice(self) -> None:
        self.cfg.practice_mode = self.practice_var.get()
        self.engine.practice = self.cfg.practice_mode
        if self.cfg.practice_mode:
            self.engine.act.release_all()
        self._schedule_save()

    def _toggle(self) -> None:
        if self.switch_var.get():
            self._stopped_banner = False
            self.engine.practice = self.practice_var.get()
            self.engine.start()
            winput.beep("on") if self.cfg.beep else None
        else:
            self.engine.stop()
            winput.beep("off") if self.cfg.beep else None

    def _stop_click(self) -> None:
        self.engine.emergency_stop("button")
        self._handle("estop", {"source": "button"})

    # ------------------------------------------------------------------ event pump
    def _handle(self, kind: str, kw: dict) -> None:
        if kind == "status":
            if not kw.get("running"):
                self.switch_var.set(False)
                self.preview.configure(image=None, text="Camera is off.\nTurn on 'Gesture control' to start.")
                self._last_preview = None
                self.hud.hide()
        elif kind == "error":
            self.switch_var.set(False)
            messagebox.showerror("Gesture Control", kw.get("message", "Unknown error"))
        elif kind == "estop":
            self._stopped_banner = True
            self.switch_var.set(False)
            self.launcher.close()
            self.hud.hide()
            self.status.configure(text="■  EMERGENCY STOPPED", fg_color=RED)
        elif kind == "launcher":
            if kw.get("open"):
                self.launcher.open(kw.get("items", []))
            else:
                self.launcher.close()
        elif kind == "launcher_hover":
            self.launcher.hover(kw.get("sel"), kw.get("prog", 0.0))

    def _poll(self) -> None:
        try:
            while True:
                kind, kw = self.engine.events.get_nowait()
                self._handle(kind, kw)
        except queue.Empty:
            pass
        try:
            while True:
                tok = self._hk_queue.get_nowait()
                if tok == "toggle":
                    self.switch_var.set(not self.switch_var.get())
                    self._toggle()
                elif tok == "stop":
                    self._handle("estop", {"source": "hotkey"})
        except queue.Empty:
            pass

        live = self.engine.live
        running = self.engine.running
        if running:
            practice = self.engine.practice
            self.status.configure(text="●  PRACTICE (no real input)" if practice else "●  ACTIVE",
                                  fg_color=AMBER if practice else GREEN)
            pose = live.get("pose", "NONE")
            self.pose_lbl.configure(text=POSE_NAMES.get(pose, pose) if live.get("hand") else "No hand in view")
            self.note_lbl.configure(text=live.get("note", ""))
            self.stat_lbl.configure(text=f"{live.get('fps', 0):.0f} fps   •   {live.get('hands', 0)} hand(s)")
            hud_text = ("PRACTICE  " if practice else "● ") + (live.get("note") or POSE_NAMES.get(pose, ""))
            if live.get("hand"):
                self.hud.show(hud_text, "#fbbf24" if practice else "#86efac")
            else:
                self.hud.hide()
            if self.cfg.show_preview:
                with self.engine.preview_lock:
                    frame = self.engine.preview
                if frame is not None and frame is not self._last_preview:
                    self._last_preview = frame
                    img = Image.fromarray(frame)
                    ci = ctk.CTkImage(light_image=img, dark_image=img, size=(560, int(560 * frame.shape[0] / frame.shape[1])))
                    self.preview.configure(image=ci, text="")
                    self.preview.image = ci
        elif not self._stopped_banner:
            self.status.configure(text="●  OFF", fg_color=GREY)
            self.pose_lbl.configure(text="—")
            self.note_lbl.configure(text="")
            self.stat_lbl.configure(text="")
        self.after(33, self._poll)

    def _on_close(self) -> None:
        try:
            self.engine.stop()
            self.hotkeys.stop()
            cfgmod.save(self.cfg)
        finally:
            self.destroy()
