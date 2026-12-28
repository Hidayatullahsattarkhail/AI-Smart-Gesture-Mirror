"""Natural-language time, duration and weekday parsing for alarms and timers (English + Urdu)."""

from __future__ import annotations

import re
from datetime import datetime

NUM_WORDS_EN = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "a": 1, "an": 1,
}
NUM_WORDS_UR = {
    "ایک": 1, "دو": 2, "تین": 3, "چار": 4, "پانچ": 5, "چھ": 6, "چھے": 6, "سات": 7, "آٹھ": 8, "نو": 9, "دس": 10,
    "گیارہ": 11, "بارہ": 12, "پندرہ": 15, "بیس": 20, "تیس": 30, "پینتالیس": 45, "چالیس": 40, "پچاس": 50,
}
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_WORDS = {
    "monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu", "friday": "fri",
    "saturday": "sat", "sunday": "sun",
    "پیر": "mon", "منگل": "tue", "بدھ": "wed", "جمعرات": "thu", "جمعہ": "fri", "ہفتہ": "sat", "اتوار": "sun",
}
MORNING_UR = ("صبح", "فجر")
AFTERNOON_UR = ("دوپہر",)
EVENING_UR = ("شام", "رات", "مغرب", "عشا")


def _words_to_number(token: str) -> int | None:
    token = token.strip().lower()
    if token.isdigit():
        return int(token)
    if token in NUM_WORDS_EN:
        return NUM_WORDS_EN[token]
    if token in NUM_WORDS_UR:
        return NUM_WORDS_UR[token]
    if "-" in token:  # twenty-five
        parts = token.split("-")
        if all(p in NUM_WORDS_EN for p in parts):
            return sum(NUM_WORDS_EN[p] for p in parts)
    return None


def _normalize_digits(text: str) -> str:
    """Convert Arabic-Indic / Urdu digits to ASCII."""
    out = []
    for ch in text:
        o = ord(ch)
        if 0x0660 <= o <= 0x0669:
            out.append(chr(o - 0x0660 + 48))
        elif 0x06F0 <= o <= 0x06F9:
            out.append(chr(o - 0x06F0 + 48))
        else:
            out.append(ch)
    return "".join(out)


# ------------------------------------------------------------------ clock time
def parse_clock_time(text: str, now: datetime | None = None) -> tuple[int, int] | None:
    """Return (hour24, minute) from phrases like '7', '6:30 am', 'half past seven', 'ساڑھے سات صبح'.

    When no am/pm is given, the hour is resolved to whichever of HH or HH+12
    comes next after ``now`` (so "set an alarm for 7" at night means 07:00).
    """
    t = _normalize_digits(text.lower())
    t = t.replace("a.m.", "am").replace("p.m.", "pm").replace("o'clock", "").replace("o clock", "")
    now = now or datetime.now()

    if re.search(r"\b(noon|midday)\b|دوپہر 12", t):
        return 12, 0
    if re.search(r"\bmidnight\b|آدھی رات", t):
        return 0, 0

    meridiem: str | None = None
    if re.search(r"\b(pm|evening|afternoon|tonight|night)\b", t) or any(w in t for w in AFTERNOON_UR + EVENING_UR):
        meridiem = "pm"
    if re.search(r"\b(am|morning)\b", t) or any(w in t for w in MORNING_UR):
        meridiem = "am"

    hour: int | None = None
    minute = 0

    # Urdu fractional forms: ساڑھے X = X:30, سوا X = X:15, پونے X = (X-1):45, ڈیڑھ = 1:30, ڈھائی = 2:30
    m = re.search(r"(ساڑھے|سوا|پونے)\s+([^\s]+)", t)
    if m:
        base = _words_to_number(m.group(2))
        if base is not None:
            kind = m.group(1)
            hour, minute = {"ساڑھے": (base, 30), "سوا": (base, 15), "پونے": (base - 1, 45)}[kind]
    elif "ڈیڑھ" in t:
        hour, minute = 1, 30
    elif "ڈھائی" in t:
        hour, minute = 2, 30

    # English fractional forms
    if hour is None:
        m = re.search(r"\b(half|quarter)\s+(past|to|after|before)\s+(\d{1,2}|[a-z]+)\b", t)
        if m:
            base = _words_to_number(m.group(3))
            if base is not None:
                if m.group(1) == "half":
                    hour, minute = base, 30
                elif m.group(2) in ("past", "after"):
                    hour, minute = base, 15
                else:
                    hour, minute = base - 1, 45

    # H:MM or H.MM
    if hour is None:
        m = re.search(r"\b(\d{1,2})[:.](\d{2})\b", t)
        if m:
            hour, minute = int(m.group(1)), int(m.group(2))

    # bare number (digits or words), optionally followed by "بجے"
    if hour is None:
        candidates = re.findall(r"\b(\d{1,2})\b|(?<![\w])([a-z]+|[\u0600-\u06FF]+)(?![\w])", t)
        for digits, word in candidates:
            token = digits or word
            if token in ("am", "pm", "at", "for", "to", "in", "the", "an", "a", "set", "alarm", "timer"):
                continue
            n = _words_to_number(token)
            if n is not None and 0 <= n <= 24:
                hour = n
                break

    if hour is None or not (0 <= hour <= 24) or not (0 <= minute < 60):
        return None
    if hour == 24:
        hour = 0

    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    elif meridiem is None and 1 <= hour <= 12:
        # pick the next upcoming of HH:MM and (HH+12):MM
        options = sorted({hour % 24, (hour + 12) % 24})
        best = None
        for h in options:
            candidate = now.replace(hour=h, minute=minute, second=0, microsecond=0)
            delta = (candidate - now).total_seconds()
            if delta <= 0:
                delta += 86400
            if best is None or delta < best[0]:
                best = (delta, h)
        hour = best[1]  # type: ignore[index]
    return hour % 24, minute


