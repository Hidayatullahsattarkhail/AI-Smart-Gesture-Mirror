"""Voice activity detection: WebRTC VAD when available, adaptive energy threshold otherwise."""

from __future__ import annotations

import numpy as np

from mirror.voice.audio import SAMPLE_RATE, rms

try:
    import webrtcvad
    WEBRTC_AVAILABLE = True
except ImportError:
    WEBRTC_AVAILABLE = False


class VoiceActivity:
    def __init__(self, aggressiveness: int = 2) -> None:
        self._vad = webrtcvad.Vad(aggressiveness) if WEBRTC_AVAILABLE else None
        self.noise_floor = 300.0  # int16 RMS; adapts while silence is observed
        self._calibrated = 0

    def is_speech(self, frame: np.ndarray) -> bool:
        level = rms(frame)
        if self._vad is not None:
            try:
                speech = self._vad.is_speech(frame.tobytes(), SAMPLE_RATE)
            except Exception:
                speech = level > self.noise_floor * 3
        else:
            speech = level > max(self.noise_floor * 3, 500)
        if not speech:
            # slow adaptation to the room's noise floor
            self.noise_floor = self.noise_floor * 0.95 + level * 0.05
            self._calibrated += 1
        return speech
