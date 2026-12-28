"""Fitness coach logic: angles, rep counting with cues, plank, jacks, posture, service flow."""

import math

from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import Store
from mirror.fitness.coach import FitnessService
from mirror.fitness.exercises import (
    EXERCISES,
    L_ANKLE,
    L_EAR,
    L_ELBOW,
    L_HIP,
    L_KNEE,
    L_SHOULDER,
    L_WRIST,
    NOSE,
    R_ANKLE,
    R_EAR,
    R_ELBOW,
    R_HIP,
    R_KNEE,
    R_SHOULDER,
    R_WRIST,
    PostureMonitor,
    RepCounter,
    angle,
    find_exercise,
    jack_open,
    joint_angle,
    update_counter,
)


def blank():
    return [(0.5, 0.5, 0.0)] * 33


def standing(knee_angle=175.0):
    """Frontal body with legs bent to ``knee_angle`` at the knee (hip-knee-ankle)."""
    lm = blank()
    lm[NOSE] = (0.5, 0.10, 1.0)
    lm[L_EAR], lm[R_EAR] = (0.47, 0.11, 1.0), (0.53, 0.11, 1.0)
    lm[L_SHOULDER], lm[R_SHOULDER] = (0.40, 0.25, 1.0), (0.60, 0.25, 1.0)
    lm[L_HIP], lm[R_HIP] = (0.43, 0.55, 1.0), (0.57, 0.55, 1.0)
    # knee position chosen so the hip-knee-ankle angle equals knee_angle (ankle straight below hip)
    theta = math.radians(180 - knee_angle) / 2
    for hip, knee, ankle, sign in ((L_HIP, L_KNEE, L_ANKLE, -1), (R_HIP, R_KNEE, R_ANKLE, 1)):
        hx, hy = lm[hip][0], lm[hip][1]
        lm[knee] = (hx + sign * 0.2 * math.sin(theta), hy + 0.2 * math.cos(theta), 1.0)
        lm[ankle] = (hx, hy + 0.4 * math.cos(theta), 1.0)
    lm[L_ELBOW], lm[R_ELBOW] = (0.37, 0.40, 1.0), (0.63, 0.40, 1.0)
    lm[L_WRIST], lm[R_WRIST] = (0.36, 0.55, 1.0), (0.64, 0.55, 1.0)
    return lm


def test_angle_math():
    assert abs(angle((0, 0, 1), (1, 0, 1), (2, 0, 1)) - 180) < 1e-6
    assert abs(angle((0, 0, 1), (0, 1, 1), (1, 1, 1)) - 90) < 1e-6
    assert abs(joint_angle(standing(90), ("hip", "knee", "ankle")) - 90) < 1.0
    assert abs(joint_angle(standing(170), ("hip", "knee", "ankle")) - 170) < 1.0
    assert joint_angle(blank(), ("hip", "knee", "ankle")) is None


def test_squat_counting_and_shallow_cue():
    counter = RepCounter(EXERCISES["squat"])
    deep = [175, 150, 120, 95, 85, 95, 130, 165, 175]
    new_reps = []
    for i, a in enumerate(deep):
        upd = counter.feed_angle(a, i * 0.1)
        new_reps.append(upd.new_rep)
    assert counter.reps == 1 and new_reps == [False] * 7 + [True, False] and upd.cue is None
    # two shallow reps in a row trigger the cue
    shallow = [175, 130, 99, 99, 130, 175]
    cues = []
    for _ in range(2):
        for a in shallow:
            upd = counter.feed_angle(a)
            if upd.cue:
                cues.append(upd.cue)
    assert counter.reps == 3 and cues == [EXERCISES["squat"].cue_shallow]
    # jitter around the threshold does not double count
    for a in [161, 158, 162, 159, 163]:
        counter.feed_angle(a)
    assert counter.reps == 3


def test_bicep_curl_is_inverted():
    counter = RepCounter(EXERCISES["bicep_curl"])
    for a in [160, 120, 80, 45, 40, 60, 110, 160]:
        upd = counter.feed_angle(a)
    assert counter.reps == 1 and upd.new_rep


def test_update_counter_with_landmarks():
    counter = RepCounter(EXERCISES["squat"])
    for k in [175, 140, 95, 85, 95, 140, 175]:
        update_counter(counter, standing(k), 0.0)
    assert counter.reps == 1


