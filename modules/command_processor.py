import datetime
import queue
import re
import threading
import webbrowser

from PyQt6.QtCore import QObject, pyqtSignal


def _has_word(text, *words):
    """True if any of `words` appears as a whole word/phrase in `text`.

    Uses word boundaries so 'hi' does not match 'this' and 'day' does not
    match 'today'.
    """
    pattern = r'\b(?:' + '|'.join(re.escape(w) for w in words) + r')\b'
    return re.search(pattern, text) is not None


class CommandProcessor(QObject):
    """Turns recognised speech into a response and UI actions.

    process() is non-blocking: it queues the text and a single worker thread
    handles commands one at a time. Network calls (weather, AI) therefore never
    run on the Qt UI thread. Results come back through Qt signals, which are
    delivered on the UI thread automatically.
    """

    # (user text, display text, speech text)
    response_signal = pyqtSignal(str, str, str)
    # (action name, data)
    action_signal = pyqtSignal(str, object)

    SCREEN_CONTEXT = (
        "The mirror screen currently shows: a large digital clock with the time and date, "
        "a weather widget with the local temperature and conditions, a news widget with "
        "today's headlines, an upcoming-events calendar, a notes pad, and a response banner "
        "at the bottom for assistant replies."
    )

    def __init__(self, config, ai_assistant=None, weather_service=None, calendar_service=None):
        super().__init__()
        self.config = config
        self.ai_assistant = ai_assistant
        self.weather_service = weather_service
        self.calendar_service = calendar_service

        self._queue = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True, name="CommandWorker")
        self._worker.start()

    # ------------------------------------------------------------ public API
    def process(self, text):
        """Queue a command for processing (returns immediately)."""
        if text and text.strip():
            self._queue.put(text)

    def stop(self):
        self._queue.put(None)

    # ------------------------------------------------------------ worker
    def _worker_loop(self):
        while True:
            text = self._queue.get()
            if text is None:
                break
            try:
                self._handle(text)
            except Exception as e:
                print(f"Command processing error: {e}")
                self._respond(text, "Sorry, something went wrong.", "Error")

    def _handle(self, raw_text):
        """Determine intent and respond. Runs on the worker thread."""
        text = raw_text.lower().strip()
        print(f"DEBUG: Processing '{text}'")
        words = text.split()

        # 1. Notes: write / add / take note <content>  (checked first so the
        #    note content can contain any other keyword)
        for trigger in ('write a note', 'write note', 'add a note', 'add note',
                        'take a note', 'take note', 'make a note', 'note that', 'note'):
            if trigger in text and (trigger != 'note' or text.startswith('note')):
                note_content = text.split(trigger, 1)[1].strip(' :,-')
                if note_content:
                    self.action_signal.emit('add_note', note_content)
                    self._respond(text, "Note saved.", "Note Saved")
                else:
                    self._respond(text, "What should I write?", "Empty Note")
                return

        if _has_word(text, 'notes', 'my notes') and _has_word(text, 'show', 'read', 'what', 'open'):
            self.action_signal.emit('read_notes', None)
            return

        # 2. Weather (before date, because 'today' often appears in weather questions)
        if _has_word(text, 'weather', 'temperature', 'forecast', 'raining', 'rain', 'sunny'):
            self.action_signal.emit('show_weather', None)
            self._respond_weather(text)
            return

        # 3. Time
        if _has_word(text, 'time', 'clock', "o'clock"):
            now = datetime.datetime.now().strftime("%I:%M %p").lstrip('0')
            self._respond(text, f"It is {now}.", f"Time: {now}")
            self.action_signal.emit('show_clock', None)
            return

        # 4. Date
        if _has_word(text, 'date', 'day', 'today', 'month', 'year'):
            now = datetime.datetime.now().strftime("%A, %B %d, %Y")
            self._respond(text, f"Today is {now}.", f"Date: {now}")
            self.action_signal.emit('show_calendar', None)
            return

        # 5. Calendar / events
        if _has_word(text, 'calendar', 'events', 'event', 'schedule', 'meeting', 'meetings', 'agenda'):
            self.action_signal.emit('show_calendar', None)
            self._respond_calendar(text)
            return

        # 6. News
        if _has_word(text, 'news', 'headlines', 'headline'):
            self.action_signal.emit('show_news', None)
            self._respond(text, "Here is the latest news.", "Showing News")
            return

        # 7. Websites
        if _has_word(text, 'open', 'launch', 'go to'):
            if _has_word(text, 'youtube'):
                self._open_website("https://youtube.com")
                self._respond(text, "Opening YouTube.", "Opening YouTube...")
                return
            if _has_word(text, 'google'):
                self._open_website("https://google.com")
                self._respond(text, "Opening Google.", "Opening Google...")
                return

        # 8. Smart home (mock)
        if _has_word(text, 'light', 'lights', 'lamp'):
            if _has_word(text, 'off'):
                self._respond(text, "Turning off the lights.", "Lights: OFF")
            elif _has_word(text, 'on'):
                self._respond(text, "Turning on the lights.", "Lights: ON")
            else:
                self._respond(text, "Do you want the lights on or off?", "Lights: ?")
            return

        # 9. What is on screen
        if _has_word(text, 'screen', 'display', 'showing', 'see'):
            if self.ai_assistant and self.ai_assistant.available:
                response = self.ai_assistant.process_query(text, extra_context=self.SCREEN_CONTEXT)
                self._respond(text, response, response)
            else:
                self._respond(text, self.SCREEN_CONTEXT, "Clock, Weather, News, Calendar, Notes")
            return

        # 10. Greetings (only when the utterance is basically just a greeting)
        if len(words) <= 4 and _has_word(text, 'hello', 'hi', 'hey', 'good morning',
                                         'good afternoon', 'good evening', 'greetings'):
            self._respond(text, "Hello! How can I help you?", "Hello!")
            return

        # 11. Help
        if _has_word(text, 'help', 'what can you do', 'commands'):
            self._respond(
                text,
                "You can ask me about the time, the date, the weather, the news, your calendar, "
                "or tell me to add a note. Anything else, I will ask the assistant.",
                "Try: time, date, weather, news, calendar, add note ...",
            )
            return

        # 12. AI fallback
        if self.ai_assistant and self.ai_assistant.available:
            response = self.ai_assistant.process_query(text)
            self._respond(text, response, response)
        else:
            self._respond(text, "I'm not sure how to help with that yet.", "Unknown Command")

    # ------------------------------------------------------------ helpers
    def _respond_weather(self, text):
        if not self.weather_service:
            self._respond(text, "Weather is not configured.", "Weather unavailable")
            return
        # Blocking fetch is fine here: we're on the worker thread.
        data = self.weather_service.fetch_now()
        temp = data.get('temp', '--')
        condition = data.get('condition', 'Unknown')
        city = data.get('city', 'your location')
        unit = data.get('unit', '°')
        if temp != '--':
            unit_word = "degrees"
            self._respond(
                text,
                f"It is {temp} {unit_word} in {city} with {condition.lower()}.",
                f"{city}: {temp}{unit}, {condition}",
            )
        else:
            self._respond(text, f"Weather information is currently unavailable. {condition}.",
                          f"Weather: {condition}")

    def _respond_calendar(self, text):
        if not self.calendar_service:
            self._respond(text, "Calendar is not configured.", "Calendar unavailable")
            return
        events = self.calendar_service.get_events()
        if not events:
            self._respond(text, "You have no upcoming events.", "No upcoming events")
            return
        spoken = ", ".join(f"{e['title']} at {e['time']}" for e in events)
        shown = " | ".join(f"{e['time']} {e['title']}" for e in events)
        self._respond(text, f"You have {len(events)} upcoming events: {spoken}.", shown)

    def _respond(self, user_text, speech_text, display_text):
        """Send response to UI (display text) and TTS (speech text)."""
        self.response_signal.emit(user_text, display_text, speech_text)

    def _open_website(self, url):
        try:
            webbrowser.open(url)
        except Exception as e:
            print(f"Error opening website: {e}")