# ------------------------------------------------------------------ durations
_UNIT_SECONDS = {
    "second": 1, "seconds": 1, "sec": 1, "secs": 1, "s": 1,
    "minute": 60, "minutes": 60, "min": 60, "mins": 60, "m": 60,
    "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600, "h": 3600,
    "سیکنڈ": 1, "منٹ": 60, "گھنٹہ": 3600, "گھنٹے": 3600, "گھنٹا": 3600,
}


def parse_duration(text: str) -> int | None:
    """Seconds from '10 minutes', 'an hour and a half', '90 seconds', '2 گھنٹے', 'ڈیڑھ گھنٹہ'."""
    t = _normalize_digits(text.lower())
    total = 0.0
    found = False
    if re.search(r"ڈیڑھ\s+گھنٹ", t):
        return 5400
    if re.search(r"ڈھائی\s+گھنٹ", t):
        return 9000
    if re.search(r"آدھ(ا|ے)\s+گھنٹ", t) or re.search(r"\bhalf an hour\b", t):
        total += 1800
        found = True
        t = re.sub(r"\bhalf an hour\b|آدھ(ا|ے)\s+گھنٹ\S*", " ", t)
    if re.search(r"\bquarter of an hour\b", t):
        total += 900
        found = True
        t = re.sub(r"\bquarter of an hour\b", " ", t)
    units = "|".join(sorted(_UNIT_SECONDS, key=len, reverse=True))
    for m in re.finditer(rf"(\d+(?:\.\d+)?|[a-z]+(?:-[a-z]+)?|[\u0600-\u06FF]+)\s*(?:and\s+a\s+half\s+)?({units})\b", t):
        qty_token, unit = m.group(1), m.group(2)
        qty = float(qty_token) if re.match(r"^\d", qty_token) else _words_to_number(qty_token)
        if qty is None:
            continue
        seconds = qty * _UNIT_SECONDS[unit]
        if re.search(rf"{re.escape(qty_token)}\s+and\s+a\s+half\s+{unit}", t):
            seconds += 0.5 * _UNIT_SECONDS[unit]
        total += seconds
        found = True
    if not found or total <= 0:
        return None
    return round(total)


# ------------------------------------------------------------------ repeat days
def parse_days(text: str) -> list[str] | None:
    """Repeat days from 'every day', 'weekdays', 'weekends', 'every monday and friday', 'روزانہ'."""
    t = text.lower()
    if re.search(r"\b(every ?day|daily|each day)\b", t) or "روزانہ" in t or "ہر روز" in t or "ہر دن" in t:
        return WEEKDAYS[:]
    if re.search(r"\bweekdays?\b", t) or "ہفتے کے دن" in t:
        return WEEKDAYS[:5]
    if re.search(r"\bweekends?\b", t):
        return WEEKDAYS[5:]
    days = []
    for word, code in DAY_WORDS.items():
        if re.search(rf"(?<!\w){re.escape(word)}s?(?!\w)", t) and code not in days:
            days.append(code)
    if days and (re.search(r"\bevery\b", t) or "ہر" in t or len(days) > 1):
        return days
    return days or None