def test_jumping_jack_and_plank():
    counter = RepCounter(EXERCISES["jumping_jack"])
    closed = standing()
    opened = standing()
    opened[L_WRIST], opened[R_WRIST] = (0.30, 0.02, 1.0), (0.70, 0.02, 1.0)
    opened[L_ANKLE], opened[R_ANKLE] = (0.25, 0.95, 1.0), (0.75, 0.95, 1.0)
    assert not jack_open(closed) and jack_open(opened)
    for lm in [closed, opened, closed, opened, closed]:
        update_counter(counter, lm, 0.0)
    assert counter.reps == 2

    plank = RepCounter(EXERCISES["plank"])
    horizontal = blank()
    horizontal[L_SHOULDER], horizontal[R_SHOULDER] = (0.20, 0.50, 1.0), (0.20, 0.52, 1.0)
    horizontal[L_HIP], horizontal[R_HIP] = (0.50, 0.50, 1.0), (0.50, 0.52, 1.0)
    horizontal[L_ANKLE], horizontal[R_ANKLE] = (0.80, 0.50, 1.0), (0.80, 0.52, 1.0)
    for t in range(0, 6):
        upd = update_counter(plank, horizontal, float(t))
    assert upd.stage == "hold" and abs(upd.hold_seconds - 5.0) < 1e-6
    upd = update_counter(plank, standing(), 6.0)
    assert upd.stage == "idle"


def test_posture_monitor_scores():
    monitor = PostureMonitor()
    good = monitor.read(standing())
    assert good is not None and good.score >= 90 and good.tips == []
    tilted = standing()
    tilted[L_SHOULDER] = (0.40, 0.30, 1.0)  # left shoulder dropped
    reading = monitor.read(tilted)
    assert reading.shoulder_tilt_deg > 8 and "Level your shoulders." in reading.tips
    slouched = standing()
    slouched[L_SHOULDER], slouched[R_SHOULDER] = (0.40, 0.40, 1.0), (0.60, 0.40, 1.0)  # torso collapsed
    reading = monitor.read(slouched)
    assert reading.slouch > 0.35 and any("straight" in t for t in reading.tips) and reading.score < 60


def test_find_exercise_aliases():
    assert find_exercise("start counting my push-ups").key == "pushup"
    assert find_exercise("let's do bicep curls").key == "bicep_curl"
    assert find_exercise("اسکواٹس شروع کرو").key == "squat"
    assert find_exercise("start a workout") is None


def test_fitness_service_workout_flow(tmp_path):
    store = Store(tmp_path / "f.db")
    bus = EventBus()
    said = []
    topics = []
    bus.subscribe("fitness.*", lambda e: topics.append(e.topic))
    bus.subscribe("vision.pose", lambda e: topics.append(e.topic))
    svc = FitnessService(Settings(), bus, store, on_announce=lambda t, lang: said.append(t))
    svc.start("squat", target=2, lang="en")
    assert svc.payload()["active"] and svc.payload()["exercise"] == "squat"
    t = 0.0
    for k in [175, 140, 95, 85, 95, 140, 175, 140, 90, 85, 95, 140, 175]:
        svc.on_pose(standing(k), t)
        t += 0.1
    # target reached → counted "1", then "2! Done!" and the workout saved itself
    assert said[0] == "1" and said[1].startswith("2! Done")
    assert not svc.active
    hist = svc.history(0)
    assert hist and hist[0]["exercise"] == "squat" and hist[0]["reps"] == 2
    assert "Great work! 2 squats" in said[-1]
    assert "fitness.state" in topics and "vision.pose" in topics
    assert svc.stop() is None  # nothing active
    store.close()


def test_fitness_service_urdu_and_posture_alert(tmp_path):
    store = Store(tmp_path / "f.db")
    svc = FitnessService(Settings(), EventBus(), store, on_announce=lambda t, lang: said.append((t, lang)))
    said = []
    svc.cfg.posture_alert_after_s = 1
    svc.cfg.posture_cooldown_s = 100
    svc.lang = "ur"
    slouched = standing()
    slouched[L_SHOULDER], slouched[R_SHOULDER] = (0.40, 0.40, 1.0), (0.60, 0.40, 1.0)
    svc.on_pose(standing(), 0.0)      # calibrates the upright torso
    svc.on_pose(slouched, 1.0)
    svc.on_pose(slouched, 2.5)
    assert said and said[-1][1] == "ur" and "پوزیشن" in said[-1][0]
    svc.on_pose(slouched, 4.0)
    assert len(said) == 1  # cooldown
    svc.start("pushup", lang="ur")
    for a in [170, 120, 90, 85, 95, 130, 170]:
        lm = standing()
        # elbows: put wrist/elbow so shoulder-elbow-wrist angle = a (use left side only)
        theta = math.radians(180 - a) / 2
        sx, sy = lm[L_SHOULDER][0], lm[L_SHOULDER][1]
        lm[L_ELBOW] = (sx - 0.15 * math.sin(theta), sy + 0.15 * math.cos(theta), 1.0)
        lm[L_WRIST] = (sx, sy + 0.30 * math.cos(theta), 1.0)
        lm[R_ELBOW] = (0.5, 0.5, 0.0)
        lm[R_WRIST] = (0.5, 0.5, 0.0)
        svc.on_pose(lm, 10.0)
    assert svc.payload()["reps"] == 1 and said[-1] == ("ایک", "ur")
    result = svc.stop()
    assert result and "شاباش" in result["summary"]
    store.close()
