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
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from mirror.ai.intents import Intent, detect_language, match_intent
from mirror.ai.providers import LLMProvider, make_provider
from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import GUEST_USER_ID, Store

if TYPE_CHECKING:
    from mirror.services import CalendarService, NewsService, NotesService, WeatherService

log = logging.getLogger(__name__)

UR_WEEKDAYS = ["پیر", "منگل", "بدھ", "جمعرات", "جمعہ", "ہفتہ", "اتوار"]
UR_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
UR_CONDITIONS = {
    "Clear": "صاف", "Clouds": "ابر آلود", "Rain": "بارش", "Drizzle": "ہلکی بارش", "Thunderstorm": "آندھی طوفان",
    "Snow": "برفباری", "Mist": "دھند", "Fog": "دھند", "Haze": "دھند", "Smoke": "دھواں", "Dust": "گرد و غبار",
}


@dataclass
class Reply:
    text: str                     # what is spoken
    display: str                  # short form for the screen
    lang: str = "en"
    user_text: str = ""
    actions: list[dict[str, Any]] = field(default_factory=list)
    source: str = "builtin"       # builtin | llm | none

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Assistant:
    def __init__(self, settings: Settings, bus: EventBus, store: Store, *,
                 weather: WeatherService | None = None, news: NewsService | None = None,
                 calendar: CalendarService | None = None, notes: NotesService | None = None) -> None:
        self.settings = settings
        self.bus = bus
        self.store = store
        self.weather = weather
        self.news = news
        self.calendar = calendar
        self.notes = notes
        self.provider: LLMProvider | None = make_provider(settings.ai)
        self.persona = settings.ai.persona_name
        self.current_user_id = GUEST_USER_ID
        self.current_user_name: str | None = None

    @property
    def llm_available(self) -> bool:
        return bool(self.provider and self.provider.available)

    # ----------------------------------------------------------------- main
    async def handle(self, text: str, *, lang: str | None = None, user_id: int | None = None,
                     source: str = "voice") -> Reply:
        text = text.strip()
        user_id = self.current_user_id if user_id is None else user_id
        spoken_lang = lang or detect_language(text)
        reply_lang = self.settings.app.language if self.settings.app.language != "auto" else spoken_lang

        self.bus.publish("voice.transcript", {"text": text, "lang": spoken_lang, "final": True, "source": source})
        self.bus.publish("voice.state", {"state": "thinking", "lang": spoken_lang}, retain=True)

        try:
            intent = match_intent(text)
            if intent:
                reply = self._builtin(intent, text, reply_lang, user_id)
            else:
                reply = await self._llm(text, spoken_lang, reply_lang, user_id)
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
        return reply

    # -------------------------------------------------------------- builtin
    def _builtin(self, intent: Intent, text: str, lang: str, user_id: int) -> Reply:
        name = intent.name
        now = datetime.now()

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

    # ------------------------------------------------------------------ LLM
    async def _llm(self, text: str, spoken_lang: str, reply_lang: str, user_id: int) -> Reply:
        if not self.llm_available:
            return Reply(self._t(reply_lang, "unknown"), "Unknown command", reply_lang, source="none")

        system = self._system_prompt(reply_lang, spoken_lang, user_id)
        history = [{"role": m["role"], "content": m["text"]} for m in self.store.recent_messages(user_id, 10)
                   if m["role"] in ("user", "assistant")]
        messages = [*history, {"role": "user", "content": text}]
        try:
            answer = await asyncio.to_thread(self.provider.complete, messages, system)  # type: ignore[union-attr]
        except Exception as e:
            log.warning("LLM call failed: %s", e)
            return Reply(self._t(reply_lang, "llm_error"), "AI unavailable", reply_lang, source="none")
        answer = answer.strip() or self._t(reply_lang, "unknown")
        lang = detect_language(answer) if reply_lang == "ur" or self.settings.app.language == "auto" else reply_lang
        return Reply(answer, answer, lang, source="llm")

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
