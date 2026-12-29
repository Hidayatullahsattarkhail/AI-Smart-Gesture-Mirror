import json
import os

from PyQt6.QtWidgets import QMainWindow, QWidget
from PyQt6.QtCore import Qt, QTimer

from ui.virtual_cursor import VirtualCursor
from ui.draggable_widget import DraggableWidget
from ui.components.clock_widget_qt import ClockWidget
from ui.components.weather_widget_qt import WeatherWidget
from ui.components.calendar_widget_qt import CalendarWidget
from ui.components.news_widget_qt import NewsWidget
from ui.components.notes_widget_qt import NotesWidget
from ui.components.motivational_widget import MotivationalWidget
from ui.components.response_widget import ResponseWidget


class UIManager(QMainWindow):
    def __init__(self, screen_width, screen_height, weather_service, news_service,
                 calendar_service, ai_assistant, gesture_controller=None):
        super().__init__()

        self.screen_width = screen_width
        self.screen_height = screen_height
        self.weather_service = weather_service
        self.news_service = news_service
        self.calendar_service = calendar_service
        self.ai_assistant = ai_assistant
        self.gesture_controller = gesture_controller

        self.positions_file = "widget_positions.json"

        self.setWindowTitle("Smart Mirror")
        self.setStyleSheet("""
            QMainWindow {
                border-image: url(assets/background.png) 0 0 0 0 stretch stretch;
            }
        """)

        self.central_widget = QWidget()
        self.central_widget.setStyleSheet("background-color: transparent;")
        self.setCentralWidget(self.central_widget)

        # Draggable widgets, keyed by name
        self.widgets = {}
        self.dragged_widget = None
        self._create_widgets()
        self._load_widget_positions()

        # The cursor is created last and raised so it paints above every widget.
        self.cursor = VirtualCursor(self.central_widget)
        self.cursor.raise_()

        # Periodic data refresh (services fetch in the background)
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.refresh_widgets)
        self.update_timer.start(300000)  # 5 minutes

        # Auto-hide the cursor when the hand has not moved for a while
        self.cursor_idle_timer = QTimer(self)
        self.cursor_idle_timer.setSingleShot(True)
        self.cursor_idle_timer.timeout.connect(self.cursor.hide_cursor)

    # ------------------------------------------------------------ widgets
    def _add_widget(self, name, widget, x, y):
        widget.set_position(x, y)
        widget.position_changed.connect(lambda wx, wy, n=name: self._save_widget_position(n, wx, wy))
        self.widgets[name] = widget
        widget.show()

    def _create_widgets(self):
        center_x = self.screen_width // 2
        center_y = self.screen_height // 2

        self._add_widget('clock', ClockWidget(self.central_widget), center_x - 150, center_y - 400)
        self._add_widget('weather', WeatherWidget(self.weather_service, self.central_widget),
                         center_x - 150, center_y - 200)
        self._add_widget('calendar', CalendarWidget(self.calendar_service, self.central_widget),
                         center_x - 150, center_y)
        self._add_widget('news', NewsWidget(self.news_service, self.central_widget), 20, 20)
        self._add_widget('notes', NotesWidget(self.central_widget), center_x - 175, center_y + 220)

        # Fixed (non-draggable) elements
        motivational = MotivationalWidget(self.central_widget)
        motivational.move(center_x - 200, 100)
        motivational.show()

        # Assistant response banner: full width at the bottom, not draggable.
        self.response_widget = ResponseWidget(self.central_widget)
        self.response_widget.setGeometry(0, self.screen_height - 180, self.screen_width, 150)

    def show_response(self, user_text, mirror_text):
        self.response_widget.show_response(user_text, mirror_text)

    def add_note(self, text):
        if 'notes' in self.widgets:
            self.widgets['notes'].add_note(text)

    def get_notes(self):
        if 'notes' in self.widgets:
            return self.widgets['notes'].get_notes()
        return "No notes available."

    def focus_widget(self, name):
        """Bring a widget to the front (used by voice commands)."""
        widget = self.widgets.get(name)
        if widget:
            widget.raise_()
            self.cursor.raise_()

    # ------------------------------------------------------------ persistence
    def _save_widget_position(self, widget_name, x, y):
        positions = {}
        if os.path.exists(self.positions_file):
            try:
                with open(self.positions_file, 'r') as f:
                    positions = json.load(f)
            except Exception:
                positions = {}
        positions[widget_name] = {'x': int(x), 'y': int(y)}
        try:
            with open(self.positions_file, 'w') as f:
                json.dump(positions, f)
        except Exception as e:
            print(f"Error saving widget positions: {e}")

    def _load_widget_positions(self):
        if not os.path.exists(self.positions_file):
            return
        try:
            with open(self.positions_file, 'r') as f:
                positions = json.load(f)
        except Exception as e:
            print(f"Error loading widget positions: {e}")
            return

        for widget_name, pos in positions.items():
            widget = self.widgets.get(widget_name)
            if not widget:
                continue
            # Clamp so a widget saved on a bigger screen is never placed off-screen.
            x = max(0, min(int(pos.get('x', 0)), self.screen_width - widget.width()))
            y = max(0, min(int(pos.get('y', 0)), self.screen_height - widget.height()))
            widget.set_position(x, y)

    # ------------------------------------------------------------ hit testing
    def widget_at(self, x, y):
        """Top-most visible draggable widget under (x, y), honouring z-order."""
        child = self.central_widget.childAt(int(x), int(y))
        while child is not None and child is not self.central_widget:
            if isinstance(child, DraggableWidget) and child in self.widgets.values():
                return child
            child = child.parentWidget()
        return None

    # ------------------------------------------------------------ gesture events
    def update_cursor_position(self, x, y):
        self.cursor.set_position(x, y)
        self.cursor.show_cursor()
        self.cursor_idle_timer.start(3000)

    def handle_hand_lost(self):
        self.cursor.hide_cursor()
        self._finish_gesture()

    def handle_pinch_start(self, x, y):
        self.cursor.set_pinching(True)
        self._finish_drag()  # never carry a stale target into a new pinch
        widget = self.widget_at(x, y)
        if widget:
            self.dragged_widget = widget
            widget.raise_()
            self.cursor.raise_()
            widget.start_drag(x, y)

    def handle_drag_start(self, x, y, start_x, start_y):
        if self.dragged_widget and not self.dragged_widget.is_dragging:
            self.dragged_widget.start_drag(start_x, start_y)

    def handle_drag_move(self, x, y, delta_x, delta_y):
        if self.dragged_widget:
            self.dragged_widget.update_drag(x, y)

    def handle_drag_end(self, x, y):
        self._finish_gesture()

    def handle_click(self, x, y):
        """Pinch released without moving: treat as a click and reset drag state."""
        self._finish_gesture()
        widget = self.widget_at(x, y)
        if isinstance(widget, NotesWidget):
            widget.notes_text.setFocus()

    def _finish_drag(self):
        if self.dragged_widget:
            self.dragged_widget.end_drag()
            self.dragged_widget = None

    def _finish_gesture(self):
        self.cursor.set_pinching(False)
        self._finish_drag()

    # ------------------------------------------------------------ misc
    def refresh_widgets(self):
        """Ask every data widget to refresh (non-blocking)."""
        if 'weather' in self.widgets:
            self.widgets['weather'].update_weather()
        if 'calendar' in self.widgets:
            self.widgets['calendar'].update_events()
        if 'news' in self.widgets:
            self.widgets['news'].fetch_news()

    def set_gesture_controller(self, gesture_controller):
        self.gesture_controller = gesture_controller
        if gesture_controller:
            gesture_controller.set_widget_bounds(0, 0, self.screen_width, self.screen_height)

    def show_fullscreen(self):
        self.showFullScreen()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() == Qt.Key.Key_F11:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()
        super().keyPressEvent(event)
