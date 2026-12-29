"""Hand tracking with the MediaPipe Tasks HandLandmarker → gesture events on the bus."""

from __future__ import annotations

import contextlib
import logging
from pathlib import Path

import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from mirror.core.bus import EventBus
from mirror.core.config import GesturesConfig
from mirror.vision.gestures import GestureStateMachine, pinch_ratio

log = logging.getLogger(__name__)

INDEX_TIP = 8


class HandTracker:
    def __init__(self, cfg: GesturesConfig, model_path: Path, bus: EventBus) -> None:
        self.cfg = cfg
        self.bus = bus
        self.machine = GestureStateMachine(cfg)
        options = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.landmarker = mp_vision.HandLandmarker.create_from_options(options)
        self._last_ts = -1

    def process(self, frame_rgb: np.ndarray, ts_ms: int, t: float) -> None:
        if ts_ms <= self._last_ts:  # VIDEO mode needs strictly increasing timestamps
            ts_ms = self._last_ts + 1
        self._last_ts = ts_ms
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
        result = self.landmarker.detect_for_video(image, ts_ms)

        if result.hand_landmarks:
            lm = result.hand_landmarks[0]
            tip = lm[INDEX_TIP]
            events = self.machine.update(tip.x, tip.y, pinch_ratio(lm), t)
        else:
            events = self.machine.hand_lost()

        for ev in events:
            self.bus.publish(f"vision.{ev.type}", ev.data)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.landmarker.close()
