"""Pure exercise logic on top of 33 MediaPipe pose landmarks (no MediaPipe import here).

A landmark list is ``[(x, y, visibility), ...]`` with normalised coordinates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

# MediaPipe Pose landmark indices
NOSE, L_EYE, R_EYE, L_EAR, R_EAR = 0, 2, 5, 7, 8
L_SHOULDER, R_SHOULDER, L_ELBOW, R_ELBOW, L_WRIST, R_WRIST = 11, 12, 13, 14, 15, 16
L_HIP, R_HIP, L_KNEE, R_KNEE, L_ANKLE, R_ANKLE = 23, 24, 25, 26, 27, 28

SIDES = {
    "left": {"shoulder": L_SHOULDER, "elbow": L_ELBOW, "wrist": L_WRIST, "hip": L_HIP, "knee": L_KNEE,
             "ankle": L_ANKLE, "ear": L_EAR},
    "right": {"shoulder": R_SHOULDER, "elbow": R_ELBOW, "wrist": R_WRIST, "hip": R_HIP, "knee": R_KNEE,
              "ankle": R_ANKLE, "ear": R_EAR},
}

Point = tuple[float, float, float]


def angle(a: Point, b: Point, c: Point) -> float:
    """Angle ABC in degrees (0..180)."""
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    if n1 < 1e-6 or n2 < 1e-6:
        return 180.0
    cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos))


def visible(lm: list[Point], *idx: int, threshold: float = 0.5) -> bool:
    return all(lm[i][2] >= threshold for i in idx)


def joint_angle(lm: list[Point], joint: tuple[str, str, str]) -> float | None:
    """Average the joint angle over the sides that are visible (camera is usually frontal)."""
    values = []
    for side in SIDES.values():
        a, b, c = (side[j] for j in joint)
        if visible(lm, a, b, c):
            values.append(angle(lm[a], lm[b], lm[c]))
    if not values:
        return None
    return sum(values) / len(values)


# --------------------------------------------------------------------- exercises
@dataclass
class Exercise:
    key: str
    name: str
    name_ur: str
    joint: tuple[str, str, str] | None     # angle to track
    down: float                            # angle at the bottom of the movement
    up: float                              # angle at the top (rep counted when returning here)
    inverted: bool = False                 # kept for config compatibility; thresholds already encode direction
    depth_margin: float = 15.0             # how far short of `down` still counts as a shallow rep
    kind: str = "reps"                     # reps | hold | jacks
    cue_shallow: str = "Go a little lower."
    cue_shallow_ur: str = "تھوڑا اور نیچے جائیں۔"


EXERCISES: dict[str, Exercise] = {
    "squat": Exercise("squat", "squats", "اسکواٹس", ("hip", "knee", "ankle"), down=100, up=160),
    "lunge": Exercise("lunge", "lunges", "لنجز", ("hip", "knee", "ankle"), down=105, up=160),
    "pushup": Exercise("pushup", "push-ups", "پش اپس", ("shoulder", "elbow", "wrist"), down=95, up=155,
                       cue_shallow="Lower your chest a bit more.", cue_shallow_ur="سینہ تھوڑا اور نیچے لائیں۔"),
    "bicep_curl": Exercise("bicep_curl", "bicep curls", "بائسپ کرلز", ("shoulder", "elbow", "wrist"), down=55, up=150,
                           inverted=True, cue_shallow="Curl all the way up.", cue_shallow_ur="پوری طرح اوپر لائیں۔"),
    "shoulder_press": Exercise("shoulder_press", "shoulder presses", "شولڈر پریس", ("shoulder", "elbow", "wrist"),
                               down=95, up=160, inverted=True, cue_shallow="Press all the way up.",
                               cue_shallow_ur="پوری طرح اوپر دھکیلیں۔"),
    "situp": Exercise("situp", "sit-ups", "سٹ اپس", ("shoulder", "hip", "knee"), down=80, up=140, inverted=True,
                      cue_shallow="Come up a little higher.", cue_shallow_ur="تھوڑا اور اوپر آئیں۔"),
    "jumping_jack": Exercise("jumping_jack", "jumping jacks", "جمپنگ جیکس", None, down=0, up=0, kind="jacks"),
    "plank": Exercise("plank", "plank", "پلینک", ("shoulder", "hip", "ankle"), down=0, up=0, kind="hold"),
}
ALIASES = {
    "squats": "squat", "squat": "squat", "اسکواٹ": "squat", "اسکواٹس": "squat",
    "lunges": "lunge", "lunge": "lunge",
    "push ups": "pushup", "push-ups": "pushup", "pushups": "pushup", "push up": "pushup", "pushup": "pushup",
    "پش اپ": "pushup", "پش اپس": "pushup",
    "curls": "bicep_curl", "bicep curls": "bicep_curl", "bicep curl": "bicep_curl", "biceps": "bicep_curl",
    "کرلز": "bicep_curl",
    "shoulder press": "shoulder_press", "shoulder presses": "shoulder_press", "overhead press": "shoulder_press",
    "sit ups": "situp", "sit-ups": "situp", "situps": "situp", "crunches": "situp",
    "jumping jacks": "jumping_jack", "jumping jack": "jumping_jack", "star jumps": "jumping_jack",
    "plank": "plank", "پلینک": "plank",
}


def find_exercise(text: str) -> Exercise | None:
    t = text.lower()
    for alias in sorted(ALIASES, key=len, reverse=True):
        if alias in t:
            return EXERCISES[ALIASES[alias]]
    return None


# --------------------------------------------------------------------- counters
@dataclass
class RepUpdate:
    reps: int
    stage: str                 # up | down | hold | idle
    angle: float | None
    new_rep: bool = False
    cue: str | None = None
    cue_ur: str | None = None
    hold_seconds: float = 0.0


@dataclass
class RepCounter:
    exercise: Exercise
    reps: int = 0
    stage: str = "up"
    _min_angle: float = 180.0
    _max_angle: float = 0.0
    _shallow_streak: int = 0
    _hold_start: float | None = None
    hold_seconds: float = 0.0
    history: list[float] = field(default_factory=list)

    def feed_angle(self, value: float | None, t: float = 0.0) -> RepUpdate:
        ex = self.exercise
        if value is None:
            return RepUpdate(self.reps, self.stage, None)
        # Every rep exercise is "angle drops below `down`, then rises above `up`": squats (knee),
        # push-ups (elbow), curls (elbow closes then opens), presses, sit-ups (hip).
        down, up = ex.down, ex.up
        new_rep = False
        cue = cue_ur = None
        if self.stage == "up":
            if value < down:
                self.stage = "down"
                self._min_angle = value
        else:
            self._min_angle = min(self._min_angle, value)
            if value > up:
                self.stage = "up"
                self.reps += 1
                new_rep = True
                self.history.append(self._min_angle)
                if self._min_angle > down - ex.depth_margin * 0.4:
                    self._shallow_streak += 1
                else:
                    self._shallow_streak = 0
                if self._shallow_streak >= 2:
                    cue, cue_ur = ex.cue_shallow, ex.cue_shallow_ur
                    self._shallow_streak = 0
        return RepUpdate(self.reps, self.stage, round(value, 1), new_rep, cue, cue_ur)

    def feed_hold(self, holding: bool, t: float) -> RepUpdate:
        if holding:
            if self._hold_start is None:
                self._hold_start = t
            self.hold_seconds = t - self._hold_start
            self.stage = "hold"
        else:
            if self._hold_start is not None and self.hold_seconds >= 1:
                pass  # keep the best time
            self._hold_start = None
            self.stage = "idle"
        return RepUpdate(self.reps, self.stage, None, hold_seconds=round(self.hold_seconds, 1))

    def feed_jack(self, open_: bool) -> RepUpdate:
        new_rep = False
        if self.stage == "up" and open_:
            self.stage = "down"
        elif self.stage == "down" and not open_:
            self.stage = "up"
            self.reps += 1
            new_rep = True
        return RepUpdate(self.reps, self.stage, None, new_rep)


def plank_holding(lm: list[Point]) -> bool:
    a = joint_angle(lm, ("shoulder", "hip", "ankle"))
    if a is None or a < 160:
        return False
    # body roughly horizontal: shoulders and ankles at similar height, hips not sagging
    sh_y = (lm[L_SHOULDER][1] + lm[R_SHOULDER][1]) / 2
    an_y = (lm[L_ANKLE][1] + lm[R_ANKLE][1]) / 2
    return abs(sh_y - an_y) < 0.25


def jack_open(lm: list[Point]) -> bool:
    if not visible(lm, NOSE, L_WRIST, R_WRIST, L_ANKLE, R_ANKLE, L_SHOULDER, R_SHOULDER):
        return False
    hands_up = lm[L_WRIST][1] < lm[NOSE][1] and lm[R_WRIST][1] < lm[NOSE][1]
    shoulder_w = abs(lm[L_SHOULDER][0] - lm[R_SHOULDER][0]) or 1e-6
    feet_apart = abs(lm[L_ANKLE][0] - lm[R_ANKLE][0]) > shoulder_w * 1.3
    return hands_up and feet_apart


def update_counter(counter: RepCounter, lm: list[Point], t: float) -> RepUpdate:
    ex = counter.exercise
    if ex.kind == "hold":
        return counter.feed_hold(plank_holding(lm), t)
    if ex.kind == "jacks":
        return counter.feed_jack(jack_open(lm))
    return counter.feed_angle(joint_angle(lm, ex.joint), t)  # type: ignore[arg-type]


# ----------------------------------------------------------------------- posture
@dataclass
class PostureReading:
    score: int                      # 0..100
    shoulder_tilt_deg: float
    head_forward: float             # ear-to-shoulder horizontal offset / shoulder width
    slouch: float                   # 0 = upright, 1 = heavily collapsed torso
    tips: list[str] = field(default_factory=list)
    tips_ur: list[str] = field(default_factory=list)


class PostureMonitor:
    """Front-camera posture estimate; calibrates torso length per session."""

    def __init__(self) -> None:
        self.best_ratio = 0.0

    def read(self, lm: list[Point]) -> PostureReading | None:
        if not visible(lm, L_SHOULDER, R_SHOULDER, L_HIP, R_HIP):
            return None
        ls, rs, lh, rh = lm[L_SHOULDER], lm[R_SHOULDER], lm[L_HIP], lm[R_HIP]
        shoulder_w = math.hypot(ls[0] - rs[0], ls[1] - rs[1]) or 1e-6
        tilt = abs(math.degrees(math.atan2(ls[1] - rs[1], ls[0] - rs[0])))
        tilt = min(tilt, 180 - tilt)
        torso = (math.hypot(ls[0] - lh[0], ls[1] - lh[1]) + math.hypot(rs[0] - rh[0], rs[1] - rh[1])) / 2
        ratio = torso / shoulder_w
        self.best_ratio = max(self.best_ratio, ratio)
        slouch = 0.0 if self.best_ratio == 0 else max(0.0, min(1.0, (self.best_ratio - ratio) / (self.best_ratio * 0.25)))
        head_forward = 0.0
        if visible(lm, L_EAR, R_EAR):
            ear_x = (lm[L_EAR][0] + lm[R_EAR][0]) / 2
            sh_x = (ls[0] + rs[0]) / 2
            head_forward = abs(ear_x - sh_x) / shoulder_w
        tips, tips_ur = [], []
        score = 100.0
        if tilt > 8:
            score -= min(30, (tilt - 8) * 3)
            tips.append("Level your shoulders.")
            tips_ur.append("کندھے برابر رکھیں۔")
        if slouch > 0.35:
            score -= min(55, slouch * 60)
            tips.append("Sit up straight, shoulders back.")
            tips_ur.append("سیدھے بیٹھیں، کندھے پیچھے۔")
        if head_forward > 0.3:
            score -= min(30, (head_forward - 0.3) * 60)
            tips.append("Bring your head back over your shoulders.")
            tips_ur.append("سر کو کندھوں کے اوپر رکھیں۔")
        return PostureReading(int(max(0, round(score))), round(tilt, 1), round(head_forward, 2), round(slouch, 2),
                              tips, tips_ur)


def to_points(pose_landmarks: list[Any]) -> list[Point]:
    """Convert MediaPipe NormalizedLandmark objects into plain tuples."""
    return [(float(p.x), float(p.y), float(getattr(p, "visibility", 1.0) or 0.0)) for p in pose_landmarks]
