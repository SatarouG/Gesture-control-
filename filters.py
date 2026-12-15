"""Signal helpers: One-Euro filter (low-jitter / low-latency smoothing) and a debouncer."""
from __future__ import annotations

import math


class OneEuro:
    """One Euro filter (Casiez et al.). Heavy smoothing when slow, light when fast."""

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.02, d_cutoff: float = 1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.reset()

    def reset(self) -> None:
        self._x = None
        self._dx = 0.0
        self._t = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * max(cutoff, 1e-6))
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: float, t: float) -> float:
        if self._x is None or self._t is None:
            self._x, self._t, self._dx = x, t, 0.0
            return x
        dt = max(t - self._t, 1e-3)
        self._t = t
        dx = (x - self._x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx = a_d * dx + (1.0 - a_d) * self._dx
        cutoff = self.min_cutoff + self.beta * abs(self._dx)
        a = self._alpha(cutoff, dt)
        self._x = a * x + (1.0 - a) * self._x
        return self._x


class Debounce:
    """Boolean that only flips after N consecutive frames disagree with it."""

    def __init__(self, n_on: int = 2, n_off: int = 2):
        self.n_on = n_on
        self.n_off = n_off
        self.state = False
        self._count = 0

    def update(self, raw: bool) -> bool:
        if raw == self.state:
            self._count = 0
        else:
            self._count += 1
            if self._count >= (self.n_on if raw else self.n_off):
                self.state = raw
                self._count = 0
        return self.state

    def reset(self) -> None:
        self.state = False
        self._count = 0
