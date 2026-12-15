"""Webcam capture on its own thread so the tracker always gets the *newest* frame (no buffering lag)."""
from __future__ import annotations

import sys
import threading
import time


class CameraStream:
    def __init__(self, cfg):
        self.cfg = cfg
        self.cap = None
        self.frame = None
        self.frame_id = 0
        self.failed = False
        self._cond = threading.Condition()
        self._running = False
        self._thread = None

    def open(self) -> bool:
        import cv2
        idx = self.cfg.camera_index
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(idx)
        if not cap.isOpened():
            return False
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # MJPG = 30 fps on most webcams
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.frame_width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.frame_height)
        cap.set(cv2.CAP_PROP_FPS, 30)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok, _ = cap.read()
        if not ok:
            cap.release()
            return False
        self.cap = cap
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="camera", daemon=True)
        self._thread.start()
        return True

    def _loop(self) -> None:
        fails = 0
        while self._running:
            ok, frame = self.cap.read()
            if not ok:
                fails += 1
                if fails > 150:
                    self.failed = True
                    break
                time.sleep(0.01)
                continue
            fails = 0
            with self._cond:
                self.frame = frame
                self.frame_id += 1
                self._cond.notify_all()
        with self._cond:
            self._cond.notify_all()

    def wait(self, last_id: int, timeout: float = 0.5):
        with self._cond:
            self._cond.wait_for(lambda: self.frame_id != last_id or self.failed or not self._running, timeout)
            if self.frame_id != last_id and self.frame is not None:
                return self.frame, self.frame_id
        return None

    def close(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.frame = None
