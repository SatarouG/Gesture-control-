"""MediaPipe hand tracker wrapper. Runs 100 % locally.

Uses the classic `mp.solutions.hands` (model is bundled inside the pip wheel, no download).
If a future MediaPipe build removes it, falls back to the Tasks API, which needs a one-time download of
the small `hand_landmarker.task` model file (the only network access the app can ever make; no video is sent).
"""
from __future__ import annotations

import os
import time
import urllib.request

import numpy as np

from config import config_dir

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")


class HandTracker:
    def __init__(self, complexity: int = 1, det: float = 0.6, trk: float = 0.6):
        import mediapipe as mp
        self._mp = mp
        self._last_ts = 0
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            self.mode = "solutions"
            self._h = mp.solutions.hands.Hands(
                static_image_mode=False, max_num_hands=2, model_complexity=int(complexity),
                min_detection_confidence=det, min_tracking_confidence=trk)
        else:
            from mediapipe.tasks import python as mpt
            from mediapipe.tasks.python import vision
            self.mode = "tasks"
            options = vision.HandLandmarkerOptions(
                base_options=mpt.BaseOptions(model_asset_path=self._ensure_model()),
                running_mode=vision.RunningMode.VIDEO, num_hands=2,
                min_hand_detection_confidence=det, min_hand_presence_confidence=det,
                min_tracking_confidence=trk)
            self._h = vision.HandLandmarker.create_from_options(options)

    @staticmethod
    def _ensure_model() -> str:
        path = os.path.join(config_dir(), "hand_landmarker.task")
        if not os.path.exists(path):
            urllib.request.urlretrieve(MODEL_URL, path)  # noqa: S310 - fixed https URL, model file only
        return path

    def process(self, rgb: np.ndarray):
        """rgb: HxWx3 uint8. Returns [(label, [(x, y, z) x 21])] with normalized coordinates."""
        rgb = np.ascontiguousarray(rgb)
        out = []
        if self.mode == "solutions":
            rgb.flags.writeable = False
            res = self._h.process(rgb)
            if res.multi_hand_landmarks:
                for lms, hd in zip(res.multi_hand_landmarks, res.multi_handedness):
                    out.append((hd.classification[0].label, [(p.x, p.y, p.z) for p in lms.landmark]))
        else:
            mp = self._mp
            ts = max(int(time.monotonic() * 1000), self._last_ts + 1)
            self._last_ts = ts
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            res = self._h.detect_for_video(img, ts)
            for lms, hd in zip(res.hand_landmarks, res.handedness):
                out.append((hd[0].category_name, [(p.x, p.y, p.z) for p in lms]))
        return out

    def close(self) -> None:
        try:
            self._h.close()
        except Exception:
            pass
