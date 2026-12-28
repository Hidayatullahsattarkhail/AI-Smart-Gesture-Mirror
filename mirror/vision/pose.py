"""Body pose with the MediaPipe Tasks PoseLandmarker → plain landmark tuples for the coach."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from pathlib import Path

import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from mirror.fitness.exercises import Point, to_points

log = logging.getLogger(__name__)


class PoseTracker:
    def __init__(self, model_path: Path, on_pose: Callable[[list[Point], float], None]) -> None:
        options = mp_vision.PoseLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
            running_mode=mp_vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=0.5,
            min_pose_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.landmarker = mp_vision.PoseLandmarker.create_from_options(options)
        self.on_pose = on_pose
        self._last_ts = -1
        self.seen = False

    def process(self, frame_rgb: np.ndarray, ts_ms: int, t: float) -> bool:
        if ts_ms <= self._last_ts:
            ts_ms = self._last_ts + 1
        self._last_ts = ts_ms
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
        result = self.landmarker.detect_for_video(image, ts_ms)
        if result.pose_landmarks:
            self.seen = True
            self.on_pose(to_points(result.pose_landmarks[0]), t)
            return True
        self.seen = False
        return False

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.landmarker.close()
