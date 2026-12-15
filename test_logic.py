"""Offline tests: synthetic hand landmarks -> pose classification and the full gesture state machine.
Run:  python test_logic.py      (no webcam, no Windows, no MediaPipe needed)
"""
import math
import sys

import config as cfgmod
from engine import GestureEngine
from filters import OneEuro
from gestures import HandObs

W, H = 640, 480


def make_hand(fingers=(0, 0, 0, 0), thumb="tuck", dx=0.0, dy=0.0, pinch=None):
    """Right-ish hand, wrist bottom-centre, pixel coordinates -> normalized landmarks."""
    P = {0: (320, 400), 9: (320, 305)}
    mcps = [(290, 310), (320, 305), (350, 310), (378, 322)]
    for f in range(4):
        base = 5 + 4 * f
        mx, my = mcps[f]
        P[base] = (mx, my)
        if fingers[f]:
            P[base + 1], P[base + 2], P[base + 3] = (mx, my - 45), (mx, my - 73), (mx, my - 95)
        else:
            P[base + 1], P[base + 2], P[base + 3] = (mx, my - 38), (mx, my - 24), (mx, my - 4)
    if thumb == "ext":
        P[1], P[2], P[3], P[4] = (300, 380), (275, 355), (250, 335), (228, 318)
    elif thumb == "up":
        P[1], P[2], P[3], P[4] = (300, 380), (285, 350), (280, 300), (276, 250)
    else:
        P[1], P[2], P[3], P[4] = (300, 380), (285, 355), (295, 340), (305, 327)
    if pinch == "ti":
        P[4] = (P[8][0] + 8, P[8][1] + 6)
    elif pinch == "tm":
        P[4] = (P[12][0] + 8, P[12][1] + 6)
    return [((P[i][0] + dx) / W, (P[i][1] + dy) / H, 0.0) for i in range(21)]


class Rec:
    """Stand-in for the Actuator: records what would have happened."""

    def __init__(self):
        self.log = []
        self._pos = (0.0, 0.0)

    def __getattr__(self, name):
        def f(*a):
            if name == "move":
                self._pos = a
            self.log.append((name,) + a)
        return f

    def pos(self):
        return self._pos

    def names(self):
        return [x[0] for x in self.log]


class Sim:
    def __init__(self, **cfg):
        self.cfg = cfgmod.Config()
        for k, v in cfg.items():
            setattr(self.cfg, k, v)
        self.e = GestureEngine(self.cfg)
        self.e.act = Rec()
        self.t = 100.0

    def frames(self, seconds, *hands_fn):
        n = int(seconds * 30)
        for i in range(n):
            self.t += 1 / 30
            hs = [HandObs("Right", fn(i / max(n - 1, 1)), W, H) for fn in hands_fn]
            self.e._update(hs, self.t)

    def hold(self, seconds, **kw):
        self.frames(seconds, lambda p: make_hand(**kw))

    @property
    def log(self):
        return self.e.act.log


results = []


def check(name, cond):
    results.append(cond)
    print(("PASS  " if cond else "FAIL  ") + name)


def poses():
    from gestures import analyze
    cases = {
        "POINT": dict(fingers=(1, 0, 0, 0)), "SCROLL": dict(fingers=(1, 1, 0, 0)),
        "ZOOM3": dict(fingers=(1, 1, 1, 0)), "FOUR": dict(fingers=(1, 1, 1, 1)),
        "OPEN": dict(fingers=(1, 1, 1, 1), thumb="ext"), "FIST": dict(),
        "THUMB_UP": dict(thumb="up"), "HORNS": dict(fingers=(1, 0, 0, 1)),
        "SHAKA": dict(fingers=(0, 0, 0, 1), thumb="ext"),
    }
    for want, kw in cases.items():
        got = analyze(make_hand(**kw), W, H).pose
        check(f"pose {want} -> {got}", got == want)
    f = analyze(make_hand(fingers=(1, 0, 0, 0), pinch="ti"), W, H)
    check(f"pinch ratio small ({f.pinch_ti:.2f})", f.pinch_ti < 0.28)
    f = analyze(make_hand(fingers=(1, 0, 0, 0), pinch="tm"), W, H)
    check("thumb-middle closer than thumb-index", f.pinch_tm < 0.65 * f.pinch_ti)


