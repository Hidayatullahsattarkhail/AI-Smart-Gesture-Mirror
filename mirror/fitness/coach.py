"""The coach: runs workouts, counts out loud, gives form cues, watches posture between workouts."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import GUEST_USER_ID, Store
from mirror.fitness.exercises import (
    EXERCISES,
    Exercise,
    Point,
    PostureMonitor,
    RepCounter,
    find_exercise,
    update_counter,
)

log = logging.getLogger(__name__)

NUMBERS_UR = ["صفر", "ایک", "دو", "تین", "چار", "پانچ", "چھ", "سات", "آٹھ", "نو", "دس", "گیارہ", "بارہ", "تیرہ", "چودہ",
              "پندرہ", "سولہ", "سترہ", "اٹھارہ", "انیس", "بیس"]


def number_word(n: int, lang: str) -> str:
    if lang == "ur" and 0 <= n < len(NUMBERS_UR):
        return NUMBERS_UR[n]
    return str(n)


class FitnessService:
    TOPIC = "fitness.state"
    POSE_TOPIC = "vision.pose"

    def __init__(self, settings: Settings, bus: EventBus, store: Store,
                 on_announce: Callable[[str, str], None] | None = None) -> None:
        self.settings = settings
        self.cfg = settings.fitness
        self.bus = bus
        self.store = store
        self.on_announce = on_announce or (lambda text, lang: None)
        self._lock = threading.Lock()

        self.active = False
        self.exercise: Exercise | None = None
        self.counter: RepCounter | None = None
        self.target: int | None = None
        self.user_id = GUEST_USER_ID
        self.lang = "en"
        self.started_at: float | None = None
        self.feedback = ""
        self.feedback_ur = ""
        self.stage = "idle"
        self.angle: float | None = None
        self._last_cue_t = float("-inf")
        self._last_pose_pub = float("-inf")
        self._last_state_pub = float("-inf")

        self.posture = PostureMonitor()
        self.posture_reading: dict[str, Any] | None = None
        self._bad_posture_since: float | None = None
        self._last_posture_alert = float("-inf")
        self._last_posture_pub = float("-inf")

    # ---------------------------------------------------------------- workout
    def start(self, exercise_key: str, target: int | None = None, *, user_id: int = GUEST_USER_ID,
              lang: str = "en") -> dict[str, Any]:
        ex = EXERCISES.get(exercise_key) or find_exercise(exercise_key)
        if ex is None:
            raise ValueError(f"unknown exercise {exercise_key!r}")
        with self._lock:
            self.active = True
            self.exercise = ex
            self.counter = RepCounter(ex)
            self.target = target
            self.user_id = user_id
            self.lang = lang
            self.started_at = time.time()
            self.feedback = self.feedback_ur = ""
            self.stage = "idle"
            self.angle = None
        log.info("Workout started: %s target=%s", ex.key, target)
        self.publish(force=True)
        return self.payload()

    def stop(self, *, announce: bool = True) -> dict[str, Any] | None:
        with self._lock:
            if not self.active or self.exercise is None or self.counter is None:
                return None
            ex, counter, started = self.exercise, self.counter, self.started_at or time.time()
            self.active = False
        duration = int(time.time() - started)
        reps = counter.reps if ex.kind != "hold" else int(counter.hold_seconds)
        record = self.store.add_workout(self.user_id, ex.key, reps, datetime.fromtimestamp(started).isoformat(timespec="seconds"),
                                        datetime.now().isoformat(timespec="seconds"),
                                        notes=f"{duration}s")
        summary = self.summary_text(ex, reps, duration, self.lang)
        if announce:
            self.on_announce(summary, self.lang)
        self.publish(force=True)
        return {**record, "summary": summary, "duration": duration}

    def summary_text(self, ex: Exercise, reps: int, duration: int, lang: str) -> str:
        mins, secs = divmod(duration, 60)
        if lang == "ur":
            dur = f"{mins} منٹ {secs} سیکنڈ" if mins else f"{secs} سیکنڈ"
            if ex.kind == "hold":
                return f"شاباش! آپ نے {reps} سیکنڈ پلینک کیا۔"
            return f"شاباش! {dur} میں {reps} {ex.name_ur}۔"
        dur = f"{mins} minute{'s' if mins != 1 else ''} {secs} seconds" if mins else f"{secs} seconds"
        if ex.kind == "hold":
            return f"Great work! You held the plank for {reps} seconds."
        return f"Great work! {reps} {ex.name} in {dur}."

    # --------------------------------------------------------------- per pose
    def on_pose(self, landmarks: list[Point], t: float | None = None) -> None:
        """Called from the vision thread with the latest pose."""
        if t is None:
            t = time.time()
        if self.active and self.counter is not None and self.exercise is not None:
            self._workout_step(landmarks, t)
        elif self.cfg.posture_alerts:
            self._posture_step(landmarks, t)
        if t - self._last_pose_pub >= 0.1 and (self.active or self.cfg.publish_pose_when_idle):
            self._last_pose_pub = t
            self.bus.publish(self.POSE_TOPIC, {"landmarks": [[round(x, 4), round(y, 4), round(v, 2)] for x, y, v in landmarks],
                                               "ts": t})

    def _workout_step(self, lm: list[Point], t: float) -> None:
        assert self.counter and self.exercise
        upd = update_counter(self.counter, lm, t)
        self.stage, self.angle = upd.stage, upd.angle
        ex = self.exercise
        changed = upd.new_rep
        if upd.cue and t - self._last_cue_t > 8:
            self.feedback, self.feedback_ur = upd.cue, upd.cue_ur or upd.cue
            self._last_cue_t = t
            self.on_announce(self.feedback_ur if self.lang == "ur" else self.feedback, self.lang)
            changed = True
        if upd.new_rep:
            n = upd.reps
            if self.target and n >= self.target:
                self.on_announce(f"{number_word(n, self.lang)}! " + ("ہو گیا!" if self.lang == "ur" else "Done!"), self.lang)
                self.publish(force=True)
                self.stop(announce=True)
                return
            if n % self.cfg.count_every == 0 or n <= 3:
                self.on_announce(number_word(n, self.lang), self.lang)
        if ex.kind == "hold":
            secs = int(upd.hold_seconds)
            if secs and secs % 10 == 0 and abs(upd.hold_seconds - secs) < 0.08:
                self.on_announce(f"{secs} " + ("سیکنڈ" if self.lang == "ur" else "seconds"), self.lang)
                changed = True
        if changed or t - self._last_state_pub > 1.0:
            self.publish(force=changed)

    def _posture_step(self, lm: list[Point], t: float) -> None:
        reading = self.posture.read(lm)
        if reading is None:
            return
        self.posture_reading = {"score": reading.score, "tilt": reading.shoulder_tilt_deg,
                                "head_forward": reading.head_forward, "slouch": reading.slouch,
                                "tips": reading.tips, "tips_ur": reading.tips_ur, "ts": t}
        bad = reading.score < 60
        if bad:
            self._bad_posture_since = self._bad_posture_since or t
            if (t - self._bad_posture_since >= self.cfg.posture_alert_after_s
                    and t - self._last_posture_alert >= self.cfg.posture_cooldown_s):
                self._last_posture_alert = t
                tip = (reading.tips_ur[0] if self.lang == "ur" else reading.tips[0]) if reading.tips else ""
                self.on_announce(("ذرا اپنی پوزیشن ٹھیک کریں۔ " if self.lang == "ur" else "Quick posture check. ") + tip,
                                 self.lang)
                self.bus.publish("fitness.posture_alert", self.posture_reading)
        else:
            self._bad_posture_since = None
        if t - self._last_posture_pub >= 5:
            self._last_posture_pub = t
            self.publish(force=True)

    # ------------------------------------------------------------------ state
    def payload(self) -> dict[str, Any]:
        ex = self.exercise
        counter = self.counter
        return {
            "active": self.active,
            "exercise": ex.key if ex else None,
            "exercise_name": ex.name if ex else None,
            "exercise_name_ur": ex.name_ur if ex else None,
            "kind": ex.kind if ex else None,
            "reps": counter.reps if counter else 0,
            "hold_seconds": round(counter.hold_seconds, 1) if counter else 0,
            "target": self.target,
            "stage": self.stage,
            "angle": self.angle,
            "feedback": self.feedback,
            "feedback_ur": self.feedback_ur,
            "elapsed": int(time.time() - self.started_at) if self.active and self.started_at else 0,
            "posture": self.posture_reading,
            "exercises": [{"key": k, "name": e.name, "name_ur": e.name_ur, "kind": e.kind} for k, e in EXERCISES.items()],
            "updated_at": time.time(),
        }

    def publish(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_state_pub < 1.0:
            return
        self._last_state_pub = now
        self.bus.publish(self.TOPIC, self.payload(), retain=True)

    def history(self, user_id: int, limit: int = 30) -> list[dict[str, Any]]:
        return self.store.list_workouts(user_id, limit)
