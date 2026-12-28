"""Voice manager: runs the listen → transcribe → answer → speak loop on its own thread.

States published on ``voice.state``:
  idle       waiting for the wake word
  listening  capturing an utterance (after the wake word, or in the follow-up window)
  thinking   transcribing / asking the assistant
  speaking   playing the reply (microphone input is ignored)
  disabled   no microphone or no models
"""

from __future__ import annotations

import asyncio
import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np

from mirror.ai.assistant import Assistant, Reply
from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.voice.audio import FRAME_MS, Microphone, Speaker
from mirror.voice.stt import Transcriber, make_transcriber
from mirror.voice.tts import Synthesizer, make_synthesizers
from mirror.voice.vad import VoiceActivity
from mirror.voice.wake import WakeWordDetector, ensure_vosk_model

log = logging.getLogger(__name__)

PROMPTS = {"en": "Yes?", "ur": "جی؟"}


class VoiceManager:
    def __init__(self, settings: Settings, bus: EventBus, assistant: Assistant,
                 on_status: Callable[[bool], None] | None = None) -> None:
        self.settings = settings
        self.cfg = settings.voice
        self.bus = bus
        self.assistant = assistant
        self.on_status = on_status or (lambda ok: None)
        try:
            self.loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:  # constructed outside the engine loop (tests)
            self.loop = None

        self.mic: Microphone | None = None
        self.speaker = Speaker(self.cfg.output_device)
        self.wake: WakeWordDetector | None = None
        self.vad = VoiceActivity()
        self.stt: Transcriber | None = None
        self.tts: list[Synthesizer] = []

        self._thread: threading.Thread | None = None
        self._running = False
        self.state = "idle"
        self.last_lang = "en"
        self._announcements: queue.Queue[tuple[str, str]] = queue.Queue()

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="voice", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self.speaker.stop()
        if self._thread:
            self._thread.join(timeout=3)
        if self.mic:
            self.mic.stop()

    def stop_speaking(self) -> None:
        self.speaker.stop()

    def announce(self, text: str, lang: str = "en") -> None:
        """Queue a system message (alarm, reminder) to be spoken between listening cycles."""
        if text:
            self._announcements.put((text, lang))

    # -------------------------------------------------------------- helpers
    def _set_state(self, state: str, lang: str | None = None) -> None:
        self.state = state
        self.bus.publish("voice.state", {"state": state, "lang": lang or self.last_lang}, retain=True)

    def _setup(self) -> bool:
        if not Microphone.available():
            log.warning("No microphone found; voice disabled")
            return False
        models_dir = self.settings.models_dir
        try:
            vosk_path = ensure_vosk_model(models_dir, self.cfg.vosk_model)
            phrases = [self.cfg.wake_word, *self.cfg.wake_aliases]
            self.wake = WakeWordDetector(vosk_path, phrases)
            log.info("Wake word ready: %s", self.cfg.wake_word)
        except Exception as e:
            log.error("Wake word unavailable: %s", e)
            return False
        self.stt = make_transcriber(self.settings, self.wake.model)
        if self.stt is None:
            return False
        self.tts = make_synthesizers(self.settings)
        self.mic = Microphone(self.cfg.input_device)
        self.mic.start()
        return True

    # ------------------------------------------------------------------ loop
    def _run(self) -> None:
        try:
            ok = self._setup()
        except Exception:
            log.exception("Voice setup failed")
            ok = False
        self.on_status(ok)
        if not ok:
            self._set_state("disabled")
            return
        self._set_state("idle")
        log.info("Voice listening (say \"%s\")", self.cfg.wake_word)

        assert self.mic and self.wake
        while self._running:
            try:
                text, lang = self._announcements.get_nowait()
                self._speak(text, lang)
                self.wake.reset()
                continue
            except queue.Empty:
                pass
            frame = self.mic.read(timeout=0.5)
            if frame is None:
                continue
            if self.wake.feed(frame):
                log.info("Wake word detected")
                self._conversation(initial=True)
                self.mic.drain()
                self.wake.reset()
                self._set_state("idle")

    def _conversation(self, initial: bool) -> None:
        """Capture one utterance (plus follow-ups) and respond."""
        follow_up_window = self.cfg.follow_up_seconds
        first = initial
        while self._running:
            self._set_state("listening")
            audio, had_speech = self._capture(
                wait_for_speech=1.6 if first else follow_up_window,
            )
            if not had_speech:
                if first:
                    # Bare "Hey Mirror": acknowledge and wait for the actual request once.
                    self._speak(PROMPTS.get(self.last_lang, "Yes?"), self.last_lang)
                    first = False
                    continue
                return  # follow-up window elapsed quietly
            first = False

            self._set_state("thinking")
            transcript = self._transcribe(audio)
            if not transcript or not transcript.text:
                self._speak(PROMPTS.get(self.last_lang, "Yes?"), self.last_lang)
                continue
            self.last_lang = transcript.lang
            log.info("Heard (%s): %s", transcript.lang, transcript.text)

            reply = self._ask(transcript.text, transcript.lang)
            if reply is None:
                return
            if reply.text:
                self._speak(reply.text, reply.lang or transcript.lang)
            if reply.actions and any(a.get("action") == "stop_speaking" for a in reply.actions):
                return
            # keep the conversation open for a follow-up without the wake word
            if follow_up_window <= 0:
                return

    def _capture(self, wait_for_speech: float) -> tuple[np.ndarray, bool]:
        """Record until the speaker pauses. Returns (audio, had_speech)."""
        assert self.mic
        self.mic.drain()
        frames: deque[np.ndarray] = deque()
        pre_roll: deque[np.ndarray] = deque(maxlen=10)  # 300 ms before speech starts
        started = False
        speech_frames = 0
        silence_frames = 0
        silence_needed = int(self.cfg.silence_seconds * 1000 / FRAME_MS)
        max_frames = int(self.cfg.max_utterance_seconds * 1000 / FRAME_MS)
        t_start = time.monotonic()

        while self._running:
            frame = self.mic.read(timeout=0.5)
            if frame is None:
                continue
            speech = self.vad.is_speech(frame)
            if not started:
                pre_roll.append(frame)
                if speech:
                    started = True
                    frames.extend(pre_roll)
                    speech_frames = 1
                elif time.monotonic() - t_start > wait_for_speech:
                    return np.zeros(0, dtype=np.int16), False
                continue
            frames.append(frame)
            if speech:
                speech_frames += 1
                silence_frames = 0
            else:
                silence_frames += 1
            if silence_frames >= silence_needed or len(frames) >= max_frames:
                break

        audio = np.concatenate(list(frames)) if frames else np.zeros(0, dtype=np.int16)
        had_speech = speech_frames >= 8  # ≥ 240 ms of speech
        return audio, had_speech

    def _transcribe(self, audio: np.ndarray):
        assert self.stt
        try:
            return self.stt.transcribe(audio, self.cfg.languages)
        except Exception:
            log.exception("Transcription failed")
            return None

    def _ask(self, text: str, lang: str) -> Reply | None:
        if self.loop is None:
            log.error("Voice manager has no event loop to reach the assistant")
            return None
        future = asyncio.run_coroutine_threadsafe(
            self.assistant.handle(text, lang=lang, source="voice"), self.loop
        )
        try:
            return future.result(timeout=90)
        except Exception:
            log.exception("Assistant call failed")
            return None

    def _speak(self, text: str, lang: str) -> None:
        if not text or not self.tts:
            return
        self._set_state("speaking", lang)
        try:
            for engine in self.tts:
                audio = engine.synthesize(text, lang)
                if audio:
                    if self.speaker.play_bytes(audio):
                        return
                    continue
                if engine.speak_direct(text, lang):
                    return
            log.warning("Could not speak: %s", text[:60])
        finally:
            if self.mic:
                self.mic.drain()  # never transcribe our own voice
            if self.wake:
                self.wake.reset()
            self._set_state("idle", lang)
