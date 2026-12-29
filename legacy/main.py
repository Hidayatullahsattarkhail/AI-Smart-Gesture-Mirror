import json
import os
import signal
import sys

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QObject, pyqtSignal

from modules.ui_manager import UIManager
from modules.gesture_controller import GestureController
from modules.voice_controller import VoiceController
from modules.weather_service import WeatherService
from modules.news_service import NewsService
from modules.calendar_service import CalendarService
from modules.ai_assistant import AIAssistant
from modules.command_processor import CommandProcessor


CONFIG_FILE = 'config.json'
EXAMPLE_CONFIG_FILE = 'config.example.json'


def load_config():
    """Load config.json; fall back to config.example.json with a warning."""
    for path, is_example in ((CONFIG_FILE, False), (EXAMPLE_CONFIG_FILE, True)):
        if not os.path.exists(path):
            continue
        try:
            with open(path, 'r', encoding='utf-8') as f:
                config = json.load(f)
        except json.JSONDecodeError as e:
            print(f"Error: {path} is not valid JSON: {e}")
            sys.exit(1)
        if is_example:
            print(f"⚠️ {CONFIG_FILE} not found. Using {EXAMPLE_CONFIG_FILE} defaults.")
            print(f"   Copy it to {CONFIG_FILE} and add your API keys to enable weather, news and AI.")
        return config

    print(f"Error: neither {CONFIG_FILE} nor {EXAMPLE_CONFIG_FILE} found!")
    sys.exit(1)


class SmartMirror(QObject):
    # Cross-thread bridges: emitted from worker threads, handled on the UI thread.
    gesture_signal = pyqtSignal(str, object)
    voice_signal = pyqtSignal(str, object)

    def __init__(self):
        super().__init__()

        # Work from the project folder so relative config/asset paths resolve
        # no matter where the script was launched from.
        os.chdir(os.path.dirname(os.path.abspath(__file__)))
        self.config = load_config()

        self.app = QApplication(sys.argv)
        self.app.setApplicationName("Smart Mirror")

        self.gesture_signal.connect(self.on_gesture_event)
        self.voice_signal.connect(self.on_voice_event)

        screen = self.app.primaryScreen().geometry()
        self.screen_width = screen.width()
        self.screen_height = screen.height()

        # Services (all network work happens on background threads)
        print("Initializing services...")
        self.weather_service = WeatherService(self.config)
        self.news_service = NewsService(self.config)
        self.calendar_service = CalendarService(self.config)
        self.ai_assistant = AIAssistant(self.config)

        self.command_processor = CommandProcessor(
            self.config, self.ai_assistant, self.weather_service, self.calendar_service
        )
        self.command_processor.response_signal.connect(self.on_command_response)
        self.command_processor.action_signal.connect(self.on_command_action)

        # Controllers are created cheaply here; cameras/models load when started.
        self.gestures_enabled = self.config.get('gestures', {}).get('enabled', True)
        self.voice_enabled = self.config.get('voice', {}).get('enabled', True)

        self.gesture_controller = GestureController(
            self.screen_width, self.screen_height, self.gesture_signal.emit, self.config
        )
        self.voice_controller = VoiceController(self.voice_signal.emit, self.config)

        print("Initializing UI...")
        self.ui_manager = UIManager(
            self.screen_width, self.screen_height,
            self.weather_service, self.news_service, self.calendar_service,
            self.ai_assistant, self.gesture_controller,
        )
        self.ui_manager.set_gesture_controller(self.gesture_controller)

        # Show the window first, then start the heavy background threads so the
        # user never stares at a blank screen while models load.
        if self.config.get('app', {}).get('fullscreen', True):
            self.ui_manager.show_fullscreen()
        else:
            self.ui_manager.show()

        if self.gestures_enabled:
            print("Starting gesture control...")
            self.gesture_controller.start()
        else:
            print("Gesture control disabled in config.")

        if self.voice_enabled:
            print("Starting voice control...")
            self.voice_controller.start()
        else:
            print("Voice control disabled in config.")

        print("Smart Mirror initialized successfully!")
        print("Press F11 to toggle fullscreen, ESC to exit")

    # ------------------------------------------------------------ gesture events
    def on_gesture_event(self, event_type, data):
        ui = self.ui_manager
        if event_type == 'cursor_move':
            ui.update_cursor_position(data['x'], data['y'])
        elif event_type == 'pinch_start':
            ui.handle_pinch_start(data['x'], data['y'])
        elif event_type == 'drag_start':
            ui.handle_drag_start(data['x'], data['y'], data['start_x'], data['start_y'])
        elif event_type == 'drag_move':
            ui.handle_drag_move(data['x'], data['y'], data['delta_x'], data['delta_y'])
        elif event_type == 'drag_end':
            ui.handle_drag_end(data['x'], data['y'])
        elif event_type == 'click':
            ui.handle_click(data['x'], data['y'])
        elif event_type == 'hand_lost':
            ui.handle_hand_lost()

    # ------------------------------------------------------------ voice events
    def on_voice_event(self, event_type, data):
        if event_type == 'voice_command':
            text = data.get('text', '')
            if text:
                print(f"Processing command: {text}")
                self.command_processor.process(text)  # non-blocking

    def on_command_response(self, user_text, display_text, speech_text):
        self.ui_manager.show_response(user_text, display_text)
        self.voice_controller.speak(speech_text)

    def on_command_action(self, action, data):
        ui = self.ui_manager
        if action == 'show_weather':
            ui.focus_widget('weather')
            ui.refresh_widgets()
        elif action == 'show_clock':
            ui.focus_widget('clock')
        elif action == 'show_calendar':
            ui.focus_widget('calendar')
        elif action == 'show_news':
            ui.focus_widget('news')
            ui.refresh_widgets()
        elif action == 'add_note':
            ui.add_note(data)
            ui.focus_widget('notes')
        elif action == 'read_notes':
            ui.focus_widget('notes')
            notes = ui.get_notes().strip()
            if notes:
                ui.show_response("read my notes", notes[:200])
                self.voice_controller.speak(f"Here are your notes: {notes}")
            else:
                ui.show_response("read my notes", "No notes yet")
                self.voice_controller.speak("You don't have any notes yet.")

    # ------------------------------------------------------------ lifecycle
    def run(self):
        # Let Ctrl+C in the terminal terminate the Qt event loop.
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        try:
            return self.app.exec()
        finally:
            self.cleanup()

    def cleanup(self):
        print("Shutting down...")
        self.gesture_controller.stop()
        self.voice_controller.stop()
        self.command_processor.stop()
        print("Cleanup complete")


if __name__ == "__main__":
    try:
        mirror = SmartMirror()
        sys.exit(mirror.run())
    except SystemExit:
        raise
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
