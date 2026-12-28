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
    "music": ["music widget", "now playing", "player"],
    "alarms": ["alarms", "alarm widget", "timers", "الارمز"],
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

    # mirror, mirror: look at me
    if has_word(t, "how do i look", "how am i looking", "what am i wearing", "rate my outfit", "my outfit", "do i look",
                "what do you see", "describe me", "میں کیسا لگ رہا", "میں کیسی لگ رہی", "میرا لباس", "مجھے دیکھو",
                "کیا دیکھ رہے ہو"):
        return Intent("look")

    # fitness
    fitness_intent = _match_fitness(t)
    if fitness_intent:
        return fitness_intent

    # alarms, timers, snooze
    alarm_intent = _match_alarm_timer(t)
    if alarm_intent:
        return alarm_intent

    # music
    music_intent = _match_music(t)
    if music_intent:
        return music_intent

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


# ----------------------------------------------------------------------- music
MUSIC_PLAY_UR = ("گانا چلاؤ", "گانے چلاؤ", "موسیقی چلاؤ", "میوزک چلاؤ", "گانا لگاؤ", "گانے لگاؤ", "گانا سناؤ", "گانے سناؤ",
                 "میوزک لگاؤ", "موسیقی لگاؤ")
MUSIC_FILLER = {"me", "some", "a", "an", "the", "music", "song", "songs", "track", "please", "for", "on", "from",
                "my", "library", "spotify", "local", "files", "playlist", "کوئی", "کچھ", "ذرا", "گانا", "گانے", "موسیقی",
                "میوزک", "چلاؤ", "لگاؤ", "سناؤ", "پر", "کا", "کی", "کے"}


def _match_music(t: str) -> Intent | None:
    if has_word(t, "what's playing", "what is playing", "what song", "which song", "what's this song",
                "who sings this", "یہ کون سا گانا", "کون سا گانا چل رہا"):
        return Intent("music_now")
    if has_word(t, "pause", "pause music", "pause the music") or \
            re.search(r"\b(stop|turn off|switch off)\b.*\b(music|song|playing|player)\b", t) or \
            any(w in t for w in ("گانا بند", "موسیقی بند", "میوزک بند", "گانا روک", "روک دو")):
        return Intent("music_pause")
    if has_word(t, "resume", "unpause", "continue playing", "continue the music", "resume music",
                "دوبارہ چلاؤ", "جاری رکھو"):
        return Intent("music_resume")
    if has_word(t, "next song", "next track", "skip", "skip this", "skip song", "skip track", "play the next",
                "اگلا گانا", "اگلا", "نیکسٹ"):
        return Intent("music_next")
    if has_word(t, "previous song", "previous track", "last song", "go back a song", "play the previous",
                "پچھلا گانا", "پچھلا"):
        return Intent("music_prev")
    if has_word(t, "volume", "louder", "quieter", "turn it up", "turn it down", "آواز"):
        m = re.search(r"(\d{1,3})\s*(%|percent|فیصد)?", t)
        if m and has_word(t, "volume", "آواز") and has_word(t, "to", "at", "set", "پر", "کرو", "percent", "%", "فیصد"):
            return Intent("music_volume", {"level": m.group(1)})
        if has_word(t, "mute", "خاموش"):
            return Intent("music_volume", {"level": "0"})
        if has_word(t, "up", "louder", "increase", "raise", "turn it up", "higher", "بڑھاؤ", "تیز", "اونچی", "زیادہ"):
            return Intent("music_volume", {"delta": "15"})
        if has_word(t, "down", "quieter", "lower", "decrease", "reduce", "turn it down", "کم", "ہلکی", "آہستہ"):
            return Intent("music_volume", {"delta": "-15"})
        if m:
            return Intent("music_volume", {"level": m.group(1)})
        return None
    if has_word(t, "play") or any(w in t for w in MUSIC_PLAY_UR) or \
            (has_word(t, "چلاؤ", "لگاؤ", "سناؤ") and has_word(t, "گانا", "گانے", "موسیقی", "میوزک")):
        source = "spotify" if "spotify" in t else "local" if has_word(t, "local", "my files", "library") else None
        rest = t.split("play", 1)[1] if "play" in t else t
        words = [w for w in re.split(r"[\s,،]+", rest) if w and w not in MUSIC_FILLER]
        query = " ".join(words).strip(" .۔")
        slots = {"query": query}
        if source:
            slots["source"] = source
        return Intent("music_play", slots)
    return None


