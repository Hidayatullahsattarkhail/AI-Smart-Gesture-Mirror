"""Streamed replies: sentences are delivered while the model is still generating."""

import asyncio

from mirror.ai.assistant import Assistant
from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import Store


class StreamingFake:
    name = "fake"
    available = True
    model = "fake"

    def __init__(self, pieces):
        self.pieces = pieces

    def complete(self, messages, system):
        return "".join(self.pieces)

    def stream(self, messages, system):
        yield from self.pieces


def make_assistant(pieces, tmp_path):
    settings = Settings()
    settings.ai.provider = "none"
    bus = EventBus()
    store = Store(tmp_path / "s.db")
    a = Assistant(settings, bus, store)
    a.provider = StreamingFake(pieces)
    a.memory.provider = None  # no background extraction in tests
    partials = []
    bus.subscribe("assistant.partial", lambda e: partials.append(e.data["text"]))
    return a, partials, store


def test_sentences_stream_out_in_order(tmp_path):
    pieces = ["It is a lovely", " day in Islamabad. ", "You have two", " meetings this afternoon! ", "Enjoy"]
    a, partials, store = make_assistant(pieces, tmp_path)
    got = []
    reply = asyncio.run(a.handle("tell me something interesting about Islamabad", on_sentence=lambda s, lang: got.append((s, lang))))
    assert got == [("It is a lovely day in Islamabad.", "en"), ("You have two meetings this afternoon!", "en"),
                   ("Enjoy", "en")]
    assert reply.streamed is True and reply.source == "llm"
    assert reply.text == "It is a lovely day in Islamabad. You have two meetings this afternoon! Enjoy"
    assert partials and partials[-1].startswith("It is a lovely")
    store.close()


def test_without_callback_reply_is_not_streamed(tmp_path):
    a, partials, store = make_assistant(["Hello there."], tmp_path)
    reply = asyncio.run(a.handle("say hello to me please"))
    assert reply.streamed is False and reply.text == "Hello there." and partials == []
    store.close()


def test_urdu_sentences_detected_per_sentence(tmp_path):
    a, _, store = make_assistant(["آج موسم بہت اچھا ہے۔ ", "Enjoy your day!"], tmp_path)
    got = []
    asyncio.run(a.handle("مجھے ایک لطیفہ سناؤ", on_sentence=lambda s, lang: got.append((s, lang))))
    assert got == [("آج موسم بہت اچھا ہے۔", "ur"), ("Enjoy your day!", "en")]
    store.close()


def test_builtin_intents_are_never_streamed(tmp_path):
    a, _, store = make_assistant(["should not be used"], tmp_path)
    got = []
    reply = asyncio.run(a.handle("what time is it", on_sentence=lambda s, lang: got.append(s)))
    assert got == [] and reply.streamed is False and reply.text.startswith("It is")
    store.close()


def test_speech_queue_orders_and_prefetches(monkeypatch):
    from mirror.voice.manager import SpeechQueue, VoiceManager

    class M:  # minimal stand-in for VoiceManager internals used by SpeechQueue
        cfg = type("C", (), {"barge_in": False})()
        mic = None
        wake = None
        tts = [object()]
        _barged = False
        played = []
        states = []

        class _Pool:
            def submit(self, fn, *a):
                import concurrent.futures
                f = concurrent.futures.Future()
                f.set_result(fn(*a))
                return f

        _tts_pool = _Pool()

        def _synthesize(self, text, lang):
            return f"AUDIO:{text}".encode()

        class speaker:
            @staticmethod
            def play_bytes(audio):
                M.played.append(audio.decode())
                return True

        def _set_state(self, state, lang=None):
            M.states.append(state)

    m = M()
    q = SpeechQueue(m, "en")  # type: ignore[arg-type]
    q.put("First sentence.")
    q.put("Second one.")
    q.put("Third.")
    q.close()
    q.wait()
    assert M.played == ["AUDIO:First sentence.", "AUDIO:Second one.", "AUDIO:Third."]
    assert M.states[0] == "speaking" and M.states[-1] == "idle"
    assert isinstance(VoiceManager, type)
