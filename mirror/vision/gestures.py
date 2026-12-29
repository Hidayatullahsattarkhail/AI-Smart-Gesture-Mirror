"""Pure gesture logic (no MediaPipe here, so it is fully unit-testable).

Input per frame: fingertip position (normalised 0..1), the pinch ratio
(thumb-index distance / palm size) and a timestamp. Output: a list of
events the hand tracker publishes on the bus.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from mirror.core.config import GesturesConfig


@dataclass
class GestureEvent:
    type: str
    data: dict[str, Any] = field(default_factory=dict)


class GestureStateMachine:
    def __init__(self, cfg: GesturesConfig) -> None:
        self.cfg = cfg
        self.x = 0.5
        self.y = 0.5
        self._have_pos = False
        self.pinching = False
        self.state = "idle"  # idle | pinching | dragging
        self.start_x = 0.0
        self.start_y = 0.0
        self._trail: deque[tuple[float, float, float]] = deque(maxlen=30)
        self._last_swipe_t = -1e9
        self.hand_visible = False

    # ------------------------------------------------------------ per frame
    def update(self, x: float, y: float, pinch_ratio: float, t: float) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        if not self.hand_visible:
            self.hand_visible = True
            events.append(GestureEvent("hand", {"visible": True}))

        # smoothing (exponential); first frame snaps
        a = min(1.0, max(0.05, self.cfg.smoothing))
        if not self._have_pos:
            self.x, self.y, self._have_pos = x, y, True
        else:
            self.x = self.x * (1 - a) + x * a
            self.y = self.y * (1 - a) + y * a
        self.x = min(1.0, max(0.0, self.x))
        self.y = min(1.0, max(0.0, self.y))
        events.append(GestureEvent("cursor", {"x": round(self.x, 4), "y": round(self.y, 4)}))

        # pinch with hysteresis
        if self.pinching:
            if pinch_ratio > self.cfg.pinch_release_threshold:
                self.pinching = False
        elif pinch_ratio < self.cfg.pinch_threshold:
            self.pinching = True

        events += self._pinch_state(self.pinching)
        events += self._swipe(t)
        return events

    def hand_lost(self) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        if self.state != "idle":
            self.state = "idle"
            events.append(GestureEvent("gesture", {"type": "drag_end", **self._pos()}))
        self.pinching = False
        self._trail.clear()
        if self.hand_visible:
            self.hand_visible = False
            events.append(GestureEvent("hand", {"visible": False}))
        return events

    # ------------------------------------------------------------ internals
    def _pos(self) -> dict[str, float]:
        return {"x": round(self.x, 4), "y": round(self.y, 4)}

    def _pinch_state(self, pinching: bool) -> list[GestureEvent]:
        if pinching and self.state == "idle":
            self.state = "pinching"
            self.start_x, self.start_y = self.x, self.y
            self._trail.clear()
            return [GestureEvent("gesture", {"type": "pinch_start", **self._pos()})]
        if pinching and self.state == "pinching":
            if math.hypot(self.x - self.start_x, self.y - self.start_y) > self.cfg.drag_threshold:
                self.state = "dragging"
                return [GestureEvent("gesture", {"type": "drag_start", **self._pos(),
                                                 "start_x": round(self.start_x, 4), "start_y": round(self.start_y, 4)})]
            return []
        if pinching and self.state == "dragging":
            return [GestureEvent("gesture", {"type": "drag_move", **self._pos(),
                                             "dx": round(self.x - self.start_x, 4), "dy": round(self.y - self.start_y, 4)})]
        if not pinching and self.state != "idle":
            was_dragging = self.state == "dragging"
            self.state = "idle"
            kind = "drag_end" if was_dragging else "click"
            return [GestureEvent("gesture", {"type": kind, **self._pos()})]
        return []

    def _swipe(self, t: float) -> list[GestureEvent]:
        """Open-hand fast horizontal/vertical motion = swipe (not while pinching)."""
        if self.pinching or self.state != "idle":
            self._trail.clear()
            return []
        self._trail.append((t, self.x, self.y))
        window = self.cfg.swipe_max_seconds
        while self._trail and t - self._trail[0][0] > window:
            self._trail.popleft()
        if len(self._trail) < 4 or t - self._last_swipe_t < 1.0:
            return []
        _t0, x0, y0 = self._trail[0]
        dx, dy = self.x - x0, self.y - y0
        direction = None
        if abs(dx) >= self.cfg.swipe_min_distance and abs(dy) < abs(dx) * 0.5:
            direction = "right" if dx > 0 else "left"
        elif abs(dy) >= self.cfg.swipe_min_distance and abs(dx) < abs(dy) * 0.5:
            direction = "down" if dy > 0 else "up"
        if direction is None:
            return []
        self._last_swipe_t = t
        self._trail.clear()
        return [GestureEvent("gesture", {"type": "swipe", "direction": direction, **self._pos(),
                                         "dx": round(dx, 4), "dy": round(dy, 4)})]


def pinch_ratio(landmarks: list[Any]) -> float:
    """Thumb-tip to index-tip distance relative to palm size (wrist → middle MCP)."""
    thumb, index, wrist, middle_mcp = landmarks[4], landmarks[8], landmarks[0], landmarks[9]
    pinch = math.hypot(thumb.x - index.x, thumb.y - index.y)
    palm = math.hypot(wrist.x - middle_mcp.x, wrist.y - middle_mcp.y)
    return pinch / palm if palm > 1e-6 else 1.0
