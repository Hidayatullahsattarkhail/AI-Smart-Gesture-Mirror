"""Alarms (persistent) and timers (in-memory) with a ringing tone and spoken announcements."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import GUEST_USER_ID, Store

log = logging.getLogger(__name__)

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday",
             "sat": "Saturday", "sun": "Sunday"}


def next_fire(alarm: dict[str, Any], now: datetime | None = None) -> datetime | None:
    """Next time this alarm should ring, or None if disabled/invalid."""
    if not alarm.get("enabled", True):
        return None
    try:
        hour, minute = (int(x) for x in str(alarm["time"]).split(":")[:2])
    except (ValueError, KeyError):
        return None
    now = now or datetime.now()
    days = alarm.get("days") or []
    for offset in range(0, 8):
        candidate = (now + timedelta(days=offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            continue
        if not days or WEEKDAYS[candidate.weekday()] in days:
            return candidate
    return None


def alarm_tone(sample_rate: int = 22050) -> np.ndarray:
    """A friendly 3-beep pattern followed by a pause (one loop iteration)."""
    beep_len = int(0.16 * sample_rate)
    gap = np.zeros(int(0.10 * sample_rate), dtype=np.float32)
    t = np.arange(beep_len) / sample_rate
    env = np.minimum(1.0, np.minimum(t / 0.01, (beep_len / sample_rate - t) / 0.03))
    beep = (0.6 * np.sin(2 * np.pi * 880 * t) + 0.3 * np.sin(2 * np.pi * 1320 * t)) * env
    pattern = np.concatenate([beep, gap, beep, gap, beep, np.zeros(int(0.9 * sample_rate), dtype=np.float32)])
    return pattern.astype(np.float32).reshape(-1, 1)


class AlarmService:
    TOPIC = "data.alarms"

    def __init__(self, settings: Settings, bus: EventBus, store: Store, *,
                 on_announce: Callable[[str, str], None] | None = None,
                 speaker: Any | None = None) -> None:
        self.settings = settings
        self.cfg = settings.alarms
        self.bus = bus
        self.store = store
        self.on_announce = on_announce or (lambda text, lang: None)
        self._speaker = speaker  # anything with play_array(audio, rate) and stop()
        self.timers: dict[int, dict[str, Any]] = {}
        self._timer_ids = itertools.count(1)
        self.ringing: dict[str, Any] | None = None
        self._ring_thread: threading.Thread | None = None
        self._ring_stop = threading.Event()
        self._task: asyncio.Task[None] | None = None
        self.lang = "en"
        self._snoozed: list[dict[str, Any]] = []  # one-shot re-arms

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self.publish()
        self._task = asyncio.create_task(self._loop(), name="alarms")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        self.dismiss(silent=True)

    async def _loop(self) -> None:
        tick = 0
        while True:
            try:
                self.check(datetime.now())
            except Exception:
                log.exception("Alarm check failed")
            tick += 1
            if self.timers and tick % 10 == 0:
                self.publish()  # keep countdowns honest even if a client missed an event
            await asyncio.sleep(1)

    # --------------------------------------------------------------- alarms
    def list_alarms(self, user_id: int | None = None) -> list[dict[str, Any]]:
        now = datetime.now()
        alarms = self.store.list_alarms(user_id)
        for a in alarms:
            nf = next_fire(a, now)
            a["next_fire"] = nf.isoformat(timespec="minutes") if nf else None
        alarms.sort(key=lambda a: a["next_fire"] or "9999")
        return alarms

    def add_alarm(self, hour: int, minute: int, *, label: str | None = None, days: list[str] | None = None,
                  user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        alarm = self.store.add_alarm(f"{hour:02d}:{minute:02d}", label=label, days=days, user_id=user_id)
        self.publish()
        nf = next_fire(alarm)
        alarm["next_fire"] = nf.isoformat(timespec="minutes") if nf else None
        return alarm

    def update_alarm(self, alarm_id: int, **fields: Any) -> dict[str, Any] | None:
        alarm = self.store.update_alarm(alarm_id, **fields)
        self.publish()
        return alarm

    def delete_alarm(self, alarm_id: int) -> None:
        self.store.delete_alarm(alarm_id)
        self.publish()

    def cancel_latest_alarm(self, user_id: int | None = None) -> dict[str, Any] | None:
        alarms = [a for a in self.list_alarms(user_id) if a["enabled"]]
        if not alarms:
            return None
        target = alarms[0]  # the one that rings next
        self.delete_alarm(target["id"])
        return target

    # --------------------------------------------------------------- timers
    def add_timer(self, seconds: int, label: str | None = None) -> dict[str, Any]:
        seconds = max(1, int(seconds))
        tid = next(self._timer_ids)
        ends = time.time() + seconds
        timer = {"id": tid, "label": label or "", "duration": seconds, "ends_at": ends,
                 "ends_at_iso": datetime.fromtimestamp(ends).isoformat(timespec="seconds")}
        self.timers[tid] = timer
        self.publish()
        return timer

    def cancel_timer(self, timer_id: int | None = None) -> dict[str, Any] | None:
        if timer_id is None:
            if not self.timers:
                return None
            timer_id = min(self.timers, key=lambda i: self.timers[i]["ends_at"])
        timer = self.timers.pop(timer_id, None)
        self.publish()
        return timer

    def timer_payloads(self) -> list[dict[str, Any]]:
        now = time.time()
        return [{**t, "remaining": max(0, round(t["ends_at"] - now))}
                for t in sorted(self.timers.values(), key=lambda t: t["ends_at"])]

    # -------------------------------------------------------------- ringing
    def check(self, now: datetime) -> None:
        """Fire anything that is due. Called every second."""
        if self.ringing:
            if time.time() - self.ringing["since"] > self.cfg.ring_seconds:
                self.dismiss()
            return

        # snoozes
        for s in list(self._snoozed):
            if now >= s["at"]:
                self._snoozed.remove(s)
                self._fire(s["kind"], s["id"], s["label"], s.get("time"))
                return

        # timers
        for tid, timer in list(self.timers.items()):
            if time.time() >= timer["ends_at"]:
                del self.timers[tid]
                self._fire("timer", tid, timer["label"], None)
                return

        # alarms
        for alarm in self.store.list_alarms():
            if not alarm["enabled"]:
                continue
            nf = next_fire(alarm, now - timedelta(seconds=1))
            if nf is None or nf > now:
                continue
            stamp = nf.isoformat(timespec="minutes")
            if alarm.get("last_fired") == stamp:
                continue
            self.store.mark_alarm_fired(alarm["id"], stamp)
            if not alarm.get("days"):
                self.store.update_alarm(alarm["id"], enabled=False)  # one-shot
            self._fire("alarm", alarm["id"], alarm.get("label") or "", alarm["time"])
            return

    def _fire(self, kind: str, item_id: int, label: str, at: str | None) -> None:
        self.ringing = {"kind": kind, "id": item_id, "label": label, "time": at, "since": time.time()}
        log.info("%s ringing: %s", kind, label or at or item_id)
        self.bus.publish("alarm.ring", {k: v for k, v in self.ringing.items()})
        self.publish()
        self._start_tone()
        self.on_announce(*self.announcement(self.ringing, self.lang))

    def announcement(self, ringing: dict[str, Any], lang: str) -> tuple[str, str]:
        label = ringing.get("label") or ""
        if ringing["kind"] == "timer":
            if lang == "ur":
                return (f"{label} کا ٹائمر ختم ہو گیا۔" if label else "آپ کا ٹائمر ختم ہو گیا۔"), "ur"
            return (f"Your {label} timer is done." if label else "Your timer is done."), "en"
        now = datetime.now()
        if lang == "ur":
            t = now.strftime("%I:%M").lstrip("0")
            return (f"{t} بج گئے ہیں۔ {label}" if label else f"{t} بج گئے ہیں۔ اٹھنے کا وقت ہو گیا۔"), "ur"
        t = now.strftime("%I:%M %p").lstrip("0")
        return (f"It's {t}. {label}" if label else f"It's {t}. Time to get up."), "en"

    def dismiss(self, *, silent: bool = False) -> dict[str, Any] | None:
        ringing, self.ringing = self.ringing, None
        self._ring_stop.set()
        if self._speaker is not None:
            with contextlib.suppress(Exception):
                self._speaker.stop()
        if ringing and not silent:
            self.bus.publish("alarm.dismissed", {"kind": ringing["kind"], "id": ringing["id"]})
        if ringing or not silent:
            self.publish()
        return ringing

    def snooze(self, minutes: int | None = None) -> dict[str, Any] | None:
        ringing = self.dismiss(silent=True)
        if not ringing:
            return None
        minutes = minutes or self.cfg.snooze_minutes
        at = datetime.now() + timedelta(minutes=minutes)
        self._snoozed.append({**ringing, "at": at})
        self.bus.publish("alarm.snoozed", {"kind": ringing["kind"], "id": ringing["id"], "until": at.isoformat()})
        self.publish()
        return {"until": at, "minutes": minutes}

    def _start_tone(self) -> None:
        if self._speaker is None:
            return
        self._ring_stop.clear()

        def _run() -> None:
            tone = alarm_tone()
            gain = max(0.0, min(1.0, self.cfg.volume / 100))
            while not self._ring_stop.is_set():
                ok = self._speaker.play_array(tone * gain, 22050)
                if not ok:
                    break

        self._ring_thread = threading.Thread(target=_run, name="alarm-tone", daemon=True)
        self._ring_thread.start()

    # ----------------------------------------------------------------- state
    def payload(self, user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        ringing = None
        if self.ringing:
            ringing = {**self.ringing}
        snoozed = [{"kind": s["kind"], "label": s["label"], "until": s["at"].isoformat(timespec="minutes")}
                   for s in self._snoozed]
        return {"alarms": self.list_alarms(user_id if user_id else None), "timers": self.timer_payloads(),
                "ringing": ringing, "snoozed": snoozed, "updated_at": time.time()}

    def publish(self) -> None:
        self.bus.publish(self.TOPIC, self.payload(), retain=True)

    @staticmethod
    def describe_days(days: list[str] | None, lang: str = "en") -> str:
        if not days:
            return "once" if lang == "en" else "ایک بار"
        if len(days) == 7:
            return "every day" if lang == "en" else "روزانہ"
        if days == WEEKDAYS[:5]:
            return "on weekdays" if lang == "en" else "ہفتے کے دنوں میں"
        if days == WEEKDAYS[5:]:
            return "on weekends" if lang == "en" else "ویک اینڈ پر"
        names = [DAY_NAMES[d] for d in days if d in DAY_NAMES]
        return ("every " + ", ".join(names)) if lang == "en" else ("ہر " + "، ".join(names))
