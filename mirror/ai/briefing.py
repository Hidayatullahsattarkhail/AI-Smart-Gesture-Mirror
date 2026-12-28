"""The proactive morning briefing: spoken the first time a known person appears each day."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mirror.vision.faces import time_of_day_greeting


def build_briefing(name: str, lang: str, *, weather: dict[str, Any] | None, events: list[dict[str, Any]],
                   notes: list[str], headlines: list[str], now: datetime | None = None,
                   include_news: bool = True) -> str:
    """Compose a short spoken briefing in English or Urdu from live data."""
    now = now or datetime.now()
    ur = lang == "ur"
    parts: list[str] = [time_of_day_greeting(name, lang, now.hour)]

    if weather and weather.get("temp") is not None:
        cond = (weather.get("description") or weather.get("condition") or "").lower()
        if ur:
            from mirror.ai.assistant import UR_CONDITIONS
            cond_ur = UR_CONDITIONS.get(weather.get("condition", ""), cond)
            parts.append(f"{weather['city']} میں درجہ حرارت {weather['temp']} ڈگری ہے اور موسم {cond_ur} ہے۔")
        else:
            parts.append(f"It's {weather['temp']} degrees in {weather['city']} with {cond}.")

    today = [e for e in events if e.get("start", "").startswith(now.strftime("%Y-%m-%d"))]
    if today:
        if ur:
            listed = "، ".join(f"{e['title']} {e['time']} بجے" for e in today[:3])
            parts.append(f"آج آپ کے {len(today)} ایونٹس ہیں: {listed}۔")
        else:
            listed = ", ".join(f"{e['title']} at {e['time']}" for e in today[:3])
            parts.append(f"You have {len(today)} event{'s' if len(today) != 1 else ''} today: {listed}.")
    elif events:
        nxt = events[0]
        parts.append(f"آپ کا اگلا ایونٹ {nxt['title']} ہے، {nxt['when']}۔" if ur
                     else f"Your next event is {nxt['title']}, {nxt['when']}.")
    else:
        parts.append("آج آپ کا کوئی ایونٹ نہیں ہے۔" if ur else "Your calendar is clear today.")

    if notes:
        if ur:
            parts.append(f"آپ کے {len(notes)} نوٹس باقی ہیں، پہلا: {notes[0]}۔")
        else:
            parts.append(f"You have {len(notes)} open note{'s' if len(notes) != 1 else ''}. First one: {notes[0]}.")

    if include_news and headlines:
        parts.append(f"اہم خبر: {headlines[0]}" if ur else f"Top story: {headlines[0]}.")

    parts.append("آپ کا دن اچھا گزرے!" if ur else "Have a great day!")
    return " ".join(parts)
