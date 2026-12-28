"""Model files used by the vision pipeline, downloaded once into ``models/``."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

MODEL_URLS: dict[str, str] = {
    "hand_landmarker.task":
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
    "pose_landmarker_lite.task":
        "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
    "pose_landmarker_full.task":
        "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task",
    "face_detection_yunet_2023mar.onnx":
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx":
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}


def ensure_model(models_dir: Path, name: str) -> Path:
    """Return the local path of ``name``, downloading it if missing."""
    models_dir.mkdir(parents=True, exist_ok=True)
    path = models_dir / name
    if path.exists() and path.stat().st_size > 10_000:
        return path
    url = MODEL_URLS.get(name)
    if not url:
        raise FileNotFoundError(f"Model {name} not found in {models_dir} and no download URL is known")
    log.info("Downloading %s …", name)
    tmp = path.with_suffix(path.suffix + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
    if tmp.stat().st_size < 10_000:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Download of {name} looks truncated")
    tmp.replace(path)
    log.info("Saved %s (%.1f MB)", path.name, path.stat().st_size / 1e6)
    return path
