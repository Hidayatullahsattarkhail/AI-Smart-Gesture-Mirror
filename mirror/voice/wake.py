"""Offline wake-word spotting with VOSK, restricted to the wake phrases for accuracy."""

from __future__ import annotations

import contextlib
import json
import logging
import shutil
import tempfile
import zipfile
from pathlib import Path

import httpx
import numpy as np

log = logging.getLogger(__name__)

try:
    from vosk import KaldiRecognizer, Model, SetLogLevel
    VOSK_AVAILABLE = True
except ImportError:
    VOSK_AVAILABLE = False

MODEL_URL = "https://alphacephei.com/vosk/models/{name}.zip"


def ensure_vosk_model(models_dir: Path, name: str) -> Path:
    """Download and extract a VOSK model into ``models_dir`` if it is not there yet."""
    for candidate in (models_dir / name, Path(name)):
        if candidate.is_dir():
            return candidate
    models_dir.mkdir(parents=True, exist_ok=True)
    url = MODEL_URL.format(name=name)
    log.info("Downloading VOSK model %s (about 40 MB) …", name)
    tmp_dir = Path(tempfile.mkdtemp(prefix="vosk_"))
    zip_path = tmp_dir / f"{name}.zip"
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
            r.raise_for_status()
            with open(zip_path, "wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
        with zipfile.ZipFile(zip_path) as z:
            for member in z.namelist():
                if member.startswith("/") or ".." in Path(member).parts:
                    raise RuntimeError(f"unsafe path in archive: {member}")
            z.extractall(tmp_dir)
        extracted = tmp_dir / name
        if not extracted.is_dir():
            raise RuntimeError("archive did not contain the expected folder")
        shutil.move(str(extracted), models_dir / name)
        log.info("VOSK model ready")
        return models_dir / name
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


class WakeWordDetector:
    def __init__(self, model_path: Path, phrases: list[str], sample_rate: int = 16000) -> None:
        if not VOSK_AVAILABLE:
            raise RuntimeError("vosk is not installed")
        with contextlib.suppress(Exception):
            SetLogLevel(-1)
        self.phrases = [p.lower().strip() for p in phrases if p.strip()]
        self.model = Model(str(model_path))
        grammar = json.dumps([*self.phrases, "[unk]"])
        self.rec = KaldiRecognizer(self.model, sample_rate, grammar)
        self.rec.SetWords(False)
        self._keywords = {w for p in self.phrases for w in p.split()} - {"hey", "hi", "hello", "a", "high", "ok", "okay"}

    def feed(self, frame: np.ndarray) -> bool:
        """Feed one int16 frame. Returns True the moment a wake phrase is heard."""
        data = frame.tobytes()
        if self.rec.AcceptWaveform(data):
            text = json.loads(self.rec.Result()).get("text", "")
        else:
            text = json.loads(self.rec.PartialResult()).get("partial", "")
        if text and self._matches(text):
            self.rec.Reset()
            return True
        return False

    def _matches(self, text: str) -> bool:
        words = set(text.lower().split())
        # Any full phrase, or the distinctive keyword(s) alone ("mirror") spoken clearly.
        return any(p in text for p in self.phrases) or bool(words & self._keywords)

    def reset(self) -> None:
        self.rec.Reset()


class VoskTranscriber:
    """English-only offline fallback speech-to-text using the same VOSK model."""

    def __init__(self, model: Model, sample_rate: int = 16000) -> None:
        self.rec = KaldiRecognizer(model, sample_rate)

    def transcribe(self, audio_int16: np.ndarray) -> str:
        self.rec.Reset()
        self.rec.AcceptWaveform(audio_int16.tobytes())
        return json.loads(self.rec.FinalResult()).get("text", "").strip()
