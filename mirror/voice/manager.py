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
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from mirror.ai.assistant import Assistant, Reply
from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.voice.audio import FRAME_MS, Microphone, Speaker, rms
from mirror.voice.stt import Transcriber, make_transcriber
from mirror.voice.tts import Synthesizer, make_synthesizers
from mirror.voice.vad import VoiceActivity
from mirror.voice.wake import WakeWordDetector, ensure_vosk_model

log = logging.getLogger(__name__)

PROMPTS = {"en": "Yes?", "ur": "جی؟"}
SENTENCE_SPLIT = re.compile(r"(?<=[.!?۔؟])\s+")


def split_sentences(text: str, min_chars: int = 25) -> list[str]:
    """Split a reply into speakable chunks; very short fragments are merged with their neighbour."""
    parts = [p.strip() for p in SENTENCE_SPLIT.split(text.strip()) if p.strip()]
    merged: list[str] = []
    for part in parts:
        if merged and (len(merged[-1]) < min_chars or len(part) < min_chars):
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    return merged or ([text.strip()] if text.strip() else [])


class BargeInDetector:
    """Decides whether the microphone hears the user talking over the mirror's own voice.

    The first frames of playback measure how loud the speaker echo is in the
    microphone; speech must then be clearly louder than that echo for a
    sustained stretch.
    """

    def __init__(self, warmup_frames: int = 16, min_frames: int = 10, factor: float = 3.0, floor: float = 1200.0) -> None:
        self.warmup_frames = warmup_frames
        self.min_frames = min_frames
        self.factor = factor
        self.floor = floor
        self._levels: list[float] = []
        self._loud = 0
        self.baseline: float | None = None

    def feed(self, level: float) -> bool:
        if self.baseline is None:
            self._levels.append(level)
            if len(self._levels) >= self.warmup_frames:
                self._levels.sort()
                self.baseline = self._levels[len(self._levels) // 2]
            return False
        if level > max(self.baseline * self.factor, self.floor):
            self._loud += 1
        else:
            self._loud = max(0, self._loud - 2)
        return self._loud >= self.min_frames


class SpeechQueue:
    """Speaks sentences in order as they arrive, synthesizing one ahead. Used for streamed replies."""

    def __init__(self, manager: VoiceManager, lang: str) -> None:
        self.m = manager
        self.lang = lang
        self.items: queue.Queue[tuple[str, str] | None] = queue.Queue()
        self.spoke_any = False
        self.thread = threading.Thread(target=self._run, name="speech-queue", daemon=True)
        self._stop_monitor = threading.Event()

    def put(self, sentence: str, lang: str | None = None) -> None:
        if sentence.strip():
            self.items.put((sentence.strip(), lang or self.lang))
            if not self.thread.is_alive() and not self.spoke_any and self.thread.ident is None:
                self.thread.start()

    def close(self) -> None:
        self.items.put(None)

    def wait(self, timeout: float = 120.0) -> None:
        if self.thread.ident is not None:
            self.thread.join(timeout=timeout)

    def _run(self) -> None:
        m = self.m
        m._set_state("speaking", self.lang)
        m._barged = False
        if m.cfg.barge_in and m.mic:
            threading.Thread(target=m._barge_monitor, args=(self._stop_monitor,), name="barge-in", daemon=True).start()
        pending = None
        next_item: tuple[str, str] | None = None
        try:
            while True:
                item = next_item if next_item is not None else self.items.get()
                next_item = None
                if item is None:
                    break
                text, lang = item
                audio = pending.result() if pending is not None else m._synthesize(text, lang)
                pending = None
                # prefetch the next sentence if it is already waiting
                try:
                    peek = self.items.get_nowait()
                except queue.Empty:
                    peek = None
                    waiting = False
                else:
                    waiting = True
                if waiting and peek is None:
                    self.items.put(None)  # keep the end marker for the next round
                elif waiting:
                    next_item = peek
                    pending = m._tts_pool.submit(m._synthesize, peek[0], peek[1])
                if audio is None:
                    for engine in m.tts:
                        if engine.speak_direct(text, lang):
                            break
                elif not m.speaker.play_bytes(audio):
                    log.warning("Playback failed")
                self.spoke_any = True
                if m._barged:
                    log.info("Barge-in: user interrupted")
                    while not self.items.empty():
                        self.items.get_nowait()
                    break
        finally:
            self._stop_monitor.set()
            if m.mic:
                m.mic.drain()
            if m.wake:
                m.wake.reset()
            m._set_state("idle", self.lang)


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
        self._barged = False
        self._tts_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tts")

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
                if self._barged:
                    self._barged = False
                    self._conversation(initial=False)
                    self.mic.drain()
                    self._set_state("idle")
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
            if self._barged:
                self._barged = False
                continue  # the user talked over us: listen right away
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
        speech = SpeechQueue(self, lang) if self.tts else None
        on_sentence = speech.put if speech else None
        future = asyncio.run_coroutine_threadsafe(
            self.assistant.handle(text, lang=lang, source="voice", on_sentence=on_sentence), self.loop
        )
        try:
            reply = future.result(timeout=90)
        except Exception:
            log.exception("Assistant call failed")
            if speech:
                speech.close()
            return None
        if speech and reply is not None and reply.streamed:
            speech.close()
            speech.wait()
            reply.text = ""  # already spoken sentence by sentence
        elif speech:
            speech.close()
        return reply

    def _synthesize(self, text: str, lang: str):
        """Encoded audio from the first engine that manages, or None (direct engines handled by caller)."""
        for engine in self.tts:
            audio = engine.synthesize(text, lang)
            if audio:
                return audio
        return None

    def _speak(self, text: str, lang: str) -> None:
        if not text or not self.tts:
            return
        self._set_state("speaking", lang)
        self._barged = False
        monitor_stop = threading.Event()
        if self.cfg.barge_in and self.mic:
            threading.Thread(target=self._barge_monitor, args=(monitor_stop,), name="barge-in", daemon=True).start()
        try:
            chunks = split_sentences(text) if self.cfg.sentence_streaming else [text]
            pending = self._tts_pool.submit(self._synthesize, chunks[0], lang)
            for i, _chunk in enumerate(chunks):
                audio = pending.result()
                if i + 1 < len(chunks):
                    pending = self._tts_pool.submit(self._synthesize, chunks[i + 1], lang)
                if audio is None:
                    # no encoding engine: fall back to a direct speaker (pyttsx3) for the whole text
                    for engine in self.tts:
                        if engine.speak_direct(text, lang):
                            return
                    log.warning("Could not speak: %s", text[:60])
                    return
                if not self.speaker.play_bytes(audio):
                    log.warning("Playback failed")
                    return
                if self._barged:
                    log.info("Barge-in: user interrupted")
                    return
        finally:
            monitor_stop.set()
            if self.mic:
                self.mic.drain()  # never transcribe our own voice
            if self.wake:
                self.wake.reset()
            self._set_state("idle", lang)

    def _barge_monitor(self, stop: threading.Event) -> None:
        assert self.mic
        detector = BargeInDetector()
        while not stop.is_set():
            frame = self.mic.read(timeout=0.2)
            if frame is None:
                continue
            if detector.feed(rms(frame)):
                self._barged = True
                self.speaker.stop()
                return
