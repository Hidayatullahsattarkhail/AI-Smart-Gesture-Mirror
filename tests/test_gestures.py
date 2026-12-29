from types import SimpleNamespace

from mirror.core.config import GesturesConfig
from mirror.vision.gestures import GestureStateMachine, pinch_ratio


def cfg(**kw):
    return GesturesConfig(smoothing=1.0, **kw)


def types_of(events):
    return [e.data.get("type") if e.type == "gesture" else e.type for e in events]


def test_click_sequence():
    m = GestureStateMachine(cfg())
    assert types_of(m.update(0.5, 0.5, 0.9, 0.0)) == ["hand", "cursor"]
    assert "pinch_start" in types_of(m.update(0.5, 0.5, 0.2, 0.03))
    assert types_of(m.update(0.502, 0.5, 0.2, 0.06)) == ["cursor"]      # inside drag threshold
    assert "click" in types_of(m.update(0.502, 0.5, 0.9, 0.09))
    assert m.state == "idle"


def test_drag_sequence_and_hysteresis():
    m = GestureStateMachine(cfg())
    m.update(0.2, 0.2, 0.9, 0.0)
    assert "pinch_start" in types_of(m.update(0.2, 0.2, 0.2, 0.03))
    assert "drag_start" in types_of(m.update(0.25, 0.2, 0.4, 0.06))      # 0.4 is inside the hysteresis band: still pinching
    ev = next(e for e in m.update(0.3, 0.2, 0.4, 0.09) if e.type == "gesture")
    assert ev.data["type"] == "drag_move" and abs(ev.data["dx"] - 0.1) < 1e-6
    assert "drag_end" in types_of(m.update(0.3, 0.2, 0.7, 0.12))         # above release threshold
    assert m.state == "idle" and m.pinching is False


def test_hand_lost_mid_drag_emits_drag_end_and_hidden():
    m = GestureStateMachine(cfg())
    m.update(0.2, 0.2, 0.9, 0.0)
    m.update(0.2, 0.2, 0.2, 0.03)
    m.update(0.3, 0.2, 0.2, 0.06)
    assert types_of(m.hand_lost()) == ["drag_end", "hand"]
    assert m.hand_lost() == []  # idempotent


def test_swipe_right_and_cooldown():
    m = GestureStateMachine(cfg(swipe_min_distance=0.25, swipe_max_seconds=0.6))
    events = []
    for i in range(8):
        events += m.update(0.2 + i * 0.05, 0.5, 0.9, i * 0.05)
    swipes = [e for e in events if e.type == "gesture" and e.data["type"] == "swipe"]
    assert len(swipes) == 1 and swipes[0].data["direction"] == "right"
    # another fast move within the 1 s cooldown must not fire again
    more = []
    for i in range(8):
        more += m.update(0.6 - i * 0.05, 0.5, 0.9, 0.5 + i * 0.05)
    assert not [e for e in more if e.type == "gesture" and e.data["type"] == "swipe"]


def test_no_swipe_while_pinching_or_diagonal():
    m = GestureStateMachine(cfg())
    events = []
    for i in range(8):  # pinching: a drag, not a swipe
        events += m.update(0.2 + i * 0.05, 0.5, 0.2, i * 0.05)
    assert not [e for e in events if e.type == "gesture" and e.data["type"] == "swipe"]
    m = GestureStateMachine(cfg())
    events = []
    for i in range(8):  # diagonal: ambiguous, ignored
        events += m.update(0.2 + i * 0.05, 0.2 + i * 0.05, 0.9, i * 0.05)
    assert not [e for e in events if e.type == "gesture" and e.data["type"] == "swipe"]


def test_smoothing_and_clamping():
    m = GestureStateMachine(GesturesConfig(smoothing=0.5))
    m.update(0.0, 0.0, 0.9, 0.0)            # first frame snaps
    cur = next(e for e in m.update(1.0, 1.0, 0.9, 0.03) if e.type == "cursor")
    assert cur.data == {"x": 0.5, "y": 0.5}
    cur = next(e for e in m.update(5.0, -5.0, 0.9, 0.06) if e.type == "cursor")
    assert 0 <= cur.data["x"] <= 1 and 0 <= cur.data["y"] <= 1


def test_pinch_ratio_is_scale_invariant():
    def hand(scale):
        pts = [SimpleNamespace(x=0.5, y=0.9)] * 21
        pts = list(pts)
        pts[0] = SimpleNamespace(x=0.5, y=0.9)
        pts[9] = SimpleNamespace(x=0.5, y=0.9 - 0.2 * scale)
        pts[8] = SimpleNamespace(x=0.5, y=0.5)
        pts[4] = SimpleNamespace(x=0.5 + 0.05 * scale, y=0.5)
        return pts
    assert abs(pinch_ratio(hand(1.0)) - pinch_ratio(hand(0.5))) < 1e-9
    assert abs(pinch_ratio(hand(1.0)) - 0.25) < 1e-9
