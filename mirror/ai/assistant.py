"""The assistant: answers questions, performs actions, and falls back to an LLM.

Flow for every utterance (voice, companion or typed):
  transcript → language detection → local intent → built-in answer
                                   ↘ no intent  → LLM with live context + memory
Replies are published as ``assistant.reply`` and the matching UI actions as
``ui.command``. The voice layer speaks ``Reply.text`` in ``Reply.lang``.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from mirror.ai.intents import Intent, detect_language, match_intent
from mirror.ai.memory import MemoryExtractor
from mirror.ai.providers import LLMProvider, make_provider
from mirror.ai.timeparse import parse_clock_time, parse_days, parse_duration
from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import GUEST_USER_ID, Store

if TYPE_CHECKING:
    from mirror.fitness.coach import FitnessService
    from mirror.services import AlarmService, CalendarService, MusicService, NewsService, NotesService, WeatherService

log = logging.getLogger(__name__)

UR_WEEKDAYS = ["پیر", "منگل", "بدھ", "جمعرات", "جمعہ", "ہفتہ", "اتوار"]
UR_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
UR_CONDITIONS = {
    "Clear": "صاف", "Clouds": "ابر آلود", "Rain": "بارش", "Drizzle": "ہلکی بارش", "Thunderstorm": "آندھی طوفان",
    "Snow": "برفباری", "Mist": "دھند", "Fog": "دھند", "Haze": "دھند", "Smoke": "دھواں", "Dust": "گرد و غبار",
}


SENTENCE_END = re.compile(r"(?<=[.!?۔؟])\s+")


@dataclass
class Reply:
    text: str                     # what is spoken
    display: str                  # short form for the screen
    lang: str = "en"
    user_text: str = ""
    actions: list[dict[str, Any]] = field(default_factory=list)
    source: str = "builtin"       # builtin | llm | none
    streamed: bool = False        # sentences were already handed to on_sentence while generating

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Assistant:
    def __init__(self, settings: Settings, bus: EventBus, store: Store, *,
                 weather: WeatherService | None = None, news: NewsService | None = None,
                 calendar: CalendarService | None = None, notes: NotesService | None = None,
                 music: MusicService | None = None, alarms: AlarmService | None = None,
                 fitness: FitnessService | None = None) -> None:
        self.settings = settings
        self.bus = bus
        self.store = store
        self.weather = weather
        self.news = news
        self.calendar = calendar
        self.notes = notes
        self.music = music
        self.alarms = alarms
        self.fitness = fitness
        # Set by the engine when a camera is running: returns the latest frame as JPEG bytes (or None).
        self.frame_provider: Callable[[], bytes | None] | None = None
        self.provider: LLMProvider | None = make_provider(settings.ai)
        self.memory = MemoryExtractor(self.provider, store)
        self.persona = settings.ai.persona_name
        self.current_user_id = GUEST_USER_ID
        self.current_user_name: str | None = None
        self._background: set[asyncio.Task[Any]] = set()

    @property
    def llm_available(self) -> bool:
        return bool(self.provider and self.provider.available)

    # ----------------------------------------------------------------- main
    async def handle(self, text: str, *, lang: str | None = None, user_id: int | None = None,
                     source: str = "voice", on_sentence: Callable[[str, str], None] | None = None) -> Reply:
        """Answer ``text``. With ``on_sentence``, LLM replies are streamed: each finished sentence is
        passed to the callback (with the language) while the rest is still being generated."""
        text = text.strip()
        user_id = self.current_user_id if user_id is None else user_id
        spoken_lang = lang or detect_language(text)
        reply_lang = self.settings.app.language if self.settings.app.language != "auto" else spoken_lang

        self.bus.publish("voice.transcript", {"text": text, "lang": spoken_lang, "final": True, "source": source})
        self.bus.publish("voice.state", {"state": "thinking", "lang": spoken_lang}, retain=True)

        try:
            intent = match_intent(text)
            if intent and intent.name == "look":
                reply = await self._look(text, reply_lang)
            elif intent:
                reply = self._builtin(intent, text, reply_lang, user_id)
            else:
                reply = await self._llm(text, spoken_lang, reply_lang, user_id, on_sentence=on_sentence)
        except Exception as e:
            log.exception("Assistant failed")
            reply = Reply(self._t(reply_lang, "error"), "Error", reply_lang, source="none")
            log.debug("error detail: %s", e)

        reply.user_text = text
        reply.lang = reply.lang or reply_lang

        self.store.add_message(user_id, "user", text, spoken_lang)
        self.store.add_message(user_id, "assistant", reply.text, reply.lang)

        for action in reply.actions:
            self.bus.publish("ui.command", action)
        self.bus.publish("assistant.reply", {"user_text": text, "text": reply.text, "display": reply.display,
                                             "lang": reply.lang, "source": reply.source})
        self.bus.publish("voice.state", {"state": "idle", "lang": reply.lang}, retain=True)

        if self.memory.should_consider(user_id, text, reply.source):
            task = asyncio.create_task(self.memory.extract(user_id, text, reply.text))
            self._background.add(task)
            task.add_done_callback(self._background.discard)
        return reply

    # -------------------------------------------------------------- builtin
    def _builtin(self, intent: Intent, text: str, lang: str, user_id: int) -> Reply:
        name = intent.name
        now = datetime.now()

        if name == "look":
            return Reply("", "", lang, source="llm")  # placeholder, replaced in handle() by the async path
        if name.startswith("workout_"):
            return self._fitness(intent, lang, user_id)
        if name.startswith("music_"):
            return self._music(intent, lang)
        if name in ("alarm_set", "alarm_list", "alarm_cancel", "timer_set", "timer_cancel", "timer_status", "snooze"):
            return self._alarm(intent, text, lang, user_id)

        if name == "time":
            if lang == "ur":
                t = now.strftime("%I:%M").lstrip("0")
                return Reply(f"ابھی {t} بجے ہیں۔", f"⏰ {now.strftime('%H:%M')}", lang,
                             actions=[{"action": "focus_widget", "widget": "clock"}])
            t = now.strftime("%I:%M %p").lstrip("0")
            return Reply(f"It is {t}.", f"Time: {t}", lang, actions=[{"action": "focus_widget", "widget": "clock"}])

        if name == "date":
            if lang == "ur":
                s = f"{UR_WEEKDAYS[now.weekday()]}، {now.day} {UR_MONTHS[now.month - 1]} {now.year}"
                return Reply(f"آج {s} ہے۔", s, lang, actions=[{"action": "focus_widget", "widget": "clock"}])
            s = now.strftime("%A, %B %d, %Y").replace(" 0", " ")
            return Reply(f"Today is {s}.", s, lang, actions=[{"action": "focus_widget", "widget": "clock"}])

        if name == "weather":
            return self._weather_reply(lang)

        if name == "news":
            heads = self.news.headlines(3) if self.news else []
            focus = [{"action": "focus_widget", "widget": "news"}]
            if not heads:
                return Reply(self._t(lang, "no_news"), "No news", lang, actions=focus)
            joined = ". ".join(heads)
            if lang == "ur":
                return Reply(f"آج کی اہم خبریں: {joined}", heads[0], lang, actions=focus)
            return Reply(f"Here are today's top headlines. {joined}.", heads[0], lang, actions=focus)

        if name == "calendar":
            events = self.calendar.upcoming(user_id) if self.calendar else []
            focus = [{"action": "focus_widget", "widget": "calendar"}]
            if not events:
                return Reply(self._t(lang, "no_events"), "No upcoming events", lang, actions=focus)
            if lang == "ur":
                spoken = "، ".join(f"{e['title']} {e['when']} بجے" for e in events)
                return Reply(f"آپ کے {len(events)} آنے والے ایونٹس ہیں: {spoken}۔",
                             " · ".join(f"{e['when']} {e['title']}" for e in events), lang, actions=focus)
            spoken = ", ".join(f"{e['title']} at {e['when']}" for e in events)
            return Reply(f"You have {len(events)} upcoming event{'s' if len(events) != 1 else ''}: {spoken}.",
                         " · ".join(f"{e['when']} {e['title']}" for e in events), lang, actions=focus)

        if name == "note_add":
            content = intent.slots.get("text", "").strip()
            focus = [{"action": "focus_widget", "widget": "notes"}]
            if not content:
                return Reply(self._t(lang, "note_empty"), "Note?", lang, actions=focus)
            if self.notes:
                self.notes.add(content, user_id)
            return Reply(self._t(lang, "note_saved"), f"📝 {content}", lang, actions=focus)

        if name == "notes_read":
            items = self.notes.summary(user_id) if self.notes else []
            focus = [{"action": "focus_widget", "widget": "notes"}]
            if not items:
                return Reply(self._t(lang, "no_notes"), "No notes", lang, actions=focus)
            joined = "، ".join(items) if lang == "ur" else ", ".join(items)
            prefix = "آپ کے نوٹس یہ ہیں: " if lang == "ur" else "Here are your notes: "
            return Reply(prefix + joined + ("۔" if lang == "ur" else "."), " · ".join(items), lang, actions=focus)

        if name in ("show_widget", "hide_widget"):
            widget = intent.slots["widget"]
            verb_en = "Showing" if name == "show_widget" else "Hiding"
            verb_ur = "دکھا رہا ہوں" if name == "show_widget" else "چھپا رہا ہوں"
            txt = f"{widget} {verb_ur}۔" if lang == "ur" else f"{verb_en} {widget}."
            return Reply(txt, f"{verb_en} {widget}", lang, actions=[{"action": name, "widget": widget}])

        if name == "set_theme":
            theme = intent.slots["theme"]
            txt = f"تھیم {theme} کر دیا۔" if lang == "ur" else f"Theme set to {theme}."
            return Reply(txt, f"Theme: {theme}", lang, actions=[{"action": "set_theme", "theme": theme}])

        if name == "lights":
            state = intent.slots.get("state")
            if not state:
                return Reply(self._t(lang, "lights_which"), "Lights?", lang)
            if lang == "ur":
                return Reply("لائٹس آن کر رہا ہوں۔" if state == "on" else "لائٹس بند کر رہا ہوں۔",
                             f"Lights: {state.upper()}", lang)
            return Reply(f"Turning the lights {state}. (Smart-home control is not connected yet.)",
                         f"Lights: {state.upper()}", lang)

        if name == "screen":
            return Reply(self._t(lang, "screen"), "Clock · Weather · News · Calendar · Notes", lang)

        if name == "help":
            return Reply(self._t(lang, "help"), "Try: time · date · weather · news · calendar · add note", lang)

        if name == "thanks":
            return Reply(self._t(lang, "thanks"), "🙂", lang)

        if name == "greeting":
            who = f" {self.current_user_name}" if self.current_user_name else ""
            if lang == "ur":
                return Reply(f"وعلیکم السلام{who}! میں آپ کی کیا مدد کر سکتا ہوں؟", "السلام علیکم", lang)
            return Reply(f"Hello{who}! How can I help you?", "Hello!", lang)

        if name == "stop":
            if self.alarms and self.alarms.ringing:
                self.alarms.dismiss()
                return Reply("", "", lang, actions=[{"action": "stop_speaking"}])
            if self.music and self.music.is_playing:
                self.music.pause()
                return Reply("", "⏸", lang, actions=[{"action": "stop_speaking"}])
            return Reply("", "", lang, actions=[{"action": "stop_speaking"}])

        return Reply(self._t(lang, "unknown"), "Unknown", lang, source="none")

    def _weather_reply(self, lang: str) -> Reply:
        focus = [{"action": "focus_widget", "widget": "weather"}]
        data = self.weather.current() if self.weather else None
        if not data or data.get("temp") is None:
            err = (data or {}).get("error") or ""
            if lang == "ur":
                return Reply("موسم کی معلومات ابھی دستیاب نہیں ہیں۔", "موسم کی معلومات دستیاب نہیں", lang, actions=focus)
            return Reply(f"Weather information is not available right now. {err}", f"Weather: {err}", lang, actions=focus)
        temp, city = data["temp"], data["city"]
        cond = data.get("description") or data.get("condition") or ""
        if lang == "ur":
            cond_ur = UR_CONDITIONS.get(data.get("condition", ""), cond)
            return Reply(f"{city} میں درجہ حرارت {temp} ڈگری ہے اور موسم {cond_ur} ہے۔",
                         f"{city}: {temp}{data['unit']}, {cond}", lang, actions=focus)
        feels = data.get("feels_like")
        extra = f" It feels like {feels}." if feels is not None and abs(feels - temp) >= 3 else ""
        return Reply(f"It is {temp} degrees in {city} with {cond.lower()}.{extra}",
                     f"{city}: {temp}{data['unit']}, {cond}", lang, actions=focus)

    # ------------------------------------------------------------- vision
    async def _look(self, text: str, lang: str) -> Reply:
        ur = lang == "ur"
        if self.frame_provider is None:
            return Reply("میرا کیمرہ بند ہے، اس لیے میں آپ کو دیکھ نہیں سکتا۔" if ur else
                         "My camera is off, so I can't see you right now.", "📷 off", lang)
        if not self.llm_available:
            return Reply("آپ کو دیکھنے کے لیے مجھے AI سروس چاہیے۔ config میں API key شامل کریں۔" if ur else
                         "I need an AI provider to look at you. Add an API key in config.json.", "AI off", lang)
        frame = await asyncio.to_thread(self.frame_provider)
        if not frame:
            return Reply("مجھے ابھی کیمرے سے تصویر نہیں مل رہی۔" if ur else "I can't get a picture from the camera right now.",
                         "📷 ?", lang)
        system = (f"You are {self.persona}, a kind, honest smart mirror. The image is the person standing in front of you, "
                  "seen through the mirror's camera (it may be mirrored). Comment warmly and specifically on their outfit, "
                  "colours, hair and overall look, and read their mood from their expression. One or two short sentences, "
                  "spoken aloud. No lists, no markdown. If you cannot see a person, say so.")
        system += " Reply in Urdu (Urdu script)." if ur else " Reply in English."
        prompt = text or ("How do I look?" if not ur else "میں کیسا لگ رہا ہوں؟")
        try:
            answer = await asyncio.to_thread(self.provider.complete_with_image, prompt, system, frame)  # type: ignore[union-attr]
        except NotImplementedError:
            return Reply("یہ AI ماڈل تصویریں نہیں دیکھ سکتا۔" if ur else "This AI provider can't look at images.", "👁 ✕", lang)
        except Exception as e:
            log.warning("vision LLM failed: %s", e)
            return Reply(self._t(lang, "llm_error"), "AI unavailable", lang, source="none")
        answer = answer.strip() or self._t(lang, "unknown")
        return Reply(answer, answer, lang, source="llm")

    # ------------------------------------------------------------------ LLM
    async def _llm(self, text: str, spoken_lang: str, reply_lang: str, user_id: int,
                   on_sentence: Callable[[str, str], None] | None = None) -> Reply:
        if not self.llm_available:
            return Reply(self._t(reply_lang, "unknown"), "Unknown command", reply_lang, source="none")

        system = self._system_prompt(reply_lang, spoken_lang, user_id)
        history = [{"role": m["role"], "content": m["text"]} for m in self.store.recent_messages(user_id, 10)
                   if m["role"] in ("user", "assistant")]
        messages = [*history, {"role": "user", "content": text}]
        expected_lang = reply_lang if self.settings.app.language != "auto" else spoken_lang
        try:
            if on_sentence is not None:
                answer, streamed = await asyncio.to_thread(self._stream_sentences, messages, system, expected_lang,
                                                           on_sentence)
            else:
                answer, streamed = await asyncio.to_thread(self.provider.complete, messages, system), False  # type: ignore[union-attr]
        except Exception as e:
            log.warning("LLM call failed: %s", e)
            return Reply(self._t(reply_lang, "llm_error"), "AI unavailable", reply_lang, source="none")
        answer = answer.strip() or self._t(reply_lang, "unknown")
        lang = detect_language(answer) if reply_lang == "ur" or self.settings.app.language == "auto" else reply_lang
        return Reply(answer, answer, lang, source="llm", streamed=streamed)

    def _stream_sentences(self, messages: list[dict[str, str]], system: str, lang_hint: str,
                          on_sentence: Callable[[str, str], None]) -> tuple[str, bool]:
        """Consume the provider's stream, emitting complete sentences as they close. Runs in a thread."""
        buffer = ""
        full = ""
        delivered = 0
        last_partial = 0.0
        import time as _time
        for piece in self.provider.stream(messages, system):  # type: ignore[union-attr]
            buffer += piece
            full += piece
            parts = SENTENCE_END.split(buffer)
            if len(parts) > 1:
                for sentence in parts[:-1]:
                    sentence = sentence.strip()
                    if sentence:
                        on_sentence(sentence, detect_language(sentence) if lang_hint == "ur" or
                                    self.settings.app.language == "auto" else lang_hint)
                        delivered += 1
                buffer = parts[-1]
            now = _time.monotonic()
            if now - last_partial > 0.25:
                last_partial = now
                self.bus.publish("assistant.partial", {"text": full})
        tail = buffer.strip()
        if tail:
            on_sentence(tail, detect_language(tail) if lang_hint == "ur" or self.settings.app.language == "auto"
                        else lang_hint)
            delivered += 1
        return full, delivered > 0

    def _system_prompt(self, reply_lang: str, spoken_lang: str, user_id: int) -> str:
        now = datetime.now().strftime("%A %d %B %Y, %H:%M")
        parts = [
            f"You are {self.persona}, the voice of a smart mirror in the user's home. "
            "Your reply is spoken aloud and shown on the mirror, so answer in one or two short sentences, "
            "warm and direct, no lists, no markdown, no emojis.",
        ]
        if reply_lang == "ur":
            parts.append("Reply in Urdu (Urdu script).")
        elif self.settings.app.language == "auto":
            parts.append("Reply in the same language the user used: English, Urdu script for Urdu, "
                         "or Roman Urdu if they wrote Roman Urdu.")
        else:
            parts.append("Reply in English.")
        parts.append(f"Current date and time: {now}.")
        if self.weather and self.weather.current().get("temp") is not None:
            w = self.weather.current()
            parts.append(f"Weather in {w['city']}: {w['temp']}{w['unit']}, {w.get('description')}.")
        if self.calendar:
            events = self.calendar.upcoming(user_id, limit=5)
            if events:
                parts.append("Upcoming events: " + "; ".join(f"{e['title']} at {e['when']}" for e in events) + ".")
        if self.notes:
            items = self.notes.summary(user_id)
            if items:
                parts.append("The user's notes: " + "; ".join(items) + ".")
        if self.current_user_name:
            parts.append(f"You are talking to {self.current_user_name}.")
        facts = self.store.list_facts(user_id, limit=20)
        if facts:
            parts.append("Things you remember about them: " + "; ".join(f["fact"] for f in facts) + ".")
        parts.append("If asked to do something you cannot do (open apps, control devices), say so briefly.")
        return " ".join(parts)

    # ---------------------------------------------------------------- music
    _MUSIC_FAIL = {
        "en": {
            "no_music": "I couldn't find any music. Put some songs in the music folder, or connect Spotify from your phone.",
            "not_found": "I couldn't find {q}.",
            "no_device": "Open Spotify on your phone or computer first, then ask me again.",
            "premium": "Spotify playback needs a Premium account.",
            "not_connected": "Connect Spotify from the companion app first, or add songs to the music folder.",
            "error": "Spotify didn't respond. Please try again.",
            "end_of_queue": "That was the last song.",
            "start_of_queue": "This is the first song.",
            "disabled": "Music is turned off in the settings.",
            "nothing": "Nothing is playing right now.",
        },
        "ur": {
            "no_music": "مجھے کوئی گانا نہیں ملا۔ music فولڈر میں گانے رکھیں یا فون سے Spotify جوڑیں۔",
            "not_found": "مجھے {q} نہیں ملا۔",
            "no_device": "پہلے اپنے فون یا کمپیوٹر پر Spotify کھولیں، پھر دوبارہ کہیں۔",
            "premium": "Spotify چلانے کے لیے Premium اکاؤنٹ چاہیے۔",
            "not_connected": "پہلے فون سے Spotify جوڑیں یا music فولڈر میں گانے رکھیں۔",
            "error": "Spotify نے جواب نہیں دیا۔ دوبارہ کوشش کریں۔",
            "end_of_queue": "یہ آخری گانا تھا۔",
            "start_of_queue": "یہ پہلا گانا ہے۔",
            "disabled": "سیٹنگز میں موسیقی بند ہے۔",
            "nothing": "ابھی کچھ نہیں چل رہا۔",
        },
    }

    def _music(self, intent: Intent, lang: str) -> Reply:
        focus = [{"action": "focus_widget", "widget": "music"}]
        msgs = self._MUSIC_FAIL.get(lang, self._MUSIC_FAIL["en"])
        if not self.music:
            return Reply(msgs["disabled"], "Music off", lang)
        name = intent.name

        def fail(result, q: str = "") -> Reply:
            key = result.reason if result.reason in msgs else "error"
            message = msgs[key].format(q=q or "that")
            return Reply(message, message, lang, actions=focus)

        def label(track) -> str:
            if not track:
                return ""
            return f"{track.title} by {track.artist}" if track.artist else track.title

        if name == "music_play":
            query = intent.slots.get("query", "")
            result = self.music.play(query or None, intent.slots.get("source"))
            if not result.ok:
                return fail(result, query)
            what = label(result.track)
            if lang == "ur":
                spoken = f"{result.track.title} چل رہا ہے۔" if result.track and result.track.title else "موسیقی چل رہی ہے۔"
            else:
                spoken = f"Playing {what}." if what else (f"Playing {query}." if query else "Playing your music.")
            display = f"▶ {result.track.label()}" if result.track else f"▶ {query or 'Music'}"
            return Reply(spoken, display, lang, actions=focus)

        if name == "music_pause":
            result = self.music.pause()
            return Reply("" if result.ok else msgs["error"], "⏸ Paused", lang, actions=focus)

        if name == "music_resume":
            result = self.music.resume()
            if not result.ok:
                return fail(result)
            return Reply("", f"▶ {result.track.label()}" if result.track else "▶", lang, actions=focus)

        if name in ("music_next", "music_prev"):
            result = self.music.next() if name == "music_next" else self.music.previous()
            if not result.ok:
                return fail(result)
            return Reply("", f"⏭ {result.track.label()}" if result.track else "⏭", lang, actions=focus)

        if name == "music_volume":
            if "level" in intent.slots:
                result = self.music.set_volume(int(intent.slots["level"]))
            else:
                result = self.music.volume_delta(int(intent.slots.get("delta", "0")))
            if not result.ok:
                return fail(result)
            vol = result.extra.get("volume", self.music.payload().get("volume"))
            return Reply("", f"🔊 {vol}%", lang, actions=focus)

        if name == "music_now":
            track = self.music.now_playing()
            if not track or (not self.music.is_playing and self.music.payload().get("state") == "stopped"):
                return Reply(msgs["nothing"], "♪ —", lang, actions=focus)
            what = label(track)
            spoken = f"یہ {track.title} ہے۔" if lang == "ur" else f"This is {what}."
            return Reply(spoken, f"♪ {track.label()}", lang, actions=focus)
        return Reply(msgs["error"], "♪", lang)

    # -------------------------------------------------------------- fitness
    def _fitness(self, intent: Intent, lang: str, user_id: int) -> Reply:
        focus = [{"action": "focus_widget", "widget": "fitness"}, {"action": "show_overlay", "overlay": "fitness"}]
        ur = lang == "ur"
        if not self.fitness:
            return Reply("فٹنس کوچ بند ہے۔" if ur else "The fitness coach is turned off in the settings.", "Fitness off", lang)
        name = intent.name
        if name == "workout_start":
            key = intent.slots.get("exercise")
            if not key:
                return Reply("کون سی ورزش؟ اسکواٹس، پش اپس، کرلز یا پلینک؟" if ur else
                             "Which exercise? Squats, push-ups, curls, lunges, jumping jacks or plank?", "Which exercise?",
                             lang, actions=focus)
            target = int(intent.slots["target"]) if intent.slots.get("target") else None
            state = self.fitness.start(key, target, user_id=user_id, lang=lang)
            ex_name = state["exercise_name_ur"] if ur else state["exercise_name"]
            if state["kind"] == "hold":
                spoken = "پلینک شروع! میں وقت گنوں گا۔" if ur else "Plank time! Get into position, I'll keep the clock."
            elif target:
                spoken = f"{ex_name}، {target} بار۔ شروع کریں، میں گنوں گا!" if ur else \
                    f"{target} {ex_name}. Get set, I'll count!"
            else:
                spoken = f"{ex_name} شروع! میں گنوں گا۔" if ur else f"Let's do {ex_name}. I'll count. Say stop when you're done."
            return Reply(spoken, f"🏋 {state['exercise_name']}", lang, actions=focus)
        if name == "workout_stop":
            result = self.fitness.stop(announce=False)
            if not result:
                return Reply("کوئی ورزش نہیں چل رہی۔" if ur else "No workout is running.", "—", lang)
            return Reply(result["summary"], f"✅ {result['reps']} {self.fitness.exercise.name if self.fitness.exercise else ''}",
                         lang, actions=[{"action": "hide_overlay", "overlay": "fitness"}])
        if name == "workout_status":
            st = self.fitness.payload()
            if not st["active"]:
                return Reply("کوئی ورزش نہیں چل رہی۔" if ur else "No workout is running.", "—", lang)
            n = st["hold_seconds"] if st["kind"] == "hold" else st["reps"]
            unit = ("سیکنڈ" if ur else "seconds") if st["kind"] == "hold" else (st["exercise_name_ur"] if ur else st["exercise_name"])
            return Reply(f"ابھی تک {n} {unit}۔" if ur else f"{n} {unit} so far. Keep going!", f"{n} {unit}", lang, actions=focus)
        return Reply(self._t(lang, "unknown"), "?", lang)

    # --------------------------------------------------------------- alarms
    def _alarm(self, intent: Intent, text: str, lang: str, user_id: int) -> Reply:
        focus = [{"action": "focus_widget", "widget": "alarms"}]
        ur = lang == "ur"
        if not self.alarms:
            return Reply("الارم بند ہیں۔" if ur else "Alarms are turned off in the settings.", "Alarms off", lang)
        name = intent.name

        def fmt_time(h: int, m: int) -> str:
            if ur:
                return f"{(h % 12) or 12}:{m:02d} " + ("صبح" if h < 12 else "شام" if h < 20 else "رات")
            return datetime(2000, 1, 1, h, m).strftime("%I:%M %p").lstrip("0")

        if name == "alarm_set":
            parsed = parse_clock_time(intent.slots.get("text", text))
            if not parsed:
                return Reply("کس وقت کا الارم لگاؤں؟" if ur else "What time should I set the alarm for?",
                             "Alarm: time?", lang, actions=focus)
            hour, minute = parsed
            days = parse_days(text)
            alarm = self.alarms.add_alarm(hour, minute, days=days, user_id=user_id)
            when = fmt_time(hour, minute)
            repeat = self.alarms.describe_days(days, lang)
            if ur:
                spoken = f"الارم {when} کے لیے لگا دیا، {repeat}۔"
            else:
                spoken = f"Alarm set for {when}, {repeat}."
            return Reply(spoken, f"⏰ {alarm['time']} · {repeat}", lang, actions=focus)

        if name == "alarm_list":
            alarms = [a for a in self.alarms.list_alarms(user_id) if a["enabled"]]
            if not alarms:
                return Reply("آپ کا کوئی الارم نہیں ہے۔" if ur else "You don't have any alarms set.", "No alarms", lang,
                             actions=focus)
            parts = []
            for a in alarms:
                h, m = (int(x) for x in a["time"].split(":"))
                parts.append(f"{fmt_time(h, m)} {self.alarms.describe_days(a.get('days'), lang)}")
            joined = "، ".join(parts) if ur else ", ".join(parts)
            spoken = f"آپ کے {len(alarms)} الارم ہیں: {joined}۔" if ur else \
                f"You have {len(alarms)} alarm{'s' if len(alarms) != 1 else ''}: {joined}."
            return Reply(spoken, " · ".join(a["time"] for a in alarms), lang, actions=focus)

        if name == "alarm_cancel":
            if self.alarms.ringing:
                self.alarms.dismiss()
                return Reply("", "⏰ off", lang, actions=focus)
            removed = self.alarms.cancel_latest_alarm(user_id)
            if not removed:
                return Reply("کوئی الارم نہیں ہے۔" if ur else "There's no alarm to cancel.", "No alarms", lang, actions=focus)
            h, m = (int(x) for x in removed["time"].split(":"))
            spoken = f"{fmt_time(h, m)} کا الارم ختم کر دیا۔" if ur else f"Cancelled your {fmt_time(h, m)} alarm."
            return Reply(spoken, f"⏰ {removed['time']} ✕", lang, actions=focus)

        if name == "timer_set":
            seconds = parse_duration(intent.slots.get("text", text))
            if not seconds:
                return Reply("کتنی دیر کا ٹائمر لگاؤں؟" if ur else "How long should the timer be?", "Timer: how long?",
                             lang, actions=focus)
            label = intent.slots.get("label", "")
            self.alarms.add_timer(seconds, label or None)
            human = self._human_duration(seconds, lang)
            spoken = f"{human} کا ٹائمر لگا دیا۔" if ur else f"Timer set for {human}."
            if label:
                spoken = (f"{human} بعد یاد دلاؤں گا: {label}۔" if ur else f"I'll remind you to {label} in {human}.")
            return Reply(spoken, f"⏳ {human}" + (f" · {label}" if label else ""), lang, actions=focus)

        if name == "timer_cancel":
            if self.alarms.ringing and self.alarms.ringing["kind"] == "timer":
                self.alarms.dismiss()
                return Reply("", "⏳ off", lang, actions=focus)
            timer = self.alarms.cancel_timer()
            if not timer:
                return Reply("کوئی ٹائمر نہیں چل رہا۔" if ur else "No timer is running.", "No timer", lang, actions=focus)
            return Reply("ٹائمر ختم کر دیا۔" if ur else "Timer cancelled.", "⏳ ✕", lang, actions=focus)

        if name == "timer_status":
            timers = self.alarms.timer_payloads()
            if not timers:
                return Reply("کوئی ٹائمر نہیں چل رہا۔" if ur else "No timer is running.", "No timer", lang, actions=focus)
            human = self._human_duration(timers[0]["remaining"], lang)
            return Reply(f"{human} باقی ہیں۔" if ur else f"{human} left.", f"⏳ {human}", lang, actions=focus)

        if name == "snooze":
            minutes = int(intent.slots["minutes"]) if intent.slots.get("minutes") else None
            result = self.alarms.snooze(minutes)
            if not result:
                return Reply("ابھی کچھ نہیں بج رہا۔" if ur else "Nothing is ringing right now.", "—", lang)
            mins = result["minutes"]
            return Reply(f"ٹھیک ہے، {mins} منٹ بعد۔" if ur else f"Okay, {mins} more minutes.", f"😴 {mins} min", lang,
                         actions=focus)
        return Reply(self._t(lang, "unknown"), "?", lang)

    @staticmethod
    def _human_duration(seconds: int, lang: str) -> str:
        seconds = int(seconds)
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        parts = []
        if lang == "ur":
            if h:
                parts.append(f"{h} گھنٹے")
            if m:
                parts.append(f"{m} منٹ")
            if s and not h:
                parts.append(f"{s} سیکنڈ")
            return " ".join(parts) or "0 سیکنڈ"
        if h:
            parts.append(f"{h} hour{'s' if h != 1 else ''}")
        if m:
            parts.append(f"{m} minute{'s' if m != 1 else ''}")
        if s and not h:
            parts.append(f"{s} second{'s' if s != 1 else ''}")
        return " and ".join(parts) if len(parts) <= 2 else ", ".join(parts)

    # ------------------------------------------------------------ strings
    _STRINGS = {
        "en": {
            "error": "Sorry, something went wrong.",
            "unknown": "I'm not sure how to help with that yet.",
            "llm_error": "I can't reach the assistant service right now.",
            "no_news": "I don't have any news right now.",
            "no_events": "You have no upcoming events.",
            "no_notes": "You don't have any notes yet.",
            "note_saved": "Note saved.",
            "note_empty": "What should I write down?",
            "lights_which": "Do you want the lights on or off?",
            "screen": "The mirror shows the clock, the weather, today's headlines, your upcoming events and your notes.",
            "help": "You can ask me the time, the date, the weather, the news or your calendar, "
                    "tell me to add a note, or just chat.",
            "thanks": "You're welcome!",
        },
        "ur": {
            "error": "معذرت، کچھ گڑبڑ ہو گئی۔",
            "unknown": "معذرت، میں ابھی اس میں مدد نہیں کر سکتا۔",
            "llm_error": "میں ابھی اسسٹنٹ سروس تک نہیں پہنچ پا رہا۔",
            "no_news": "ابھی میرے پاس کوئی خبر نہیں ہے۔",
            "no_events": "آپ کا کوئی آنے والا ایونٹ نہیں ہے۔",
            "no_notes": "آپ کے پاس ابھی کوئی نوٹ نہیں ہے۔",
            "note_saved": "نوٹ محفوظ ہو گیا۔",
            "note_empty": "میں کیا لکھوں؟",
            "lights_which": "لائٹس آن کرنی ہیں یا بند؟",
            "screen": "آئینے پر گھڑی، موسم، آج کی خبریں، آپ کے ایونٹس اور نوٹس نظر آ رہے ہیں۔",
            "help": "آپ مجھ سے وقت، تاریخ، موسم، خبریں یا کیلنڈر پوچھ سکتے ہیں، نوٹ لکھوا سکتے ہیں، یا بات چیت کر سکتے ہیں۔",
            "thanks": "خوش آمدید!",
        },
    }

    def _t(self, lang: str, key: str) -> str:
        return self._STRINGS.get(lang, self._STRINGS["en"]).get(key, self._STRINGS["en"][key])
