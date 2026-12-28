"""Runs the camera loop on a background thread and feeds the enabled detectors."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

import cv2

from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.vision.camera import Camera
from mirror.vision.models import ensure_model

log = logging.getLogger(__name__)


class VisionManager:
    def __init__(self, settings: Settings, bus: EventBus, on_status: Callable[[bool], None] | None = None) -> None:
        self.settings = settings
        self.bus = bus
        self.on_status = on_status or (lambda ok: None)
        self.camera = Camera(settings.camera)
        self.hands = None
        self.faces = None   # Phase 2
        self.pose = None    # Phase 4
        self._thread: threading.Thread | None = None
        self._running = False
        self.fps = 0.0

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
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            if self.hands is not None:
                try:
                    self.hands.process(rgb, ts_ms, now)
                except Exception:
                    log.exception("Hand tracking error")
                    self.hands = None

            frames += 1
            if now - last_report >= 5.0:
                self.fps = frames / (now - last_report)
                frames, last_report = 0, now
                self.bus.publish("system.vision", {"fps": round(self.fps, 1), "hands": self.hands is not None},
                                 retain=True)
        log.info("Vision loop ended")
