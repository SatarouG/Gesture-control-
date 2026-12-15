"""Gesture engine: camera -> hand tracking -> gesture state machine -> real OS input.

Threads: camera thread (camera.py) + this engine thread + a small cursor-smoothing pump thread.
No frame is ever written to disk or sent anywhere; frames live in memory for a few milliseconds.
"""
from __future__ import annotations

import math
import queue
import threading
import time
import traceback
from collections import Counter, deque

import winput
from config import Config
from filters import Debounce, OneEuro
from gestures import HAND_CONNECTIONS, HandObs

LS_IDLE, LS_PRESS, LS_DRAG = 0, 1, 2
LM_MAP = {"POINT": 1, "SCROLL": 2, "ZOOM3": 3, "FOUR": 4, "OPEN": 5}


class Actuator:
    """Every OS action goes through here, so Practice mode and the emergency stop are enforced in one place."""

    def __init__(self, engine: "GestureEngine"):
        self.e = engine
        self.cx = self.cy = self.tx = self.ty = 0.0
        self.chasing = False
        self._pump_stop = threading.Event()
        self._pump = None
        self._last = (None, None)

    # -- state
    def _live(self) -> bool:
        return (not self.e.practice) and (not self.e._stop.is_set())

    # -- cursor (smoothed by a 125 Hz pump thread so motion looks fluid despite a 30 fps camera)
    def start_pump(self) -> None:
        winput.timer_resolution(True)
        self._pump_stop.clear()
        self._pump = threading.Thread(target=self._pump_loop, name="cursor-pump", daemon=True)
        self._pump.start()

    def stop_pump(self) -> None:
        self._pump_stop.set()
        if self._pump and self._pump.is_alive():
            self._pump.join(timeout=1.0)
        winput.timer_resolution(False)

    def _pump_loop(self) -> None:
        last = time.perf_counter()
        while not self._pump_stop.is_set():
            time.sleep(0.008)
            now = time.perf_counter()
            dt, last = now - last, now
            if not self.chasing or not self._live():
                continue
            a = 1.0 - math.exp(-dt / 0.03)
            self.cx += (self.tx - self.cx) * a
            self.cy += (self.ty - self.cy) * a
            p = (round(self.cx), round(self.cy))
            if p != self._last:
                winput.move_cursor(*p)
                self._last = p

    def move(self, x: float, y: float) -> None:
        if not self.chasing:  # (re)start from wherever the real cursor is
            self.cx, self.cy = winput.cursor_pos() if winput.IS_WIN else (x, y)
            self.chasing = True
        self.tx, self.ty = x, y
        if self.e.practice:
            self.cx, self.cy = x, y

    def freeze(self) -> None:
        self.tx, self.ty = self.cx, self.cy

    def stop_move(self) -> None:
        self.chasing = False

    def pos(self) -> tuple:
        return (self.cx, self.cy)

    # -- buttons / wheel / keys
    def down(self, btn: str) -> None:
        self.e.note(f"{btn.title()} button down")
        if self._live():
            winput.mouse_down(btn)

    def up(self, btn: str) -> None:
        self.e.note(f"{btn.title()} button up")
        if self._live():
            winput.mouse_up(btn)

    def click(self, btn: str) -> None:
        self.e.note("Left click" if btn == "left" else "Right click")
        if self._live():
            winput.click(btn)

    def wheel(self, d: int) -> None:
        if self._live():
            winput.wheel(d)

    def ctrl_wheel(self, d: int) -> None:
        if self._live():
            winput.ctrl_wheel(d)

    def alt_tab(self, reverse: bool) -> None:
        self.e.note("Previous window" if reverse else "Switch window")
        if self._live():
            winput.alt_tab(reverse)

    def window_up(self) -> None:
        self.e.note("Maximize")
        if self._live():
            winput.window_up()

    def window_down(self) -> None:
        self.e.note("Restore / minimize")
        if self._live():
            winput.window_down()

    def media(self, name: str) -> None:
        labels = {"play": "Play / pause", "next": "Next track", "prev": "Previous track", "mute": "Mute",
                  "vol_up": "Volume up", "vol_down": "Volume down"}
        self.e.note(labels.get(name, name))
        if self._live():
            winput.media(name)

    def launch(self, name: str, cmd: str) -> None:
        self.e.note(f"Open {name}")
        if self._live():
            winput.launch(cmd)

    def beep(self, kind: str) -> None:
        if self.e.cfg.beep and self._live():
            winput.beep(kind)

    def release_all(self) -> None:
        winput.release_all()  # always allowed, even after a stop


