"""Engine: wires settings, bus, store, services, assistant, server, vision and voice together."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import uvicorn

from mirror import __version__
from mirror.ai.assistant import Assistant, Reply
from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import GUEST_USER_ID, Store
from mirror.fitness.coach import FitnessService
from mirror.server.hub import Hub
from mirror.server.launcher import open_kiosk
from mirror.server.pairing import PairingManager
from mirror.services import AlarmService, CalendarService, MusicService, NewsService, NotesService, WeatherService
from mirror.voice.audio import Speaker

log = logging.getLogger(__name__)


class Engine:
    version = __version__

    def __init__(self, settings: Settings, *, enable_camera: bool | None = None,
                 enable_voice: bool | None = None, open_browser: bool | None = None,
                 store: Store | None = None) -> None:
        self.settings = settings
        self.enable_camera = settings.camera.enabled if enable_camera is None else enable_camera
        self.enable_voice = settings.voice.enabled if enable_voice is None else enable_voice
        self.open_browser = settings.server.open_browser if open_browser is None else open_browser

        self.bus = EventBus()
        self.store = store or Store(settings.data_dir / "mirror.db")
        self.started_at = time.time()
        self.current_user_id = GUEST_USER_ID
        self._last_greeting: dict[int, float] = {}

        # services
        self.weather = WeatherService(settings, self.bus)
        self.news = NewsService(settings, self.bus)
        self.calendar = CalendarService(settings, self.bus, self.store)
        self.notes = NotesService(self.bus, self.store)
        self.music = MusicService(settings, self.bus) if settings.music.enabled else None
        self.alarms = (AlarmService(settings, self.bus, self.store, on_announce=self.announce, speaker=Speaker())
                       if settings.alarms.enabled else None)
        self.fitness = (FitnessService(settings, self.bus, self.store, on_announce=self.announce)
                        if settings.fitness.enabled else None)
        self.assistant = Assistant(settings, self.bus, self.store, weather=self.weather, news=self.news,
                                   calendar=self.calendar, notes=self.notes, music=self.music, alarms=self.alarms,
                                   fitness=self.fitness)

        # server pieces
        self.hub = Hub(self.bus)
        self.pairing = PairingManager(self.store, settings.server.port)

        # optional hardware pipelines (created in run())
        self.vision: Any = None
        self.voice: Any = None
        self._status: dict[str, Any] = {"camera": False, "mic": False, "ai": self.assistant.llm_available}
        self._server: uvicorn.Server | None = None

        from mirror.server.app import create_app  # local import: app needs a built Engine
        self.app = create_app(self)

        self.bus.subscribe("ui.command", self._on_ui_command)
        self.bus.subscribe("vision.identity", self._on_identity)
        self.bus.subscribe("assistant.reply", self._on_reply)

        # Baseline retained state so the very first client gets a complete snapshot
        # even before the background services have fetched anything.
        self.notes.publish()
        self.calendar.publish()
        if self.alarms:
            self.alarms.publish()
        if self.fitness:
            self.fitness.publish(force=True)
        self.bus.publish("ui.settings", self.ui_settings(), retain=True)
        self.bus.publish("voice.state", {"state": "idle" if self.enable_voice else "disabled", "lang": "en"},
                         retain=True)
        self.publish_status()

    # ------------------------------------------------------------- settings
    def ui_settings(self) -> dict[str, Any]:
        overrides = self.store.get_setting("ui", {}) or {}
        return {
            "theme": overrides.get("theme", self.settings.ui.theme),
            "language": overrides.get("language", self.settings.app.language),
            "widgets": overrides.get("widgets", self.settings.ui.widgets),
        }

    def set_ui_settings(self, **changes: Any) -> dict[str, Any]:
        current = self.store.get_setting("ui", {}) or {}
        current.update({k: v for k, v in changes.items() if v is not None})
        self.store.set_setting("ui", current)
        if "language" in changes and changes["language"] in ("en", "ur", "auto"):
            self.settings.app.language = changes["language"]
        settings = self.ui_settings()
        self.hub.broadcast({"type": "settings", "settings": settings})
        self.bus.publish("ui.settings", settings, retain=True)
        return settings

    def layout(self, user_id: int | None = None) -> dict[str, dict[str, Any]]:
        from mirror.server.app import DEFAULT_LAYOUT
        uid = self.current_user_id if user_id is None else user_id
        layout = {k: dict(v) for k, v in DEFAULT_LAYOUT.items()}
        for widget, spec in self.store.get_layout(uid).items():
            if widget in layout:
                layout[widget].update(spec)
        enabled = set(self.ui_settings()["widgets"])
        for widget in layout:
            if widget not in enabled:
                layout[widget]["visible"] = False
        return layout

    def hello_payload(self) -> dict[str, Any]:
        return {
            "server_time": time.time(),
            "config": self.settings.public_ui_config(),
            "layout": self.layout(),
            "settings": self.ui_settings(),
            "pairing": {"paired_devices": self.pairing.paired_count()},
            "status": self.status(),
        }

    def status(self) -> dict[str, Any]:
        return {
            **self._status,
            "ai": self.assistant.llm_available,
            "ai_provider": self.settings.ai.provider,
            "version": self.version,
            "uptime": round(time.time() - self.started_at),
            "clients": {"kiosk": self.hub.count("kiosk"), "companion": self.hub.count("companion")},
            "paired_devices": self.pairing.paired_count(),
            "music": self.music is not None,
            "alarms": self.alarms is not None,
            "fitness": self.fitness is not None,
            "spotify": bool(self.music and self.music.spotify.connected),
            "user": {"id": self.current_user_id, "name": self.assistant.current_user_name},
        }

    def publish_status(self, **changes: Any) -> None:
        self._status.update(changes)
        self.bus.publish("system.status", self.status(), retain=True)

    def _services(self) -> list[Any]:
        return [s for s in (self.weather, self.news, self.calendar, self.notes, self.music, self.alarms) if s]

    # ---------------------------------------------------------- assistant
    def announce(self, text: str, lang: str = "en") -> None:
        """Speak and show a system message (alarms, reminders) without a user utterance."""
        self.bus.publish("assistant.reply", {"user_text": "", "text": text, "display": text, "lang": lang,
                                             "source": "system"})
        if self.voice is not None:
            try:
                self.voice.announce(text, lang)
            except Exception:
                log.debug("announce failed", exc_info=True)

    def _on_reply(self, event: Any) -> None:
        lang = (event.data or {}).get("lang")
        if lang in ("en", "ur") and (event.data or {}).get("source") != "system":
            if self.alarms:
                self.alarms.lang = lang
            if self.fitness and not self.fitness.active:
                self.fitness.lang = lang

    async def handle_text(self, text: str, *, lang: str | None = None, source: str = "companion") -> Reply:
        return await self.assistant.handle(text, lang=lang, source=source)

    def _on_ui_command(self, event: Any) -> None:
        data = event.data or {}
        if data.get("action") == "stop_speaking" and self.voice is not None:
            try:
                self.voice.stop_speaking()
            except Exception:
                log.debug("stop_speaking failed", exc_info=True)

    def _on_identity(self, event: Any) -> None:
        data = event.data or {}
        user_id = data.get("user_id") or GUEST_USER_ID
        if user_id != self.current_user_id:
            self.current_user_id = user_id
            self.assistant.current_user_id = user_id
            self.assistant.current_user_name = data.get("name")
            self.hub.broadcast({"type": "layout", "user_id": user_id, "widgets": self.layout(user_id)})
            self.calendar.publish(user_id)
            self.notes.publish(user_id)
            if self.alarms:
                self.alarms.publish()
            if user_id != GUEST_USER_ID and data.get("name"):
                self._greet(user_id, data["name"])

    def _greet(self, user_id: int, name: str) -> None:
        """Say hello by name, at most once every 30 minutes per person."""
        if not self.settings.faces.greet:
            return
        now = time.time()
        if now - self._last_greeting.get(user_id, 0) < 1800:
            return
        self._last_greeting[user_id] = now
        user = self.store.get_user(user_id) or {}
        lang = (user.get("prefs") or {}).get("lang") or (
            self.settings.app.language if self.settings.app.language != "auto" else "en")
        from mirror.vision.faces import time_of_day_greeting

        today = time.strftime("%Y-%m-%d")
        cfg = self.settings.briefing
        hour = time.localtime().tm_hour
        if cfg.enabled and self.store.get_setting(f"briefed:{user_id}") != today and cfg.from_hour <= hour < cfg.to_hour:
            from mirror.ai.briefing import build_briefing
            self.store.set_setting(f"briefed:{user_id}", today)
            text = build_briefing(
                name, lang, weather=self.weather.current(), events=self.calendar.upcoming(user_id, limit=5),
                notes=self.notes.summary(user_id), headlines=self.news.headlines(1), include_news=cfg.include_news,
            )
            self.announce(text, lang)
            return
        self.announce(time_of_day_greeting(name, lang), lang)

    # ------------------------------------------------------------ lifecycle
    async def run(self) -> None:
        self.bus.attach_loop()
        log.info("%s %s starting", self.settings.app.name, self.version)

        for service in self._services():
            await service.start()
        self.publish_status()

        self._start_vision()
        self._start_voice()

        cfg = uvicorn.Config(self.app, host=self.settings.server.host, port=self.settings.server.port,
                             log_level="warning", access_log=False, ws_ping_interval=20, ws_ping_timeout=20)
        self._server = uvicorn.Server(cfg)
        url = f"http://localhost:{self.settings.server.port}/?kiosk=1"
        log.info("Mirror UI: %s   Companion: http://%s:%d/app", url, _lan_ip(), self.settings.server.port)

        if self.open_browser:
            asyncio.get_running_loop().call_later(1.5, open_kiosk, url, self.settings.server.kiosk)

        try:
            await self._server.serve()
        finally:
            await self.shutdown()

    def _start_vision(self) -> None:
        if not self.enable_camera:
            log.info("Camera disabled; gestures, faces and fitness are off")
            return
        try:
            from mirror.vision.manager import VisionManager
            self.vision = VisionManager(self.settings, self.bus, on_status=lambda ok: self.publish_status(camera=ok),
                                        store=self.store, fitness=self.fitness)
            self.vision.start()
            self.assistant.frame_provider = self.vision.latest_jpeg
        except ImportError as e:
            log.warning("Vision pipeline unavailable: %s", e)
        except Exception:
            log.exception("Vision pipeline failed to start")

    def _start_voice(self) -> None:
        if not self.enable_voice:
            log.info("Voice disabled")
            return
        try:
            from mirror.voice.manager import VoiceManager
            self.voice = VoiceManager(self.settings, self.bus, self.assistant,
                                      on_status=lambda ok: self.publish_status(mic=ok))
            self.voice.start()
        except ImportError as e:
            log.warning("Voice pipeline unavailable: %s", e)
        except Exception:
            log.exception("Voice pipeline failed to start")

    async def shutdown(self) -> None:
        log.info("Shutting down")
        for component in (self.vision, self.voice):
            if component is not None:
                try:
                    component.stop()
                except Exception:
                    log.debug("component stop failed", exc_info=True)
        for service in self._services():
            await service.stop()
        self.store.close()

    def request_stop(self) -> None:
        if self._server:
            self._server.should_exit = True


def _lan_ip() -> str:
    from mirror.server.pairing import lan_ip
    return lan_ip()
