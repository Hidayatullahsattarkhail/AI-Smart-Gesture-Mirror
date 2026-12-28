"""Runs the camera loop on a background thread and feeds the enabled detectors."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import cv2

from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import Store
from mirror.vision.camera import Camera
from mirror.vision.models import ensure_model

FACE_DETECTOR_MODEL = "face_detection_yunet_2023mar.onnx"
FACE_RECOGNIZER_MODEL = "face_recognition_sface_2021dec.onnx"

log = logging.getLogger(__name__)


class VisionManager:
    def __init__(self, settings: Settings, bus: EventBus, on_status: Callable[[bool], None] | None = None,
                 store: Store | None = None, fitness: Any | None = None) -> None:
        self.settings = settings
        self.bus = bus
        self.store = store
        self.fitness = fitness
        self.on_status = on_status or (lambda ok: None)
        self.camera = Camera(settings.camera)
        self.hands = None
        self.faces: Any = None
        self.pose = None    # Phase 4
        self._thread: threading.Thread | None = None
        self._running = False
        self.fps = 0.0
        self._frame_lock = threading.Lock()
        self._latest_frame = None
        self.faces_every_n = 3  # run face recognition on every 3rd frame

    # ------------------------------------------------------------ frames
    def latest_jpeg(self, quality: int = 85) -> bytes | None:
        with self._frame_lock:
            frame = None if self._latest_frame is None else self._latest_frame.copy()
        if frame is None:
            return None
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        return buf.tobytes() if ok else None

    def start_enrolment(self, user_id: int, samples: int = 5) -> dict[str, Any] | None:
        if self.faces is None:
            return None
        return self.faces.start_enrolment(user_id, samples).status()

    def enrol_status(self) -> dict[str, Any] | None:
        return self.faces.enrol_status() if self.faces is not None else None

    def reload_faces(self) -> None:
        if self.faces is not None:
            self.faces.reload()

    def _pose_wanted(self, frame_no: int) -> bool:
        """Pose runs every frame during a workout, otherwise occasionally for posture checks."""
        if self.fitness is None:
            return False
        if self.fitness.active:
            return True
        cfg = self.settings.fitness
        if not cfg.posture_alerts or frame_no % cfg.posture_every_n_frames:
            return False
        return bool(self.faces is None or self.faces.present)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="vision", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
        for det in (self.hands, self.faces, self.pose):
            if det is not None:
                det.close()
        self.camera.release()

    # ------------------------------------------------------------------ loop
    def _setup(self) -> bool:
        if not self.camera.open():
            self.on_status(False)
            return False
        self.on_status(True)
        if self.settings.gestures.enabled:
            try:
                from mirror.vision.hands import HandTracker
                path = ensure_model(self.settings.models_dir, self.settings.gestures.hand_model)
                self.hands = HandTracker(self.settings.gestures, path, self.bus)
                log.info("Hand tracking ready")
            except Exception:
                log.exception("Hand tracking unavailable")
        if self.settings.faces.enabled and self.store is not None:
            try:
                from mirror.vision.faces import FaceRecognizer
                det = ensure_model(self.settings.models_dir, FACE_DETECTOR_MODEL)
                rec = ensure_model(self.settings.models_dir, FACE_RECOGNIZER_MODEL)
                self.faces = FaceRecognizer(self.settings.faces, det, rec, self.store, self.bus,
                                            (self.settings.camera.width, self.settings.camera.height))
                log.info("Face recognition ready")
            except Exception:
                log.exception("Face recognition unavailable")
        if self.settings.fitness.enabled and self.fitness is not None:
            try:
                from mirror.vision.pose import PoseTracker
                path = ensure_model(self.settings.models_dir, self.settings.fitness.pose_model)
                self.pose = PoseTracker(path, self.fitness.on_pose)
                log.info("Pose tracking ready")
            except Exception:
                log.exception("Pose tracking unavailable")
        return True

    def _run(self) -> None:
        try:
            if not self._setup():
                log.warning("Vision pipeline stopped: no camera")
                return
        except Exception:
            log.exception("Vision setup failed")
            self.on_status(False)
            return

        t0 = time.monotonic()
        frames = 0
        last_report = t0
        while self._running:
            frame = self.camera.read()
            if frame is None:
                time.sleep(0.01)
                continue
            now = time.monotonic()
            ts_ms = int((now - t0) * 1000)
            with self._frame_lock:
                self._latest_frame = frame
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            if self.hands is not None:
                try:
                    self.hands.process(rgb, ts_ms, now)
                except Exception:
                    log.exception("Hand tracking error")
                    self.hands = None

            if self.pose is not None and self._pose_wanted(frames):
                try:
                    self.pose.process(rgb, ts_ms, time.time())
                except Exception:
                    log.exception("Pose tracking error")
                    self.pose = None

            if self.faces is not None and frames % self.faces_every_n == 0:
                try:
                    self.faces.process(frame, time.time())
                except Exception:
                    log.exception("Face recognition error")
                    self.faces = None

            frames += 1
            if now - last_report >= 5.0:
                self.fps = frames / (now - last_report)
                frames, last_report = 0, now
                self.bus.publish("system.vision", {"fps": round(self.fps, 1), "hands": self.hands is not None,
                                                   "faces": self.faces is not None,
                                                   "present": bool(self.faces and self.faces.present)}, retain=True)
        log.info("Vision loop ended")
