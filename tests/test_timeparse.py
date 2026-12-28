from datetime import datetime

import pytest

from mirror.ai.timeparse import parse_clock_time, parse_days, parse_duration

NIGHT = datetime(2025, 1, 6, 22, 45)   # Monday 22:45
MORNING = datetime(2025, 1, 6, 8, 0)


@pytest.mark.parametrize("text,now,expected", [
    ("set an alarm for 7", NIGHT, (7, 0)),            # next 7 is 07:00 tomorrow
    ("set an alarm for 7", MORNING, (19, 0)),         # next 7 is 19:00 today
    ("wake me up at 6:30 am", NIGHT, (6, 30)),
    ("alarm at 6.30 pm", MORNING, (18, 30)),
    ("set alarm for half past seven in the morning", NIGHT, (7, 30)),
    ("quarter to eight", MORNING, (7, 45)),           # resolved to next: 19:45 today? no: 7:45 passed → 19:45
    ("alarm for 7 in the evening", MORNING, (19, 0)),
    ("set an alarm for noon", MORNING, (12, 0)),
    ("midnight alarm", MORNING, (0, 0)),
    ("wake me at 12 pm", MORNING, (12, 0)),
    ("wake me at 12 am", NIGHT, (0, 0)),
    ("صبح 7 بجے الارم لگاؤ", NIGHT, (7, 0)),
    ("شام 6 بجے", MORNING, (18, 0)),
    ("ساڑھے سات صبح جگانا", NIGHT, (7, 30)),
    ("سوا آٹھ بجے", MORNING, (8, 15)),   # 08:15 is still ahead at 08:00
    ("سوا آٹھ بجے", NIGHT, (8, 15)),
    ("پونے نو صبح", NIGHT, (8, 45)),
    ("رات 10 بجے", MORNING, (22, 0)),
])
def test_parse_clock_time(text, now, expected):
    result = parse_clock_time(text, now)
    if text == "quarter to eight":
        assert result == (19, 45)
    else:
        assert result == expected, (text, result)


def test_parse_clock_time_rejects_garbage():
    assert parse_clock_time("set an alarm", NIGHT) is None
    assert parse_clock_time("alarm at 99", NIGHT) is None


@pytest.mark.parametrize("text,expected", [
    ("set a timer for 10 minutes", 600),
    ("timer 90 seconds", 90),
    ("set a timer for an hour", 3600),
    ("timer for 1 hour and 30 minutes", 5400),
    ("set a timer for half an hour", 1800),
    ("remind me in twenty minutes to take the bread out", 1200),
    ("two and a half hours", 9000),
    ("10 منٹ کا ٹائمر لگاؤ", 600),
    ("ڈیڑھ گھنٹے کا ٹائمر", 5400),
    ("پانچ منٹ", 300),
])
def test_parse_duration(text, expected):
    assert parse_duration(text) == expected, text


def test_parse_duration_none():
    assert parse_duration("set a timer") is None


def test_parse_days():
    assert parse_days("every day at 7") == ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assert parse_days("alarm on weekdays") == ["mon", "tue", "wed", "thu", "fri"]
    assert parse_days("weekends") == ["sat", "sun"]
    assert parse_days("every monday and friday") == ["mon", "fri"]
    assert parse_days("set an alarm for 7") is None
    assert parse_days("روزانہ صبح 7 بجے") == ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assert parse_days("ہر جمعہ") == ["fri"]
