"""Who is standing at the mirror? Face detection (YuNet) + recognition (SFace), both from OpenCV.

Publishes:
  vision.presence  {present: bool, faces: n}
  vision.identity  {user_id, name, confidence}   (user_id None when nobody known is there)

Enrolment collects several embeddings for a user over consecutive frames and
stores them in the database; matching compares against every stored
embedding and requires the same person for ``confirm_frames`` frames before
announcing a switch, so the mirror never flickers between people.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from mirror.core.bus import EventBus
from mirror.core.config import FacesConfig
from mirror.core.store import Store

log = logging.getLogger(__name__)


@dataclass
class EnrolJob:
    user_id: int
    needed: int = 5
    timeout_s: float = 20.0
    started: float = field(default_factory=time.time)
    collected: list[np.ndarray] = field(default_factory=list)
    done: bool = False
    error: str | None = None

    @property
    def expired(self) -> bool:
        return time.time() - self.started > self.timeout_s

    def status(self) -> dict[str, Any]:
        return {"active": not self.done, "user_id": self.user_id, "collected": len(self.collected),
                "needed": self.needed, "done": self.done, "error": self.error}


class FaceRecognizer:
    def __init__(self, cfg: FacesConfig, detector_model: Path, recognizer_model: Path, store: Store, bus: EventBus,
                 input_size: tuple[int, int] = (640, 480)) -> None:
        self.cfg = cfg
        self.store = store
        self.bus = bus
        self.input_size = input_size
        self.detector = cv2.FaceDetectorYN.create(str(detector_model), "", input_size, 0.7, 0.3, 5)
        self.recognizer = cv2.FaceRecognizerSF.create(str(recognizer_model), "")
        self._lock = threading.Lock()
        self.known: list[tuple[int, str, np.ndarray]] = []
        self.reload()

        self.present = False
        self.last_face_t = 0.0
        self.face_count = 0
        self.current_user_id: int | None = None
        self.current_name: str | None = None
        self._candidate: tuple[int | None, int] = (None, 0)
        self.enrol: EnrolJob | None = None
        self.last_scores: dict[int, float] = {}

    # ------------------------------------------------------------ known faces
    def reload(self) -> None:
        with self._lock:
            self.known = [(uid, name, np.asarray(emb, dtype=np.float32).reshape(1, -1))
                          for uid, name, emb in self.store.all_face_embeddings()]
        log.info("Face recognition: %d embeddings for %d people", len(self.known), len({k[0] for k in self.known}))

    def start_enrolment(self, user_id: int, samples: int = 5, timeout_s: float = 20.0) -> EnrolJob:
        self.enrol = EnrolJob(user_id=user_id, needed=max(1, samples), timeout_s=timeout_s)
        return self.enrol

    def enrol_status(self) -> dict[str, Any] | None:
        return self.enrol.status() if self.enrol else None

    # --------------------------------------------------------------- per frame
    def process(self, frame_bgr: np.ndarray, t: float | None = None) -> None:
        if t is None:
            t = time.time()
        h, w = frame_bgr.shape[:2]
        if (w, h) != self.input_size:
            self.input_size = (w, h)
            self.detector.setInputSize(self.input_size)
        _, faces = self.detector.detect(frame_bgr)
        n = 0 if faces is None else len(faces)
        self.face_count = n

        if n:
            self.last_face_t = t
            if not self.present:
                self.present = True
                self.bus.publish("vision.presence", {"present": True, "faces": n})
        elif self.present and t - self.last_face_t > self.cfg.presence_timeout_s:
            self.present = False
            self.bus.publish("vision.presence", {"present": False, "faces": 0})
            self._set_identity(None, None, 0.0)

        if not n:
            if self.enrol and self.enrol.expired:
                self._finish_enrol("No face seen in front of the camera")
            return

        face = max(faces, key=lambda f: f[2] * f[3])  # largest = closest
        embedding = self.embed(frame_bgr, face)
        if embedding is None:
            return

        if self.enrol and not self.enrol.done:
            self.enrol.collected.append(embedding)
            if len(self.enrol.collected) >= self.enrol.needed:
                self._finish_enrol(None)
            elif self.enrol.expired:
                self._finish_enrol("Timed out")
            return

        user_id, name, score = self.match(embedding)
        self._confirm(user_id, name, score)

    def embed(self, frame_bgr: np.ndarray, face: np.ndarray) -> np.ndarray | None:
        try:
            aligned = self.recognizer.alignCrop(frame_bgr, face)
            return np.asarray(self.recognizer.feature(aligned), dtype=np.float32).reshape(1, -1)
        except cv2.error as e:
            log.debug("embedding failed: %s", e)
            return None

    def match(self, embedding: np.ndarray) -> tuple[int | None, str | None, float]:
        best: tuple[int | None, str | None, float] = (None, None, 0.0)
        scores: dict[int, float] = {}
        with self._lock:
            known = list(self.known)
        for uid, name, ref in known:
            score = float(self.recognizer.match(embedding, ref, cv2.FaceRecognizerSF_FR_COSINE))
            scores[uid] = max(scores.get(uid, -1.0), score)
            if score > best[2]:
                best = (uid, name, score)
        self.last_scores = scores
        if best[2] >= self.cfg.match_threshold:
            return best
        return None, None, best[2]

    # ---------------------------------------------------------------- internals
    def _confirm(self, user_id: int | None, name: str | None, score: float) -> None:
        if user_id is None:
            # Unknown face: keep the current person (they may just have turned away) unless we have
            # seen "unknown" for a long stretch.
            cand, count = self._candidate
            self._candidate = (None, count + 1) if cand is None else (None, 1)
            if self.current_user_id is not None and self._candidate[1] >= self.cfg.confirm_frames * 4:
                self._set_identity(None, None, score)
            return
        cand, count = self._candidate
        self._candidate = (user_id, count + 1) if cand == user_id else (user_id, 1)
        if self._candidate[1] >= self.cfg.confirm_frames and user_id != self.current_user_id:
            self._set_identity(user_id, name, score)

    def _set_identity(self, user_id: int | None, name: str | None, score: float) -> None:
        if user_id == self.current_user_id:
            return
        self.current_user_id, self.current_name = user_id, name
        self._candidate = (user_id, 0)
        if user_id is not None:
            self.store.touch_user(user_id)
        self.bus.publish("vision.identity", {"user_id": user_id, "name": name, "confidence": round(score, 3)})

    def _finish_enrol(self, error: str | None) -> None:
        job = self.enrol
        if job is None:
            return
        job.done = True
        job.error = error
        if job.collected:
            for emb in job.collected:
                self.store.add_face_embedding(job.user_id, emb.flatten().tolist())
            self.reload()
            self._candidate = (None, 0)
            log.info("Enrolled %d face samples for user %d", len(job.collected), job.user_id)
        self.bus.publish("vision.enrolment", job.status())


def time_of_day_greeting(name: str, lang: str = "en", hour: int | None = None) -> str:
    hour = time.localtime().tm_hour if hour is None else hour
    if lang == "ur":
        part = "صبح بخیر" if 5 <= hour < 12 else "السلام علیکم" if hour < 17 else "شام بخیر" if hour < 21 else "السلام علیکم"
        return f"{part}، {name}!"
    part = "Good morning" if 5 <= hour < 12 else "Good afternoon" if hour < 17 else "Good evening" if hour < 22 else "Hello"
    return f"{part}, {name}!"
