"""Persistent settings, stored in %APPDATA%\\GestureControl\\config.json."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields

APP_NAME = "GestureControl"


def config_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def config_path() -> str:
    return os.path.join(config_dir(), "config.json")


def default_launcher() -> list:
    return [
        {"name": "Chrome", "cmd": "chrome"},
        {"name": "File Explorer", "cmd": "explorer"},
        {"name": "Word", "cmd": "winword"},
        {"name": "Excel", "cmd": "excel"},
        {"name": "Notepad", "cmd": "notepad"},
    ]


@dataclass
class Config:
    # camera
    camera_index: int = 0
    frame_width: int = 640
    frame_height: int = 480
    mirror: bool = True
    model_complexity: int = 1          # 0 = fast, 1 = accurate
    preferred_hand: str = "Either"     # Either / Right / Left

    # cursor mapping: the box (fractions of the camera frame) that maps to the whole screen
    region_x0: float = 0.22
    region_x1: float = 0.78
    region_y0: float = 0.20
    region_y1: float = 0.70
    sensitivity: float = 1.0
    smoothing: float = 0.5             # 0 = raw, 1 = very smooth

    # click / drag
    pinch_on: float = 0.28             # thumb-index distance / palm size that counts as a pinch
    pinch_off_factor: float = 1.45     # hysteresis: release when ratio > pinch_on * this
    hold_to_drag: float = 0.30         # seconds of holding a pinch before a drag starts
    drag_px: int = 35                  # or: move this far while pinched to start a drag

    # scroll / zoom
    scroll_speed: float = 1.0
    zoom_speed: float = 1.0
    invert_scroll: bool = False

    # command gestures
    swipe_dist: float = 0.22           # fraction of frame width for a swipe
    swipe_cooldown: float = 0.8
    dwell: float = 0.7                 # hold time for play/pause, mute
    launcher_hold: float = 1.2         # hold "four fingers" this long to open the launcher
    launcher_dwell: float = 0.9        # hold a number this long to pick an app
    lost_timeout: float = 0.5          # release everything if the hand vanishes this long

    # safety / feedback
    two_palm_stop: bool = True         # both open palms for 2.5 s = emergency stop
    practice_mode: bool = False
    beep: bool = True
    show_preview: bool = True

    launcher: list = field(default_factory=default_launcher)


def load() -> Config:
    cfg = Config()
    try:
        with open(config_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return cfg
    known = {f.name: f for f in fields(Config)}
    for key, value in data.items():
        if key not in known:
            continue
        try:
            current = getattr(cfg, key)
            if isinstance(current, bool):
                value = bool(value)
            elif isinstance(current, int):
                value = int(value)
            elif isinstance(current, float):
                value = float(value)
            setattr(cfg, key, value)
        except (TypeError, ValueError):
            pass
    # keep exactly 5 launcher slots
    items = [x for x in cfg.launcher if isinstance(x, dict)]
    while len(items) < 5:
        items.append({"name": "", "cmd": ""})
    cfg.launcher = items[:5]
    return cfg


def save(cfg: Config) -> None:
    try:
        with open(config_path(), "w", encoding="utf-8") as fh:
            json.dump(asdict(cfg), fh, indent=2)
    except OSError:
        pass


def reset(cfg: Config) -> None:
    fresh = Config()
    for f in fields(Config):
        setattr(cfg, f.name, getattr(fresh, f.name))
