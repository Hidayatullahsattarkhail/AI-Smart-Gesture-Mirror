"""Upcoming events, computed from the events stored in the database.

Events can be one-off (``date`` + ``time``), daily (``repeat = "daily"``) or
weekly (``repeat = "weekly"`` + ``weekday``). An event with neither a date nor
a repeat is treated as daily. On first start the legacy ``calendar_events.json``
file is imported if the database holds no events yet.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import GUEST_USER_ID, Store

log = logging.getLogger(__name__)

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse_time(value: str) -> tuple[int, int] | None:
    value = (value or "").strip().upper()
    for fmt in ("%H:%M", "%I:%M %p", "%I %p", "%H.%M", "%H%M"):
        try:
            t = datetime.strptime(value, fmt)
            return t.hour, t.minute
        except ValueError:
            continue
    return None


def next_occurrence(event: dict[str, Any], now: datetime) -> datetime | None:
    hm = parse_time(event.get("time", ""))
    if hm is None:
        return None
    hour, minute = hm
    repeat = (event.get("repeat") or "").lower()
    date = event.get("date")

    if repeat == "weekly" and event.get("weekday"):
        try:
            target = WEEKDAYS.index(event["weekday"].lower()[:3] + event["weekday"].lower()[3:]) \
                if event["weekday"].lower() in WEEKDAYS else \
                [w[:3] for w in WEEKDAYS].index(event["weekday"].lower()[:3])
        except ValueError:
            return None
        days_ahead = (target - now.weekday()) % 7
        candidate = (now + timedelta(days=days_ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate < now:
            candidate += timedelta(days=7)
        return candidate

    if date and repeat != "daily":
        try:
            d = datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return None
        candidate = d.replace(hour=hour, minute=minute)
        return candidate if candidate >= now else None

    # daily (explicit or implied)
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate < now:
        candidate += timedelta(days=1)
    return candidate


def when_label(start: datetime, now: datetime) -> str:
    hhmm = start.strftime("%H:%M")
    if start.date() == now.date():
        return hhmm
    if start.date() == (now + timedelta(days=1)).date():
        return f"Tomorrow {hhmm}"
    return f"{start.strftime('%a')} {hhmm}"


class CalendarService:
    TOPIC = "data.calendar"

    def __init__(self, settings: Settings, bus: EventBus, store: Store) -> None:
        self.settings = settings
        self.cfg = settings.calendar
        self.bus = bus
        self.store = store
        self._task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self._import_legacy_file()
        self.publish()
        self._task = asyncio.create_task(self._loop(), name="calendar")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(60)
            self.publish()

    # ------------------------------------------------------------------ API
    def upcoming(self, user_id: int = GUEST_USER_ID, now: datetime | None = None,
                 limit: int | None = None) -> list[dict[str, Any]]:
        now = now or datetime.now()
        horizon = now + timedelta(days=self.cfg.lookahead_days)
        items = []
        for ev in self.store.list_events(user_id):
            start = next_occurrence(ev, now)
            if start is None or start > horizon:
                continue
            items.append({
                "id": ev["id"], "title": ev["title"], "when": when_label(start, now),
                "start": start.isoformat(timespec="minutes"), "date": ev.get("date"),
                "time": start.strftime("%H:%M"), "repeat": ev.get("repeat"), "user_id": ev.get("user_id", 0),
            })
        items.sort(key=lambda e: e["start"])
        return items[: limit or self.cfg.max_events]

    def payload(self, user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        return {"events": self.upcoming(user_id), "updated_at": time.time()}

    def publish(self, user_id: int = GUEST_USER_ID) -> None:
        self.bus.publish(self.TOPIC, self.payload(user_id), retain=True)

    def add(self, title: str, time_str: str, *, date: str | None = None, repeat: str | None = None,
            weekday: str | None = None, user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        if parse_time(time_str) is None:
            raise ValueError("time must look like 09:30 or 9:30 PM")
        hour, minute = parse_time(time_str)  # type: ignore[misc]
        event = self.store.add_event(title, f"{hour:02d}:{minute:02d}", date=date or None,
                                     repeat=repeat or None, weekday=weekday or None, user_id=user_id)
        self.publish()
        return event

    def delete(self, event_id: int) -> None:
        self.store.delete_event(event_id)
        self.publish()

    # ------------------------------------------------------------ internals
    def _import_legacy_file(self) -> None:
        if self.store.list_events():
            return
        path = self.settings.resolve_path(self.cfg.file)
        if not path.exists():
            return
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            events = raw.get("events", raw if isinstance(raw, list) else [])
            for ev in events:
                if ev.get("title") and ev.get("time") and parse_time(ev["time"]):
                    h, m = parse_time(ev["time"])  # type: ignore[misc]
                    self.store.add_event(ev["title"], f"{h:02d}:{m:02d}", date=ev.get("date"),
                                         repeat=ev.get("repeat"), weekday=ev.get("weekday"))
            log.info("Imported %d events from %s", len(events), path)
        except Exception:
            log.exception("Could not import %s", path)
