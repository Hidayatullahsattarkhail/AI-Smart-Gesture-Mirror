"""Speech-to-text engines: faster-whisper (local), OpenAI Whisper API, VOSK (English fallback)."""

from __future__ import annotations

import io
import logging
import wave
from dataclasses import dataclass

import numpy as np

from mirror.core.config import Settings, is_placeholder
from mirror.voice.audio import SAMPLE_RATE

log = logging.getLogger(__name__)

WHISPER_LANG_NAMES = {"en": "English", "ur": "Urdu", "hi": "Hindi", "ar": "Arabic"}


@dataclass
class Transcript:
    text: str
    lang: str
    confidence: float = 1.0


class Transcriber:
    name = "none"

    def transcribe(self, audio_int16: np.ndarray, languages: list[str]) -> Transcript:
        raise NotImplementedError


class WhisperLocal(Transcriber):
    name = "whisper_local"

    def __init__(self, model_size: str = "small", device: str = "auto") -> None:
        from faster_whisper import WhisperModel  # heavy import, done lazily
        compute = "int8" if device in ("auto", "cpu") else "float16"
        log.info("Loading faster-whisper %s (%s) …", model_size, device)
        self.model = WhisperModel(model_size, device=device, compute_type=compute)
        log.info("Whisper ready")

    def transcribe(self, audio_int16: np.ndarray, languages: list[str]) -> Transcript:
        audio = audio_int16.astype(np.float32) / 32768.0
        language = languages[0] if len(languages) == 1 else None
        segments, info = self.model.transcribe(audio, language=language, beam_size=1, vad_filter=True,
                                               condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in segments).strip()
        lang = info.language or (languages[0] if languages else "en")
        if languages and lang not in languages and text:
            # Whisper picked a language we don't support (often Hindi for Urdu speech): redo in the closest one.
            fallback = "ur" if lang in ("hi", "ar", "fa", "pa") and "ur" in languages else languages[0]
            segments, info = self.model.transcribe(audio, language=fallback, beam_size=1, vad_filter=True,
                                                   condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segments).strip()
            lang = fallback
        return Transcript(text, lang, float(getattr(info, "language_probability", 1.0) or 1.0))


class WhisperAPI(Transcriber):
    name = "whisper_api"

    def __init__(self, api_key: str) -> None:
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key)

    def transcribe(self, audio_int16: np.ndarray, languages: list[str]) -> Transcript:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLE_RATE)
            w.writeframes(audio_int16.tobytes())
        buf.seek(0)
        buf.name = "speech.wav"
        kwargs = {"model": "whisper-1", "file": buf, "response_format": "verbose_json"}
        if len(languages) == 1:
            kwargs["language"] = languages[0]
        r = self.client.audio.transcriptions.create(**kwargs)
        lang = getattr(r, "language", None) or (languages[0] if languages else "en")
        lang = {"english": "en", "urdu": "ur", "hindi": "hi"}.get(str(lang).lower(), str(lang)[:2])
        if languages and lang not in languages:
            lang = "ur" if lang in ("hi", "ar", "fa") and "ur" in languages else languages[0]
        return Transcript((r.text or "").strip(), lang)


class VoskSTT(Transcriber):
    name = "vosk"

    def __init__(self, vosk_model) -> None:
        from mirror.voice.wake import VoskTranscriber
        self.inner = VoskTranscriber(vosk_model)

    def transcribe(self, audio_int16: np.ndarray, languages: list[str]) -> Transcript:
        return Transcript(self.inner.transcribe(audio_int16), "en")


def make_transcriber(settings: Settings, vosk_model=None) -> Transcriber | None:
    cfg = settings.voice
    engine = cfg.stt_engine
    try:
        if engine == "whisper_local":
            return WhisperLocal(cfg.whisper_model, cfg.whisper_device)
        if engine == "whisper_api":
            key = settings.ai.api_key if settings.ai.provider == "openai" else ""
            import os
            key = key if not is_placeholder(key) else os.environ.get("OPENAI_API_KEY", "")
            if is_placeholder(key):
                log.warning("whisper_api needs an OpenAI key; falling back to local Whisper")
                return WhisperLocal(cfg.whisper_model, cfg.whisper_device)
            return WhisperAPI(key)
    except Exception as e:
        log.warning("%s unavailable (%s); falling back to VOSK (English only)", engine, e)
    if vosk_model is not None:
        return VoskSTT(vosk_model)
    log.error("No speech-to-text engine available")
    return None
