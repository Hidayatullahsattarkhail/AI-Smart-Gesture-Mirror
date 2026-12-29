"""Phase 3 logic: briefing text, memory extraction, sentence splitting, barge-in detection."""

import asyncio
from datetime import datetime

from mirror.ai.briefing import build_briefing
from mirror.ai.memory import MemoryExtractor, parse_facts
from mirror.core.store import Store
from mirror.voice.manager import BargeInDetector, split_sentences


def test_briefing_english_and_urdu():
    now = datetime(2025, 3, 10, 8, 0)
    weather = {"temp": 21, "city": "Islamabad", "condition": "Clear", "description": "Clear Sky"}
    events = [{"title": "Standup", "time": "10:00", "when": "10:00", "start": "2025-03-10T10:00"},
              {"title": "Dentist", "time": "16:30", "when": "Tomorrow 16:30", "start": "2025-03-11T16:30"}]
    text = build_briefing("Hidayat", "en", weather=weather, events=events, notes=["buy milk"], headlines=["Big news"],
                          now=now)
    assert text.startswith("Good morning, Hidayat!")
    assert "21 degrees in Islamabad with clear sky" in text
    assert "1 event today: Standup at 10:00" in text
    assert "1 open note. First one: buy milk" in text and "Top story: Big news" in text
    ur = build_briefing("Hidayat", "ur", weather=weather, events=events, notes=[], headlines=[], now=now)
    assert ur.startswith("صبح بخیر، Hidayat!") and "صاف" in ur and "Standup" in ur
    empty = build_briefing("Ali", "en", weather=None, events=[], notes=[], headlines=[], now=now)
    assert "calendar is clear" in empty


def test_parse_facts_filters_noise():
    raw = "- User's daughter is called Sara.\n* User flies to Dubai on Friday 14 March.\nNONE\nok\n1) User does not drink coffee."
    facts = parse_facts(raw)
    assert facts == ["User's daughter is called Sara.", "User flies to Dubai on Friday 14 March.",
                     "User does not drink coffee."]
    assert parse_facts("NONE") == []


class FakeProvider:
    name = "fake"
    available = True

    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    def complete(self, messages, system):
        self.calls += 1
        return self.answer


def test_memory_extractor_stores_new_facts_only(tmp_path):
    store = Store(tmp_path / "m.db")
    user = store.create_user("Hidayat")
    mem = MemoryExtractor(FakeProvider("User's daughter is called Sara.\nUser likes black coffee."), store)
    assert mem.should_consider(user["id"], "my daughter sara starts school tomorrow", "llm")
    assert not mem.should_consider(0, "my daughter sara starts school tomorrow", "llm")      # guest
    assert not mem.should_consider(user["id"], "what time is it", "builtin")                 # built-in answer
    assert not mem.should_consider(user["id"], "hi there", "llm")                            # too short
    added = asyncio.run(mem.extract(user["id"], "my daughter sara starts school tomorrow", "How exciting!"))
    assert len(added) == 2
    added = asyncio.run(mem.extract(user["id"], "sara again", "ok"))
    assert added == []  # duplicates are not stored twice
    assert len(store.list_facts(user["id"])) == 2
    store.close()


def test_split_sentences_merges_short_fragments():
    text = "It is 21 degrees in Islamabad with clear sky. It feels like 23. You have two events today: standup at ten and lunch at one. Have a great day!"
    chunks = split_sentences(text)
    assert len(chunks) == 2  # short sentences are merged with their neighbours
    assert chunks[0].startswith("It is 21") and chunks[0].endswith("feels like 23.")
    assert chunks[1].endswith("Have a great day!")
    assert split_sentences("Yes?") == ["Yes?"]
    assert split_sentences("") == []
    ur = split_sentences("اسلام آباد میں درجہ حرارت 24 ڈگری ہے اور موسم صاف ہے۔ آپ کا دن اچھا گزرے!")
    assert len(ur) == 1 or len(ur) == 2


def test_barge_in_detector_ignores_echo_and_triggers_on_speech():
    det = BargeInDetector(warmup_frames=4, min_frames=3, factor=3.0, floor=1000)
    # warm-up: the speaker echo measured in the mic
    for level in (400, 420, 380, 410):
        assert det.feed(level) is False
    assert det.baseline == 410 or det.baseline == 400
    # echo-level noise never triggers
    for _ in range(20):
        assert det.feed(450) is False
    # sustained loud speech triggers after min_frames
    assert det.feed(2000) is False
    assert det.feed(2100) is False
    assert det.feed(2200) is True
    # a brief spike does not
    det2 = BargeInDetector(warmup_frames=2, min_frames=5, factor=3.0, floor=1000)
    det2.feed(300)
    det2.feed(300)
    assert det2.feed(3000) is False and det2.feed(100) is False and det2.feed(3000) is False