class GestureEngine:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.events: "queue.Queue" = queue.Queue(maxsize=256)
        self.preview = None
        self.preview_lock = threading.Lock()
        self.live = {"running": False, "hand": False, "hands": 0, "pose": "NONE", "fps": 0.0, "note": "",
                     "knuckle": (0.5, 0.5), "pinch_ratio": 1.0, "launcher": False}
        self.practice = cfg.practice_mode
        self.running = False
        self._thread = None
        self._stop = threading.Event()
        self.screen = winput.screen_size()
        self.act = Actuator(self)
        self.fx, self.fy = OneEuro(), OneEuro()
        self.dbs = [{"l": Debounce(), "r": Debounce()} for _ in range(2)]
        self.note_text, self.note_t = "", -10.0
        self.fps = 0.0
        self._reset_state()

    # ------------------------------------------------------------------ public API
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="gesture-engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        th = self._thread
        if th and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=3.0)

    def emergency_stop(self, source: str = "hotkey") -> None:
        """Instantly stops all control, releases buttons/keys. Safe to call from any thread."""
        self._stop.set()
        self.act.stop_move()
        winput.release_all()
        self.emit("estop", source=source)
        winput.beep("stop")

    def emit(self, kind: str, **kw) -> None:
        try:
            self.events.put_nowait((kind, kw))
        except queue.Full:
            pass

    def note(self, text: str) -> None:
        self.note_text, self.note_t = text, time.perf_counter()

    # ------------------------------------------------------------------ state
    def _reset_state(self) -> None:
        t = time.perf_counter()
        self.pose_hist = deque(maxlen=5)
        self.cur_pose, self.pose_since = "NONE", t
        self.primary_label = None
        self.ls = LS_IDLE
        self.ls_t0, self.ls_p0 = 0.0, (0.0, 0.0)
        self.ctx_until = 0.0
        self.rp_prev, self.rc_cool = False, 0.0
        self.suppress = False
        self.filt_reset = True
        self.sc_prev, self.sc_vel, self.sc_acc = None, 0.0, 0.0
        self.z2_active, self.z2_prev, self.z2_acc = False, 0.0, 0.0
        self.sw = deque(maxlen=40)
        self.sw_cool, self.sw_armed, self.calm_since = 0.0, False, None
        self.fired = False
        self.vol_next = 0.0
        self.tp_since = None
        self._last_hand = t
        self.lm_active, self.lm_deadline, self.lm_sel, self.lm_since, self.lm_ignore = False, 0.0, None, 0.0, None
        self._lm_sent = None
        for slot in self.dbs:
            slot["l"].reset()
            slot["r"].reset()

    # ------------------------------------------------------------------ thread body
    def _run(self) -> None:
        try:
            import cv2
            from camera import CameraStream
            from tracker import HandTracker
        except Exception as exc:  # missing dependency
            self.emit("error", message=f"A required package is missing: {exc}\n\nRun setup.bat again.")
            self.emit("status", running=False)
            return

        cam = CameraStream(self.cfg)
        if not cam.open():
            self.emit("error", message="Could not open the webcam. Close other apps that use it, check "
                                       "Windows camera privacy settings, or pick another camera in Tuning.")
            self.emit("status", running=False)
            return
        try:
            tracker = HandTracker(self.cfg.model_complexity)
        except Exception as exc:
            cam.close()
            self.emit("error", message=f"Could not start the hand tracker: {exc}")
            self.emit("status", running=False)
            return

        self._reset_state()
        self.act.start_pump()
        self.running = True
        self.emit("status", running=True)
        last_id, frames, t_fps, errors = 0, 0, time.perf_counter(), 0
        lut_cache = {"mean": 128.0, "lut": None, "n": 0}
        try:
            while not self._stop.is_set():
                got = cam.wait(last_id, 0.5)
                if got is None:
                    if cam.failed:
                        self.emit("error", message="The webcam stopped delivering frames.")
                        break
                    continue
                frame, last_id = got
                try:
                    self._process(cv2, tracker, frame, lut_cache)
                    errors = 0
                except Exception:
                    errors += 1
                    traceback.print_exc()
                    if errors > 60:
                        self.emit("error", message="Repeated internal errors; control was stopped.\n"
                                                   + traceback.format_exc(limit=3))
                        break
                frames += 1
                now = time.perf_counter()
                if now - t_fps >= 1.0:
                    self.fps = frames / (now - t_fps)
                    frames, t_fps = 0, now
        finally:
            self.act.stop_move()
            self.act.stop_pump()
            self.act.release_all()
            if self.lm_active:
                self.lm_active = False
                self.emit("launcher", open=False)
            tracker.close()
            cam.close()
            self.running = False
            self.live = {**self.live, "running": False, "hand": False, "hands": 0, "pose": "NONE",
                         "launcher": False}
            self.emit("status", running=False)

    def _enhance(self, cv2, frame, cache):
        """Cheap lighting adaptation: gamma-correct dark or blown-out frames."""
        cache["n"] += 1
        if cache["n"] % 15 == 1:
            mean = float(frame[::8, ::8].mean())
            cache["mean"] = mean
            gamma = 0.6 if mean < 85 else (1.5 if mean > 195 else 1.0)
            if gamma == 1.0:
                cache["lut"] = None
            else:
                import numpy as np
                cache["lut"] = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], dtype="uint8")
        lut = cache["lut"]
        return cv2.LUT(frame, lut) if lut is not None else frame

    def _process(self, cv2, tracker, frame, cache) -> None:
        t = time.perf_counter()
        if self.cfg.mirror:
            frame = cv2.flip(frame, 1)
        H, W = frame.shape[:2]
        rgb = cv2.cvtColor(self._enhance(cv2, frame, cache), cv2.COLOR_BGR2RGB)
        hs = []
        for label, norm in tracker.process(rgb):
            if not self.cfg.mirror:  # MediaPipe assumes a mirrored image
                label = "Left" if label == "Right" else "Right"
            hs.append(HandObs(label, norm, W, H))
        self._update(hs, t)
        if self.cfg.show_preview and cache["n"] % 2 == 0:
            self._make_preview(cv2, frame, hs)

    def _make_preview(self, cv2, frame, hs) -> None:
        w = 400
        small = cv2.resize(frame, (w, int(frame.shape[0] * w / frame.shape[1])))
        h = small.shape[0]
        c = self.cfg
        cv2.rectangle(small, (int(c.region_x0 * w), int(c.region_y0 * h)),
                      (int(c.region_x1 * w), int(c.region_y1 * h)), (120, 200, 120), 1)
        for hh in hs:
            pts = [(int(x * w), int(y * h)) for x, y, _ in hh.norm]
            col = (0, 200, 255) if (hh.pinch or hh.rpinch) else (255, 200, 0)
            for a, b in HAND_CONNECTIONS:
                cv2.line(small, pts[a], pts[b], col, 2)
            for p in pts:
                cv2.circle(small, p, 3, (255, 255, 255), -1)
            kx, ky = int(hh.f.knuckle[0] * w), int(hh.f.knuckle[1] * h)
            cv2.circle(small, (kx, ky), 6, (0, 255, 120), 2)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        with self.preview_lock:
            self.preview = rgb

    # ------------------------------------------------------------------ per-frame logic
    def _update(self, hs: list, t: float) -> None:
        cfg = self.cfg
        if self.lm_active and t > self.lm_deadline:
            self._close_launcher()
        if not hs:
            self._no_hand(t)
            self._publish(None, 0, t)
            return
        self._last_hand = t
        hs.sort(key=lambda h: h.f.wrist_x)
        self._prep(hs)
        n = len(hs)

        # two open palms held = emergency stop
        if cfg.two_palm_stop and n == 2 and all(h.f.pose in ("OPEN", "FOUR") for h in hs):
            if self.tp_since is None:
                self.tp_since = t
            elif t - self.tp_since >= 2.5:
                self.emergency_stop("two open palms")
                return
        else:
            self.tp_since = None

        h = self._pick_primary(hs)
        self._update_pose(h, t)

        if n == 2 and hs[0].pinch and hs[1].pinch and not self.lm_active:
            self._zoom2(hs, t)
        else:
            if self.z2_active:
                self._end_zoom2()
            if self.lm_active:
                self._launcher(t)
            elif not self._pointer(h, t):
                self.act.stop_move()
                self._poses(h, t)
        self._publish(h, n, t)

    def _prep(self, hs: list) -> None:
        on = self.cfg.pinch_on
        off = on * self.cfg.pinch_off_factor
        for slot, h in enumerate(hs[:2]):
            d, f = self.dbs[slot], h.f
            ti, tm = f.pinch_ti, f.pinch_tm
            r_raw = tm < (off if d["r"].state else on) and tm < 0.65 * ti
            l_raw = ti < (off if d["l"].state else on) and not r_raw
            h.pinch = d["l"].update(l_raw)
            h.rpinch = d["r"].update(r_raw)

    def _pick_primary(self, hs: list):
        pref = self.cfg.preferred_hand
        if pref in ("Left", "Right"):
            for h in hs:
                if h.label == pref:
                    return h
        for h in hs:  # stickiness: keep following the same hand
            if h.label == self.primary_label and len(hs) == 1:
                return h
        best = max(hs, key=lambda x: x.f.palm)
        self.primary_label = best.label
        return best

    def _update_pose(self, h, t: float) -> None:
        self.pose_hist.append(h.f.pose)
        pose, count = Counter(self.pose_hist).most_common(1)[0]
        if count >= 3 and pose != self.cur_pose:
            self.cur_pose, self.pose_since = pose, t
            self.sw.clear()
            self.sw_armed, self.calm_since = False, None
            self.fired = False
            self.sc_prev, self.sc_vel, self.sc_acc = None, 0.0, 0.0
            self.vol_next = 0.0
        k = h.f.knuckle
        self.sw.append((t, k[0], k[1]))
        while self.sw and t - self.sw[0][0] > 0.6:
            self.sw.popleft()

    def _no_hand(self, t: float) -> None:
        if t - self._last_hand <= self.cfg.lost_timeout:
            return
        if self.ls == LS_DRAG:
            self.act.up("left")
        self.ls = LS_IDLE
        self.z2_active = False
        self.pose_hist.clear()
        self.cur_pose = "NONE"
        self.filt_reset = True
        self.sc_prev = None
        self.suppress = False
        self.ctx_until = 0.0
        self.rp_prev = False
        self.act.stop_move()
        self.sw.clear()

    # ------------------------------------------------------------------ cursor
    def _map_filter(self, k, t: float) -> tuple:
        c = self.cfg
        sw, sh = self.screen
        cx, cy = (c.region_x0 + c.region_x1) / 2, (c.region_y0 + c.region_y1) / 2
        w, h = max(c.region_x1 - c.region_x0, 0.05), max(c.region_y1 - c.region_y0, 0.05)
        nx = min(1.0, max(0.0, 0.5 + (k[0] - cx) / w * c.sensitivity))
        ny = min(1.0, max(0.0, 0.5 + (k[1] - cy) / h * c.sensitivity))
        if self.filt_reset:
            self.fx.reset()
            self.fy.reset()
            self.filt_reset = False
        mc = 4.0 * (1.0 - c.smoothing) + 0.6 * c.smoothing
        self.fx.min_cutoff = self.fy.min_cutoff = mc
        self.fx.beta = self.fy.beta = 0.02
        return self.fx(nx * (sw - 1), t), self.fy(ny * (sh - 1), t)

    def _pointer(self, h, t: float) -> bool:
        """Cursor movement, left click / drag, right click. Returns True if the pointer owns this frame."""
        cfg, pose = self.cfg, self.cur_pose
        ctx_ok = t < self.ctx_until
        capable = (pose == "POINT" or self.ls != LS_IDLE or ((h.pinch or h.rpinch) and ctx_ok))
        if not capable:
            self.filt_reset = True
            return False
        pos = self._map_filter(h.f.knuckle, t)
        if pose == "POINT" or self.ls != LS_IDLE:
            self.ctx_until = t + 0.6

        if self.suppress and not h.pinch:
            self.suppress = False

        frozen = False
        # right click: thumb touches middle finger while the index finger stays up
        if h.rpinch and not self.suppress:
            if not self.rp_prev:
                self.act.freeze()
                if t > self.rc_cool and self.ls == LS_IDLE:
                    self.act.click("right")
                    self.rc_cool = t + 0.6
            self.rp_prev = True
            frozen = True
        else:
            self.rp_prev = False

        pinch = h.pinch and not self.suppress
        if self.ls == LS_IDLE:
            if pinch and ctx_ok:
                self.ls, self.ls_t0 = LS_PRESS, t
                self.act.freeze()
                self.ls_p0 = self.act.pos()
                frozen = True
        elif self.ls == LS_PRESS:
            frozen = True
            if not pinch:
                self.act.click("left")  # quick pinch = click (two quick pinches = double click)
                self.ls = LS_IDLE
            elif (t - self.ls_t0 >= cfg.hold_to_drag
                  or math.hypot(pos[0] - self.ls_p0[0], pos[1] - self.ls_p0[1]) > cfg.drag_px):
                self.act.down("left")
                self.ls = LS_DRAG
                frozen = False
        elif self.ls == LS_DRAG:
            if not pinch:
                self.act.move(*pos)
                self.act.up("left")
                self.ls = LS_IDLE
                frozen = True

        if not frozen:
            self.act.move(*pos)
        return True

    # ------------------------------------------------------------------ scroll / zoom
    def _scroll(self, k, ctrl: bool) -> None:
        cfg = self.cfg
        y = k[1]
        if self.sc_prev is None:
            self.sc_prev, self.sc_vel, self.sc_acc = y, 0.0, 0.0
            return
        dy, self.sc_prev = y - self.sc_prev, y
        self.sc_vel = 0.5 * self.sc_vel + 0.5 * dy
        v = 0.0 if abs(self.sc_vel) < 0.0012 else self.sc_vel
        gain = 4000.0 * cfg.zoom_speed if ctrl else 5000.0 * cfg.scroll_speed
        amount = -v * gain
        if not ctrl and cfg.invert_scroll:
            amount = -amount
        self.sc_acc += amount
        if abs(self.sc_acc) >= 24:
            send = int(self.sc_acc)
            self.sc_acc -= send
            (self.act.ctrl_wheel if ctrl else self.act.wheel)(send)
            self.note("Zoom" if ctrl else "Scroll")

    def _zoom2(self, hs: list, t: float) -> None:
        a, b = hs[0].f.pinch_pt, hs[1].f.pinch_pt
        d = math.hypot(a[0] - b[0], a[1] - b[1])
        palm = (hs[0].f.palm + hs[1].f.palm) / 2.0
        if not self.z2_active:
            if self.ls == LS_DRAG:
                self.act.up("left")
            self.ls = LS_IDLE
            self.act.stop_move()
            self.z2_active, self.z2_prev, self.z2_acc = True, d, 0.0
            self.note("Two-hand zoom")
            return
        d = 0.5 * d + 0.5 * self.z2_prev
        self.z2_acc += (d - self.z2_prev) / palm * 900.0 * self.cfg.zoom_speed
        self.z2_prev = d
        if abs(self.z2_acc) >= 24:
            send = int(self.z2_acc)
            self.z2_acc -= send
            self.act.ctrl_wheel(send)
            self.note("Zoom in" if send > 0 else "Zoom out")

    def _end_zoom2(self) -> None:
        self.z2_active = False
        self.suppress = True  # ignore pinches until released, so ending a zoom never clicks

    # ------------------------------------------------------------------ command poses
    def _still(self) -> bool:
        if len(self.sw) < 5 or self.sw[-1][0] - self.sw[0][0] < 0.45:
            return False
        xs = [s[1] for s in self.sw]
        ys = [s[2] for s in self.sw]
        return (max(xs) - min(xs)) < 0.05 and (max(ys) - min(ys)) < 0.06

    def _swipe(self, t: float):
        sw = self.sw
        if len(sw) < 4:
            return None
        a, b = sw[-1], None
        for s in reversed(sw):
            if a[0] - s[0] >= 0.15:
                b = s
                break
        if b is not None:  # re-arm only after the hand has been calm (ignores the "return stroke")
            speed = math.hypot(a[1] - b[1], a[2] - b[2]) / (a[0] - b[0])
            if speed < 0.25:
                if self.calm_since is None:
                    self.calm_since = t
                elif t - self.calm_since >= 0.3:
                    self.sw_armed = True
            else:
                self.calm_since = None
        if not self.sw_armed or t < self.sw_cool or t - self.pose_since < 0.25:
            return None
        first = next(s for s in sw if t - s[0] <= 0.5)
        dx, dy = a[1] - first[1], a[2] - first[2]
        D = self.cfg.swipe_dist
        d = None
        if abs(dx) > D and abs(dx) > 1.8 * abs(dy):
            d = "right" if dx > 0 else "left"
        elif abs(dy) > 0.8 * D and abs(dy) > 1.8 * abs(dx):
            d = "down" if dy > 0 else "up"
        if d:
            self.sw_cool = t + self.cfg.swipe_cooldown
            self.sw.clear()
            self.sw_armed, self.calm_since = False, None
            self.fired = True
        return d

    def _poses(self, h, t: float) -> None:
        cfg, pose, k = self.cfg, self.cur_pose, h.f.knuckle
        if pose == "SCROLL":
            self._scroll(k, False)
        elif pose == "ZOOM3":
            self._scroll(k, True)
        elif pose in ("OPEN", "FOUR"):
            d = self._swipe(t)
            if d == "right":
                self.act.alt_tab(False)
            elif d == "left":
                self.act.alt_tab(True)
            elif d == "up":
                self.act.window_up()
            elif d == "down":
                self.act.window_down()
            elif (pose == "FOUR" and not self.fired and t - self.pose_since >= cfg.launcher_hold
                  and self._still()):
                self.fired = True
                self._open_launcher(t)
        elif pose == "HORNS":
            d = self._swipe(t)
            if d == "right":
                self.act.media("next")
            elif d == "left":
                self.act.media("prev")
            elif not self.fired and t - self.pose_since >= cfg.dwell and self._still():
                self.fired = True
                self.act.media("play")
                self.act.beep("tick")
        elif pose == "SHAKA":
            if not self.fired and t - self.pose_since >= cfg.dwell and self._still():
                self.fired = True
                self.act.media("mute")
                self.act.beep("tick")
        elif pose in ("THUMB_UP", "THUMB_DOWN"):
            if t - self.pose_since >= 0.5 and t >= self.vol_next:
                self.vol_next = t + 0.18
                self.act.media("vol_up" if pose == "THUMB_UP" else "vol_down")

    # ------------------------------------------------------------------ app launcher
    def _open_launcher(self, t: float) -> None:
        self.lm_active, self.lm_deadline = True, t + 10.0
        self.lm_sel, self.lm_since, self.lm_ignore = None, t, "FOUR"
        self._lm_sent = None
        self.act.stop_move()
        self.act.beep("on")
        self.emit("launcher", open=True, items=[x.get("name", "") for x in self.cfg.launcher])

    def _close_launcher(self) -> None:
        self.lm_active = False
        self.fired = True
        self.emit("launcher", open=False)

    def _launcher(self, t: float) -> None:
        pose = self.cur_pose
        key = None
        if self.lm_ignore:
            if pose not in (self.lm_ignore, "NONE"):
                self.lm_ignore = None
        if not self.lm_ignore:
            key = "cancel" if pose == "FIST" else LM_MAP.get(pose)
        if key != self.lm_sel:
            self.lm_sel, self.lm_since = key, t
        prog = 0.0 if key is None else min(1.0, (t - self.lm_since) / self.cfg.launcher_dwell)
        sent = (key, round(prog, 1))
        if sent != self._lm_sent:
            self._lm_sent = sent
            self.emit("launcher_hover", sel=key, prog=prog)
        if prog >= 1.0:
            if key == "cancel":
                self.note("Launcher closed")
            else:
                item = self.cfg.launcher[key - 1]
                if item.get("cmd"):
                    self.act.launch(item.get("name") or item["cmd"], item["cmd"])
            self._close_launcher()

    # ------------------------------------------------------------------ status for the UI
    def _publish(self, h, n: int, t: float) -> None:
        disp = self.cur_pose
        if h is not None:
            if self.z2_active:
                disp = "ZOOM2"
            elif self.lm_active:
                disp = "LAUNCHER"
            elif self.ls != LS_IDLE or h.pinch:
                disp = "PINCH"
            elif h.rpinch:
                disp = "RPINCH"
        self.live = {
            "running": True, "hand": h is not None, "hands": n, "pose": disp if h is not None else "NONE",
            "fps": self.fps, "note": self.note_text if t - self.note_t < 1.5 else "",
            "knuckle": h.f.knuckle if h is not None else (0.5, 0.5),
            "pinch_ratio": h.f.pinch_ti if h is not None else 1.0, "launcher": self.lm_active,
        }
