"""Text-to-speech engines: edge-tts (neural voices incl. Urdu), OpenAI TTS, pyttsx3 (offline fallback)."""

from __future__ import annotations

import asyncio
import logging

from mirror.core.config import Settings, is_placeholder

log = logging.getLogger(__name__)

EDGE_DEFAULT_VOICES = {"en": "en-US-AriaNeural", "ur": "ur-PK-UzmaNeural", "hi": "hi-IN-SwaraNeural"}


class Synthesizer:
    name = "none"

    def synthesize(self, text: str, lang: str) -> bytes | None:
        """Return encoded audio (mp3/wav) or None if this engine speaks directly / failed."""
        raise NotImplementedError

    def speak_direct(self, text: str, lang: str) -> bool:
        """For engines that talk to the speaker themselves (pyttsx3). Returns True if spoken."""
        return False


class EdgeTTS(Synthesizer):
    name = "edge"

    def __init__(self, voices: dict[str, str]) -> None:
        import edge_tts  # noqa: F401 - fail fast if missing
        self.voices = {**EDGE_DEFAULT_VOICES, **voices}

    def synthesize(self, text: str, lang: str) -> bytes | None:
        import edge_tts
        voice = self.voices.get(lang, self.voices.get("en"))

        async def _run() -> bytes:
            communicate = edge_tts.Communicate(text, voice)
            chunks = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    chunks.extend(chunk["data"])
            return bytes(chunks)

        try:
            return asyncio.run(_run()) or None
        except Exception as e:
            log.warning("edge-tts failed (%s)", e)
            return None


class OpenAITTS(Synthesizer):
    name = "openai"

    def __init__(self, api_key: str, voice: str = "nova") -> None:
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key)
        self.voice = voice

    def synthesize(self, text: str, lang: str) -> bytes | None:
        try:
            r = self.client.audio.speech.create(model="gpt-4o-mini-tts", voice=self.voice, input=text,
                                                response_format="mp3")
            return r.content
        except Exception as e:
            log.warning("OpenAI TTS failed (%s)", e)
            return None


class Pyttsx3TTS(Synthesizer):
    name = "pyttsx3"

    def __init__(self) -> None:
        import pyttsx3
        self.engine = pyttsx3.init()
        self.engine.setProperty("rate", 165)

    def synthesize(self, text: str, lang: str) -> bytes | None:
        return None

    def speak_direct(self, text: str, lang: str) -> bool:
        try:
            self.engine.say(text)
            self.engine.runAndWait()
            return True
        except Exception as e:
            log.warning("pyttsx3 failed (%s)", e)
            return False


def make_synthesizers(settings: Settings) -> list[Synthesizer]:
    """Preferred engine first, then fallbacks."""
    cfg = settings.voice
    order = [cfg.tts_engine] + [e for e in ("edge", "openai", "pyttsx3") if e != cfg.tts_engine]
    engines: list[Synthesizer] = []
    for name in order:
        try:
            if name == "edge":
                engines.append(EdgeTTS(cfg.voices))
            elif name == "openai":
                key = settings.ai.api_key if settings.ai.provider == "openai" else ""
                if not is_placeholder(key):
                    engines.append(OpenAITTS(key))
            elif name == "pyttsx3":
                engines.append(Pyttsx3TTS())
        except Exception as e:
            log.debug("TTS engine %s unavailable: %s", name, e)
    if engines:
        log.info("TTS engines: %s", ", ".join(e.name for e in engines))
    else:
        log.warning("No text-to-speech engine available (pip install edge-tts)")
    return engines
