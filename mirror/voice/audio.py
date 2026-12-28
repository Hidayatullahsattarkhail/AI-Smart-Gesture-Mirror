"""Microphone input and speaker output through PortAudio (sounddevice)."""

from __future__ import annotations

import contextlib
import io
import logging
import queue
import threading
from collections.abc import Callable

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 480

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except Exception as _e:
    sd = None  # type: ignore[assignment]
    SOUNDDEVICE_AVAILABLE = False
    _SD_ERROR = _e

try:
    import soundfile as sf
    SOUNDFILE_AVAILABLE = True
except Exception:
    sf = None  # type: ignore[assignment]
    SOUNDFILE_AVAILABLE = False


class Microphone:
    """Continuous 16 kHz mono int16 capture; frames arrive in a queue."""

    def __init__(self, device: int | None = None) -> None:
        self.device = device
        self.frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=400)  # ~12 s backlog max
        self._stream = None

    @staticmethod
    def available() -> bool:
        if not SOUNDDEVICE_AVAILABLE:
            return False
        try:
            return any(d["max_input_channels"] > 0 for d in sd.query_devices())
        except Exception:
            return False

    def start(self) -> None:
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError(f"sounddevice unavailable: {_SD_ERROR}")

        def _cb(indata, frames, time_info, status):
            if status:
                log.debug("mic status: %s", status)
            with contextlib.suppress(queue.Full):
                self.frames.put_nowait(indata[:, 0].copy())

        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME_SAMPLES,
                                      device=self.device, callback=_cb)
        self._stream.start()
        log.info("Microphone open: %s", sd.query_devices(self.device or sd.default.device[0])["name"])

    def read(self, timeout: float = 1.0) -> np.ndarray | None:
        try:
            return self.frames.get(timeout=timeout)
        except queue.Empty:
            return None

    def drain(self) -> None:
        while not self.frames.empty():
            try:
                self.frames.get_nowait()
            except queue.Empty:
                break

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None


class Speaker:
    """Plays decoded audio; playback can be interrupted from another thread."""

    def __init__(self, device: int | None = None) -> None:
        self.device = device
        self._stop = threading.Event()
        self.playing = False

    @staticmethod
    def available() -> bool:
        if not SOUNDDEVICE_AVAILABLE:
            return False
        try:
            return any(d["max_output_channels"] > 0 for d in sd.query_devices())
        except Exception:
            return False

    def stop(self) -> None:
        self._stop.set()

    def play_bytes(self, data: bytes, on_start: Callable[[], None] | None = None) -> bool:
        """Decode an MP3/WAV/OGG buffer and play it. Returns False if it could not be played."""
        if not (SOUNDDEVICE_AVAILABLE and SOUNDFILE_AVAILABLE):
            log.warning("Audio playback unavailable (sounddevice/soundfile missing)")
            return False
        try:
            audio, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        except Exception as e:
            log.warning("Could not decode audio: %s", e)
            return False
        return self.play_array(audio, rate, on_start)

    def play_array(self, audio: np.ndarray, rate: int, on_start: Callable[[], None] | None = None) -> bool:
        if not SOUNDDEVICE_AVAILABLE:
            return False
        self._stop.clear()
        self.playing = True
        block = max(256, rate // 20)
        try:
            with sd.OutputStream(samplerate=rate, channels=audio.shape[1], dtype="float32",
                                 device=self.device) as stream:
                if on_start:
                    on_start()
                for i in range(0, len(audio), block):
                    if self._stop.is_set():
                        break
                    stream.write(np.ascontiguousarray(audio[i:i + block]))
            return True
        except Exception as e:
            log.warning("Playback failed: %s", e)
            return False
        finally:
            self.playing = False


def rms(frame: np.ndarray) -> float:
    if frame.size == 0:
        return 0.0
    f = frame.astype(np.float32)
    return float(np.sqrt(np.mean(f * f)))