def click_and_drag():
    s = Sim()
    s.hold(0.5, fingers=(1, 0, 0, 0))
    check("pointing moves cursor", "move" in s.e.act.names())
    s.hold(0.2, fingers=(1, 0, 0, 0), pinch="ti")
    s.hold(0.4, fingers=(1, 0, 0, 0))
    n = s.e.act.names()
    check("quick pinch = one left click", n.count("click") == 1 and ("click", "left") in s.log and "down" not in n)

    s = Sim()
    s.hold(0.5, fingers=(1, 0, 0, 0))
    s.hold(0.7, fingers=(1, 0, 0, 0), pinch="ti")
    s.hold(0.3, fingers=(1, 0, 0, 0))
    n = s.e.act.names()
    check("pinch-hold = drag (down ... up), no click", "down" in n and "up" in n and "click" not in n)
    check("down before up", n.index("down") < n.index("up"))

    s = Sim()
    s.hold(0.5, fingers=(1, 0, 0, 0))
    s.frames(0.6, lambda p: make_hand(fingers=(1, 0, 0, 0), pinch="ti", dx=-160 * p))
    s.hold(0.3, fingers=(1, 0, 0, 0))
    check("pinch + move starts drag early", "down" in s.e.act.names())

    s = Sim()
    s.hold(0.6, fingers=(0, 0, 0, 0), pinch="ti")  # fist-ish with pinch ratio but no pointer context
    check("no accidental click from a fist", "click" not in s.e.act.names() and "down" not in s.e.act.names())

    s = Sim()
    s.hold(0.5, fingers=(1, 0, 0, 0))
    s.hold(0.4, fingers=(1, 0, 0, 0), pinch="tm")
    s.hold(0.3, fingers=(1, 0, 0, 0))
    check("thumb+middle = right click", ("click", "right") in s.log and ("click", "left") not in s.log)

    s = Sim()
    s.hold(0.5, fingers=(1, 0, 0, 0))
    s.hold(0.5, fingers=(1, 0, 0, 0), pinch="ti")
    for _ in range(25):  # hand disappears mid-drag for ~0.8 s
        s.t += 1 / 30
        s.e._update([], s.t)
    check("hand lost mid-drag releases the button", s.e.act.names().count("up") == 1)


def scroll_zoom():
    s = Sim()
    s.hold(0.4, fingers=(1, 1, 0, 0), dy=0)
    s.frames(0.8, lambda p: make_hand(fingers=(1, 1, 0, 0), dy=-120 * p))
    w = [x[1] for x in s.log if x[0] == "wheel"]
    check("two fingers + hand up = scroll up (positive)", len(w) > 0 and sum(w) > 0)
    s = Sim()
    s.hold(0.4, fingers=(1, 1, 0, 0))
    s.frames(0.8, lambda p: make_hand(fingers=(1, 1, 0, 0), dy=120 * p))
    w = [x[1] for x in s.log if x[0] == "wheel"]
    check("hand down = scroll down (negative)", len(w) > 0 and sum(w) < 0)
    s = Sim()
    s.hold(0.4, fingers=(1, 1, 1, 0))
    s.frames(0.8, lambda p: make_hand(fingers=(1, 1, 1, 0), dy=-120 * p))
    check("three fingers up = ctrl+wheel zoom in", sum(x[1] for x in s.log if x[0] == "ctrl_wheel") > 0)
    s = Sim()
    s.hold(0.3, fingers=(1, 1, 0, 0))
    check("still hand = no scroll", "wheel" not in s.e.act.names())

    s = Sim()
    a = lambda p: make_hand(fingers=(1, 0, 0, 0), pinch="ti", dx=-90 - 60 * p, dy=-0)
    b = lambda p: make_hand(fingers=(1, 0, 0, 0), pinch="ti", dx=90 + 60 * p, dy=0)
    s.frames(0.5, lambda p: make_hand(fingers=(1, 0, 0, 0), pinch="ti", dx=-90), lambda p: make_hand(fingers=(1, 0, 0, 0), pinch="ti", dx=90))
    s.frames(0.8, a, b)
    z = sum(x[1] for x in s.log if x[0] == "ctrl_wheel")
    check(f"two-hand spread = zoom in ({z})", z > 0)
    check("two-hand pinch never clicks", "click" not in s.e.act.names() and "down" not in s.e.act.names())
    s.frames(0.5, lambda p: make_hand(fingers=(1, 0, 0, 0), pinch="ti", dx=-30 + 30 * p), lambda p: make_hand(fingers=(1, 0, 0, 0), pinch="ti", dx=30 - 30 * p))
    z2 = sum(x[1] for x in s.log if x[0] == "ctrl_wheel")
    check("two-hand pinch-in = zoom out", z2 < z)


