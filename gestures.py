"""Hand-pose analysis: turns 21 MediaPipe landmarks into finger states, pinch ratios and a pose name.

Everything is computed from distances/angles relative to palm size, so it is independent of how far
you sit from the camera and of hand rotation.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
    (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]

# (mcp, pip, tip) for index, middle, ring, pinky
_FINGERS = ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))


def _d(a, b) -> float:
    return math.dist(a, b)


def _angle(a, b, c) -> float:
    v1 = (a[0] - b[0], a[1] - b[1], a[2] - b[2])
    v2 = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
    n1 = math.sqrt(sum(x * x for x in v1))
    n2 = math.sqrt(sum(x * x for x in v2))
    if n1 * n2 < 1e-9:
        return 180.0
    cos = max(-1.0, min(1.0, sum(p * q for p, q in zip(v1, v2)) / (n1 * n2)))
    return math.degrees(math.acos(cos))


@dataclass
class HandFeatures:
    palm: float                 # wrist -> middle-knuckle length in pixels
    fingers: tuple              # (index, middle, ring, pinky) extended?
    thumb_ratio: float
    thumb_ext: bool
    thumb_dir: str              # up / down / side
    pinch_ti: float             # thumb tip <-> index tip / palm
    pinch_tm: float             # thumb tip <-> middle tip / palm
    pose: str
    knuckle: tuple              # normalized (x, y): stable "cursor anchor" between index & middle knuckles
    wrist_x: float
    pinch_pt: tuple             # pixel midpoint of thumb tip and index tip


def analyze(norm, W: int, H: int) -> HandFeatures:
    P = [(x * W, y * H, z * W) for (x, y, z) in norm]
    palm = max(_d(P[0], P[9]), 1.0)

    ext = []
    for mcp, pip, tip in _FINGERS:
        longer = _d(P[tip], P[0]) > _d(P[pip], P[0]) * 1.08
        straight = _angle(P[mcp], P[pip], P[tip]) > 135.0
        ext.append(bool(longer and straight))
    fingers = tuple(ext)

    thumb_ratio = _d(P[4], P[5]) / palm
    thumb_ext = thumb_ratio > 0.5 and _angle(P[2], P[3], P[4]) > 140.0
    vx, vy = P[4][0] - P[2][0], P[4][1] - P[2][1]
    ln = math.hypot(vx, vy)
    ny = vy / ln if ln > 1e-6 else 0.0
    thumb_dir = "up" if ny < -0.7 else ("down" if ny > 0.7 else "side")

    pinch_ti = _d(P[4], P[8]) / palm
    pinch_tm = _d(P[4], P[12]) / palm

    n = sum(fingers)
    if n == 0:
        if thumb_ext and thumb_dir == "up":
            pose = "THUMB_UP"
        elif thumb_ext and thumb_dir == "down":
            pose = "THUMB_DOWN"
        else:
            pose = "FIST"
    elif fingers == (True, False, False, False):
        pose = "POINT"
    elif fingers == (True, True, False, False):
        pose = "SCROLL"
    elif fingers == (True, True, True, False):
        pose = "ZOOM3"
    elif n == 4:
        pose = "OPEN" if thumb_ext else "FOUR"
    elif fingers == (True, False, False, True):
        pose = "HORNS"
    elif fingers == (False, False, False, True) and thumb_ext:
        pose = "SHAKA"
    else:
        pose = "NONE"

    knuckle = ((norm[5][0] + norm[9][0]) / 2.0, (norm[5][1] + norm[9][1]) / 2.0)
    pinch_pt = ((P[4][0] + P[8][0]) / 2.0, (P[4][1] + P[8][1]) / 2.0)
    return HandFeatures(palm, fingers, thumb_ratio, thumb_ext, thumb_dir, pinch_ti, pinch_tm,
                        pose, knuckle, P[0][0], pinch_pt)


class HandObs:
    """One detected hand in one frame."""

    __slots__ = ("label", "norm", "W", "H", "f", "pinch", "rpinch")

    def __init__(self, label: str, norm, W: int, H: int):
        self.label = label
        self.norm = norm
        self.W = W
        self.H = H
        self.f = analyze(norm, W, H)
        self.pinch = False      # debounced thumb+index pinch (left click / drag)
        self.rpinch = False     # debounced thumb+middle pinch (right click)