# -------------------------------------------------------------------- fitness
def _match_fitness(t: str) -> Intent | None:
    from mirror.fitness.exercises import find_exercise
    ex = find_exercise(t)
    workout_words = has_word(t, "workout", "work out", "exercise", "training", "ورزش", "ایکسرسائز", "ٹریننگ")
    if has_word(t, "stop", "end", "finish", "done", "cancel", "بند", "ختم", "بس") and (workout_words or ex or
                                                                                        has_word(t, "counting", "گننا")):
        return Intent("workout_stop")
    if has_word(t, "how many so far", "how many reps", "my reps", "count so far", "how am i doing", "کتنے ہو گئے",
                "کتنی ہو گئیں", "کتنے ہوئے") or ((workout_words or ex) and has_word(t, "how many", "کتنے", "کتنی")):
        return Intent("workout_status")
    if ex and has_word(t, "start", "begin", "count", "let's do", "lets do", "do", "time", "track", "شروع", "گنو",
                       "کرتے ہیں", "کراؤ"):
        m = re.search(r"(\d{1,3})\s*(reps?|times|بار|دفعہ)?", t)
        slots = {"exercise": ex.key}
        if m and not re.search(r"\d{1,2}:\d{2}", t):
            slots["target"] = m.group(1)
        return Intent("workout_start", slots)
    if workout_words and has_word(t, "start", "begin", "let's", "lets", "شروع", "کرتے ہیں"):
        return Intent("workout_start", {"exercise": ex.key} if ex else {})
    return None


# ------------------------------------------------------------- alarms / timers
def _match_alarm_timer(t: str) -> Intent | None:
    if has_word(t, "hide", "widget", "چھپاؤ"):
        return None  # widget visibility is handled later
    if has_word(t, "snooze", "five more minutes", "ten more minutes", "سنوز", "تھوڑی دیر بعد", "تھوڑی دیر اور"):
        m = re.search(r"(\d{1,2})\s*(more\s+)?(minutes?|mins?|منٹ)", t)
        return Intent("snooze", {"minutes": m.group(1)} if m else {})
    if has_word(t, "timer", "timers", "ٹائمر", "countdown"):
        if has_word(t, "cancel", "stop", "delete", "remove", "clear", "بند", "ختم", "ہٹاؤ", "منسوخ"):
            return Intent("timer_cancel")
        if has_word(t, "how long", "how much", "left", "remaining", "کتنا", "باقی"):
            return Intent("timer_status")
        return Intent("timer_set", {"text": t})
    m = re.search(r"\bremind me in\b(.*)", t)
    if m:
        label = ""
        if " to " in m.group(1):
            label = m.group(1).split(" to ", 1)[1].strip()
        return Intent("timer_set", {"text": t, "label": label})
    if has_word(t, "alarm", "alarms", "wake me", "wake me up", "الارم", "جگانا", "جگا دینا", "جگا دو", "اٹھانا", "اٹھا دینا"):
        if has_word(t, "cancel", "delete", "remove", "turn off", "disable", "switch off", "ختم", "ہٹاؤ", "بند", "منسوخ"):
            return Intent("alarm_cancel")
        if has_word(t, "what", "which", "list", "show", "my alarms", "do i have", "any", "when", "کون سے", "دکھاؤ",
                    "بتاؤ", "کب") and not has_word(t, "set", "لگاؤ", "لگا دو"):
            return Intent("alarm_list")
        return Intent("alarm_set", {"text": t})
    return None
