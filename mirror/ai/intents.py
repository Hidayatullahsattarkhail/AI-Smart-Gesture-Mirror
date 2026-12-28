"""Fast local intent matching for English and Urdu, before anything is sent to an LLM."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

URDU_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")


def detect_language(text: str) -> str:
    """'ur' for Urdu/Arabic script, otherwise 'en' (Roman Urdu is left to the LLM)."""
    return "ur" if URDU_RE.search(text) else "en"


def has_word(text: str, *words: str) -> bool:
    pattern = r"(?<!\w)(?:" + "|".join(re.escape(w) for w in words) + r")(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


@dataclass
class Intent:
    name: str
    slots: dict[str, str] = field(default_factory=dict)


WIDGET_WORDS = {
    "clock": ["clock", "time widget", "گھڑی"],
    "weather": ["weather widget", "weather", "موسم"],
    "news": ["news", "headlines", "خبریں"],
    "calendar": ["calendar", "events", "schedule", "کیلنڈر"],
    "notes": ["notes", "نوٹس"],
    "motivation": ["motivation", "quote", "quotes"],
}
THEME_WORDS = ["aurora", "midnight", "ember", "mono", "dark", "light"]

NOTE_TRIGGERS_EN = ["write a note", "write note", "add a note", "add note", "take a note", "take note",
                    "make a note", "note that", "remind me to", "remember to"]
NOTE_TRIGGERS_UR = ["نوٹ لکھو", "نوٹ کرو", "نوٹ بناؤ", "یاد رکھنا", "نوٹ"]


def match_intent(text: str) -> Intent | None:
    t = text.strip().lower()
    if not t:
        return None

    # notes: add  (first, so the content may contain any other keyword)
    for trigger in NOTE_TRIGGERS_EN + NOTE_TRIGGERS_UR:
        if trigger in t and (trigger != "نوٹ" or t.startswith("نوٹ")):
            content = t.split(trigger, 1)[1].strip(" :,-۔")
            if trigger in ("remind me to", "remember to"):
                content = content or ""
            return Intent("note_add", {"text": content})

    # notes: read
    if (has_word(t, "notes", "my notes", "نوٹس") and has_word(t, "show", "read", "what", "open", "دکھاؤ", "پڑھو", "سناؤ")) \
            or t in ("notes", "my notes", "میرے نوٹس"):
        return Intent("notes_read")

    # widget visibility / theme
    if has_word(t, "hide", "remove", "چھپاؤ", "ہٹاؤ"):
        for widget, words in WIDGET_WORDS.items():
            if has_word(t, *words):
                return Intent("hide_widget", {"widget": widget})
    if (has_word(t, "show", "display", "bring", "دکھاؤ") and has_word(t, "widget")) or has_word(t, "show widget"):
        for widget, words in WIDGET_WORDS.items():
            if has_word(t, *words):
                return Intent("show_widget", {"widget": widget})
    if has_word(t, "theme", "تھیم"):
        for theme in THEME_WORDS:
            if has_word(t, theme):
                return Intent("set_theme", {"theme": {"dark": "midnight", "light": "mono"}.get(theme, theme)})

    # stop talking
    if t in ("stop", "quiet", "be quiet", "shut up", "cancel", "never mind", "بس", "چپ", "خاموش", "رک جاؤ"):
        return Intent("stop")

    # weather (before date: "weather today")
    if has_word(t, "weather", "temperature", "forecast", "rain", "raining", "sunny", "hot", "cold",
                "موسم", "درجہ حرارت", "بارش", "گرمی", "سردی"):
        return Intent("weather")

    # calendar
    if has_word(t, "calendar", "event", "events", "schedule", "meeting", "meetings", "agenda", "appointments",
                "کیلنڈر", "میٹنگ", "شیڈول", "ایونٹ"):
        return Intent("calendar")

    # news
    if has_word(t, "news", "headlines", "headline", "خبریں", "خبر"):
        return Intent("news")

    # time
    if has_word(t, "time", "clock", "o'clock", "وقت", "ٹائم", "بجے"):
        return Intent("time")

    # date
    if has_word(t, "date", "day", "today", "month", "year", "تاریخ", "دن", "آج", "مہینہ", "سال"):
        return Intent("date")

    # lights (mock smart home)
    if has_word(t, "light", "lights", "lamp", "لائٹ", "لائٹس", "بتی"):
        state = "off" if has_word(t, "off", "بند") else "on" if has_word(t, "on", "جلاؤ", "آن") else ""
        return Intent("lights", {"state": state})

    # what's on screen
    if has_word(t, "screen", "showing", "what do you show", "اسکرین"):
        return Intent("screen")

    # help
    if has_word(t, "help", "what can you do", "commands", "مدد", "کیا کر سکتے"):
        return Intent("help")

    # thanks / greeting (only short utterances)
    words = t.split()
    if len(words) <= 4:
        if has_word(t, "thanks", "thank you", "شکریہ", "مہربانی"):
            return Intent("thanks")
        if has_word(t, "hello", "hi", "hey", "good morning", "good afternoon", "good evening", "greetings",
                    "سلام", "السلام علیکم", "ہیلو", "آداب"):
            return Intent("greeting")

    return None
