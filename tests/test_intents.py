import pytest

from mirror.ai.intents import detect_language, match_intent


@pytest.mark.parametrize("text,expected", [
    ("what time is it", "time"),
    ("show clock", "time"),
    ("what's the date today", "date"),
    ("which day is it", "date"),
    ("what's the weather today", "weather"),
    ("is it cold outside", "weather"),
    ("show me the news", "news"),
    ("any news today", "news"),
    ("what's on my calendar today", "calendar"),
    ("do I have any meetings", "calendar"),
    ("add note buy milk and check the time", "note_add"),
    ("remind me to call mom", "note_add"),
    ("show my notes", "notes_read"),
    ("read notes", "notes_read"),
    ("hide the news", "hide_widget"),
    ("show weather widget", "show_widget"),
    ("switch theme to ember", "set_theme"),
    ("dark theme", "set_theme"),
    ("turn the lights off", "lights"),
    ("what is on the screen", "screen"),
    ("help", "help"),
    ("hello", "greeting"),
    ("thank you", "thanks"),
    ("stop", "stop"),
    ("موسم کیسا ہے", "weather"),
    ("وقت کیا ہوا ہے", "time"),
    ("آج تاریخ کیا ہے", "date"),
    ("خبریں سناؤ", "news"),
    ("نوٹ لکھو دودھ لینا ہے", "note_add"),
    ("میرے نوٹس دکھاؤ", "notes_read"),
    ("السلام علیکم", "greeting"),
])
def test_intent_routing(text, expected):
    intent = match_intent(text)
    assert intent is not None and intent.name == expected, (text, intent)


@pytest.mark.parametrize("text", [
    "what is this",            # 'hi' must not match inside 'this'
    "tell me a joke",
    "who won the world cup",
    "high five",
])
def test_no_false_intents(text):
    assert match_intent(text) is None


def test_note_slot_and_language():
    assert match_intent("add note buy milk").slots["text"] == "buy milk"
    assert match_intent("نوٹ لکھو دودھ لینا ہے").slots["text"] == "دودھ لینا ہے"
    assert match_intent("hide the news").slots["widget"] == "news"
    assert match_intent("dark theme").slots["theme"] == "midnight"
    assert match_intent("turn the lights off").slots["state"] == "off"
    assert detect_language("موسم کیسا ہے") == "ur"
    assert detect_language("mausam kaisa hai") == "en"
