"""Voice pipeline logic that can run without a microphone: VAD, utterance capture, STT packaging."""

import io
import wave

import numpy as np

from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.voice.audio import FRAME_SAMPLES, rms
from mirror.voice.vad import VoiceActivity


def silence(n):
    return [np.zeros(FRAME_SAMPLES, dtype=np.int16) for _ in range(n)]


def speech(n, amp=8000):
    rng = np.random.default_rng(0)
    return [(rng.standard_normal(FRAME_SAMPLES) * amp).clip(-32000, 32000).astype(np.int16) for _ in range(n)]


class FakeMic:
    def __init__(self, frames):
        self.frames = list(frames)

    def read(self, timeout=0.0):
        return self.frames.pop(0) if self.frames else np.zeros(FRAME_SAMPLES, dtype=np.int16)

    def drain(self):
        pass


def make_manager(frames):
    from mirror.voice.manager import VoiceManager

    class NoAssistant:
        pass

    s = Settings()
    s.voice.silence_seconds = 0.3
    vm = VoiceManager(s, EventBus(), NoAssistant())  # type: ignore[arg-type]
    vm.mic = FakeMic(frames)  # type: ignore[assignment]
    vm._running = True
    return vm


def test_rms_and_energy_vad():
    vad = VoiceActivity()
    vad._vad = None  # force the energy path regardless of webrtcvad availability
    assert rms(np.zeros(10, dtype=np.int16)) == 0.0
    assert all(not vad.is_speech(f) for f in silence(5))
    assert all(vad.is_speech(f) for f in speech(5))


def test_capture_returns_utterance_with_preroll_and_trailing_silence():
    vm = make_manager(silence(10) + speech(20) + silence(60))
    vm.vad._vad = None
    audio, had_speech = vm._capture(wait_for_speech=5.0)
    assert had_speech
    frames = len(audio) // FRAME_SAMPLES
    # 10 pre-roll frames (all we had) + 20 speech + 10 silence frames (0.3 s / 30 ms)
    assert 35 <= frames <= 45, frames


def test_capture_times_out_without_speech():
    vm = make_manager(silence(2000))
    vm.vad._vad = None
    audio, had_speech = vm._capture(wait_for_speech=0.05)
    assert not had_speech and audio.size == 0


def test_capture_ignores_tiny_blips():
    vm = make_manager(silence(5) + speech(3) + silence(60))  # 90 ms of noise is not an utterance
    vm.vad._vad = None
    _, had_speech = vm._capture(wait_for_speech=5.0)
    assert not had_speech


def test_whisper_api_packages_wav_and_maps_language():
    from mirror.voice.stt import WhisperAPI

    captured = {}

    class FakeTranscriptions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return type("R", (), {"text": " موسم کیسا ہے ", "language": "urdu"})()

    api = WhisperAPI.__new__(WhisperAPI)
    api.client = type("C", (), {"audio": type("A", (), {"transcriptions": FakeTranscriptions()})()})()
    result = api.transcribe(np.zeros(16000, dtype=np.int16), ["en", "ur"])
    assert result.text == "موسم کیسا ہے" and result.lang == "ur"
    with wave.open(io.BytesIO(captured["file"].getvalue())) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getnframes() == 16000
    assert "language" not in captured  # two languages configured → let Whisper detect


def test_make_synthesizers_prefers_configured_engine():
    from mirror.voice.tts import make_synthesizers
    s = Settings()
    engines = make_synthesizers(s)
    names = [e.name for e in engines]
    try:
        import edge_tts  # noqa: F401
        assert names and names[0] == "edge"
    except ImportError:
        assert "edge" not in names