def swipes():
    s = Sim()
    s.hold(1.0, fingers=(1, 1, 1, 1), thumb="ext")
    s.frames(0.35, lambda p: make_hand(fingers=(1, 1, 1, 1), thumb="ext", dx=200 * p))
    check("open palm swipe right = Alt+Tab", ("alt_tab", False) in s.log)
    s.frames(0.35, lambda p: make_hand(fingers=(1, 1, 1, 1), thumb="ext", dx=200 - 200 * p))
    check("return stroke does NOT trigger a second command", s.e.act.names().count("alt_tab") == 1)

    s = Sim()
    s.hold(1.0, fingers=(1, 1, 1, 1), thumb="ext")
    s.frames(0.35, lambda p: make_hand(fingers=(1, 1, 1, 1), thumb="ext", dy=-100 * p))
    check("open palm swipe up = maximize", "window_up" in s.e.act.names())
    s = Sim()
    s.hold(1.0, fingers=(1, 1, 1, 1), thumb="ext")
    s.frames(0.35, lambda p: make_hand(fingers=(1, 1, 1, 1), thumb="ext", dy=100 * p))
    check("open palm swipe down = minimize", "window_down" in s.e.act.names())

    s = Sim()
    s.frames(0.5, lambda p: make_hand(fingers=(1, 1, 1, 1), thumb="ext", dy=150 - 250 * p))  # raising hand into view
    check("raising hand into view does not fire a command", not any(n in s.e.act.names() for n in ("window_up", "alt_tab", "window_down")))


def media():
    s = Sim()
    s.hold(1.4, fingers=(1, 0, 0, 1))
    check("hold horns = play/pause once", s.e.act.names().count("media") == 1 and ("media", "play") in s.log)
    s = Sim()
    s.hold(1.4, fingers=(0, 0, 0, 1), thumb="ext")
    check("hold shaka = mute", ("media", "mute") in s.log)
    s = Sim()
    s.hold(1.5, thumb="up")
    check("thumb up repeats volume up", s.e.act.names().count("media") >= 3 and ("media", "vol_up") in s.log)
    s = Sim()
    s.hold(1.0, fingers=(1, 0, 0, 1))
    s.frames(0.35, lambda p: make_hand(fingers=(1, 0, 0, 1), dx=200 * p))
    check("horns swipe right = next track", ("media", "next") in s.log)
    s = Sim()
    s.hold(2.0)
    check("fist = nothing happens", [n for n in s.e.act.names() if n not in ("stop_move", "freeze")] == [])


def launcher():
    s = Sim()
    s.hold(1.8, fingers=(1, 1, 1, 1))
    check("four fingers held still opens launcher", s.e.lm_active)
    s.hold(1.2, fingers=(1, 1, 1, 1))
    check("still holding four fingers does not auto-pick", s.e.lm_active and "launch" not in s.e.act.names())
    s.hold(1.2, fingers=(1, 0, 0, 0))
    check("hold one finger launches slot 1", any(x[0] == "launch" and x[2] == "chrome" for x in s.log))
    check("launcher closed afterwards", not s.e.lm_active)
    s = Sim()
    s.hold(1.8, fingers=(1, 1, 1, 1))
    s.hold(0.3, fingers=(0, 0, 0, 0))
    s.hold(1.2, fingers=(0, 0, 0, 0))
    check("fist cancels launcher", not s.e.lm_active and "launch" not in s.e.act.names())


def safety():
    s = Sim()
    s.frames(3.0, lambda p: make_hand(fingers=(1, 1, 1, 1), thumb="ext", dx=-120), lambda p: make_hand(fingers=(1, 1, 1, 1), thumb="ext", dx=120))
    check("two open palms 2.5 s = emergency stop", s.e._stop.is_set())
    f = OneEuro(1.0, 0.02)
    out = [f(100 + (3 if i % 2 else -3), i / 30) for i in range(60)]
    check("One-Euro filter removes jitter", max(out[30:]) - min(out[30:]) < 3.0)


if __name__ == "__main__":
    for fn in (poses, click_and_drag, scroll_zoom, swipes, media, launcher, safety):
        print(f"--- {fn.__name__}")
        fn()
    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)
