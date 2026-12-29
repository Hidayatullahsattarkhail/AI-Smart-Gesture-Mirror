"""Camera capture: a webcam through OpenCV, or an OAK-D through DepthAI if requested."""

from __future__ import annotations

import logging

import cv2
import numpy as np

from mirror.core.config import CameraConfig

log = logging.getLogger(__name__)

try:
    import depthai as dai
    DEPTHAI_AVAILABLE = True
except ImportError:
    DEPTHAI_AVAILABLE = False


class Camera:
    def __init__(self, cfg: CameraConfig) -> None:
        self.cfg = cfg
        self.use_oakd = cfg.use_oakd and DEPTHAI_AVAILABLE
        self.cap: cv2.VideoCapture | None = None
        self.device = None
        self.queue = None
        if cfg.use_oakd and not DEPTHAI_AVAILABLE:
            log.warning("camera.use_oakd is set but 'depthai' is not installed; using the webcam")

    def open(self) -> bool:
        if self.use_oakd:
            try:
                return self._open_oakd()
            except Exception as e:
                log.warning("OAK-D failed (%s); falling back to webcam", e)
                self.use_oakd = False
        return self._open_webcam()

    def _open_webcam(self) -> bool:
        backend = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") and _is_windows() else cv2.CAP_ANY
        self.cap = cv2.VideoCapture(self.cfg.device_id, backend)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(self.cfg.device_id)
        if not self.cap.isOpened():
            log.error("Could not open camera %s", self.cfg.device_id)
            return False
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.height)
        self.cap.set(cv2.CAP_PROP_FPS, self.cfg.fps)
        w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        log.info("Camera %s opened at %dx%d", self.cfg.device_id, w, h)
        return True

    def _open_oakd(self) -> bool:
        pipeline = dai.Pipeline()
        cam = pipeline.create(dai.node.ColorCamera)
        cam.setPreviewSize(self.cfg.width, self.cfg.height)
        cam.setInterleaved(False)
        cam.setColorOrder(dai.ColorCameraProperties.ColorOrder.BGR)
        cam.setFps(self.cfg.fps)
        xout = pipeline.create(dai.node.XLinkOut)
        xout.setStreamName("rgb")
        cam.preview.link(xout.input)
        self.device = dai.Device(pipeline)
        self.queue = self.device.getOutputQueue(name="rgb", maxSize=4, blocking=False)
        log.info("OAK-D camera opened")
        return True

    def read(self) -> np.ndarray | None:
        """Next BGR frame, horizontally mirrored when ``cfg.mirror`` is set."""
        frame = None
        if self.use_oakd:
            pkt = self.queue.tryGet() if self.queue else None
            frame = pkt.getCvFrame() if pkt is not None else None
        elif self.cap is not None:
            ok, f = self.cap.read()
            frame = f if ok else None
        if frame is not None and self.cfg.mirror:
            frame = cv2.flip(frame, 1)
        return frame

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        if self.device is not None:
            self.device.close()
            self.device = None


def _is_windows() -> bool:
    import platform
    return platform.system() == "Windows"
