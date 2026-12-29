import math
import threading
import time

import cv2
import mediapipe as mp

from gestures.camera import CameraSystem


# MediaPipe hand landmark indices
WRIST = 0
THUMB_TIP = 4
INDEX_TIP = 8
MIDDLE_MCP = 9


class GestureController:
    """Tracks one hand with MediaPipe and emits cursor / pinch / drag events.

    Events (sent through `callback(event_type, data)` from the tracking thread):
      cursor_move  {x, y}
      pinch_start  {x, y}
      drag_start   {x, y, start_x, start_y}
      drag_move    {x, y, delta_x, delta_y}
      drag_end     {x, y}
      click        {x, y}
      hand_lost    {}

    Camera and MediaPipe are initialised on the tracking thread so the UI can
    appear immediately.
    """

    def __init__(self, screen_width, screen_height, callback, config):
        self.screen_width = screen_width
        self.screen_height = screen_height
        self.callback = callback
        self.config = config

        self.camera_config = config.get('camera', {})
        gestures_cfg = config.get('gestures', {})

        self.camera = None
        self.hands = None

        # State management / State sambhalna
        self.running = False
        self.thread = None
        self.hand_visible = False
        self.frames_without_hand = 0
        self.hand_lost_frames = 10  # ~1/3 s at 30 fps

        # Cursor state / Cursor ki halat
        self.cursor_x = screen_width // 2
        self.cursor_y = screen_height // 2

        # Pinch state machine: idle -> pinching -> dragging
        self.pinch_state = 'idle'
        self.drag_start_x = 0
        self.drag_start_y = 0
        self.drag_threshold_px = gestures_cfg.get('drag_threshold_px', 10)

        # Pinch detection is normalised by hand size (distance wrist -> middle
        # finger base), so it works the same whether the hand is near or far
        # from the camera. Hysteresis avoids flicker at the boundary.
        self.pinch_threshold = gestures_cfg.get('pinch_threshold', 0.35)
        self.pinch_release_threshold = max(
            self.pinch_threshold, gestures_cfg.get('pinch_release_threshold', 0.5)
        )
        self.is_pinching = False

        # Smoothing (0 = frozen, 1 = no smoothing)
        self.smoothing_factor = min(1.0, max(0.05, gestures_cfg.get('smoothing', 0.5)))

        # Window bounds
        self.widget_bounds = {'x': 0, 'y': 0, 'width': screen_width, 'height': screen_height}

    # ------------------------------------------------------------ public API
    def set_widget_bounds(self, x, y, width, height):
        """Set the screen area the cursor is confined to."""
        self.widget_bounds = {'x': x, 'y': y, 'width': width, 'height': height}

    def start(self):
        """Start gesture tracking thread."""
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._track_loop, daemon=True, name="GestureTracker")
        self.thread.start()

    def stop(self):
        """Stop tracking: stop the loop first, then release the camera."""
        self.running = False
        if self.thread:
            self.thread.join(timeout=3)
        if self.camera:
            self.camera.release()
        if self.hands:
            try:
                self.hands.close()
            except Exception:
                pass

    def get_cursor_position(self):
        return {'x': int(self.cursor_x), 'y': int(self.cursor_y)}

    # ------------------------------------------------------------ tracking
    def _init_devices(self):
        self.camera = CameraSystem(
            use_oakd=self.camera_config.get('use_oakd', False),
            width=self.camera_config.get('width', 640),
            height=self.camera_config.get('height', 480),
            device_id=self.camera_config.get('device_id', 0),
        )
        if not self.camera.is_open():
            print("❌ Gesture control disabled: no camera available")
            return False

        self.hands = mp.solutions.hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.5,
        )
        print("✅ Gesture tracking started")
        return True

    def _track_loop(self):
        """Main tracking loop (background thread)."""
        try:
            if not self._init_devices():
                self.running = False
                return
        except Exception as e:
            print(f"❌ Gesture control init failed: {e}")
            self.running = False
            return

        while self.running:
            frame = self.camera.get_frame()
            if frame is None:
                time.sleep(0.01)
                continue

            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frame_rgb.flags.writeable = False  # lets MediaPipe skip a copy
            results = self.hands.process(frame_rgb)

            if results.multi_hand_landmarks:
                self.frames_without_hand = 0
                self.hand_visible = True
                self._process_hand(results.multi_hand_landmarks[0], frame.shape)
            else:
                self.frames_without_hand += 1
                if self.pinch_state != 'idle':
                    self._reset_pinch_state()
                if self.hand_visible and self.frames_without_hand >= self.hand_lost_frames:
                    self.hand_visible = False
                    self.callback('hand_lost', {})

    def _process_hand(self, hand_landmarks, frame_shape):
        index_tip = hand_landmarks.landmark[INDEX_TIP]
        frame_height, frame_width = frame_shape[:2]

        cursor_x, cursor_y = self._calculate_cursor_position(
            index_tip.x * frame_width, index_tip.y * frame_height, frame_width, frame_height
        )
        self.callback('cursor_move', {'x': int(cursor_x), 'y': int(cursor_y)})

        is_pinching = self._detect_pinch(hand_landmarks)
        self._handle_pinch_state(is_pinching, cursor_x, cursor_y)

    def _calculate_cursor_position(self, index_x, index_y, frame_width, frame_height):
        """Map the fingertip to screen space (mirrored, smoothed, clamped)."""
        # Mirror horizontally once so the cursor moves like a reflection.
        normalized_x = 1.0 - (index_x / frame_width)
        normalized_y = index_y / frame_height

        b = self.widget_bounds
        screen_x = b['x'] + normalized_x * b['width']
        screen_y = b['y'] + normalized_y * b['height']

        a = self.smoothing_factor
        self.cursor_x = self.cursor_x * (1 - a) + screen_x * a
        self.cursor_y = self.cursor_y * (1 - a) + screen_y * a

        self.cursor_x = max(b['x'], min(b['x'] + b['width'] - 1, self.cursor_x))
        self.cursor_y = max(b['y'], min(b['y'] + b['height'] - 1, self.cursor_y))
        return self.cursor_x, self.cursor_y

    @staticmethod
    def pinch_ratio(hand_landmarks):
        """Thumb-tip to index-tip distance relative to palm size.

        Roughly 0 when fingers touch and ~1 when the hand is open, independent
        of how far the hand is from the camera.
        """
        lm = hand_landmarks.landmark
        thumb, index, wrist, middle_mcp = lm[THUMB_TIP], lm[INDEX_TIP], lm[WRIST], lm[MIDDLE_MCP]
        pinch_dist = math.hypot(thumb.x - index.x, thumb.y - index.y)
        palm_size = math.hypot(wrist.x - middle_mcp.x, wrist.y - middle_mcp.y)
        if palm_size < 1e-6:
            return 1.0
        return pinch_dist / palm_size

    def _detect_pinch(self, hand_landmarks):
        ratio = self.pinch_ratio(hand_landmarks)
        if self.is_pinching:
            if ratio > self.pinch_release_threshold:
                self.is_pinching = False
        elif ratio < self.pinch_threshold:
            self.is_pinching = True
        return self.is_pinching

    def _handle_pinch_state(self, is_pinching, cursor_x, cursor_y):
        """Manage pinch state transitions / Pinch state sambhalna"""
        if is_pinching and self.pinch_state == 'idle':
            self.pinch_state = 'pinching'
            self.drag_start_x = cursor_x
            self.drag_start_y = cursor_y
            self.callback('pinch_start', {'x': int(cursor_x), 'y': int(cursor_y)})

        elif is_pinching and self.pinch_state == 'pinching':
            moved = math.hypot(cursor_x - self.drag_start_x, cursor_y - self.drag_start_y)
            if moved > self.drag_threshold_px:
                self.pinch_state = 'dragging'
                self.callback('drag_start', {
                    'x': int(cursor_x), 'y': int(cursor_y),
                    'start_x': int(self.drag_start_x), 'start_y': int(self.drag_start_y),
                })

        elif is_pinching and self.pinch_state == 'dragging':
            self.callback('drag_move', {
                'x': int(cursor_x), 'y': int(cursor_y),
                'delta_x': int(cursor_x - self.drag_start_x),
                'delta_y': int(cursor_y - self.drag_start_y),
            })

        elif not is_pinching and self.pinch_state != 'idle':
            was_dragging = self.pinch_state == 'dragging'
            self.pinch_state = 'idle'
            if was_dragging:
                self.callback('drag_end', {'x': int(cursor_x), 'y': int(cursor_y)})
            else:
                self.callback('click', {'x': int(cursor_x), 'y': int(cursor_y)})

    def _reset_pinch_state(self):
        """Hand left the frame mid-gesture: end whatever was in progress."""
        if self.pinch_state != 'idle':
            self.pinch_state = 'idle'
            self.is_pinching = False
            self.callback('drag_end', {'x': int(self.cursor_x), 'y': int(self.cursor_y)})
