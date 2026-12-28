"""Typed configuration.

Settings are read from ``config.json`` in the project root (falling back to
``config.example.json``), validated with pydantic, and API keys can be supplied
through environment variables so they never have to live in a file.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = "config.json"
EXAMPLE_CONFIG_FILE = "config.example.json"


def is_placeholder(value: str | None) -> bool:
    """True for empty keys and the ``YOUR_...`` placeholders used in the example config."""
    return not value or str(value).strip().upper().startswith("YOUR_")


# --------------------------------------------------------------------------- sections
class AppConfig(BaseModel):
    name: str = "Smart Mirror"
    log_level: str = "INFO"
    data_dir: str = "data"
    models_dir: str = "models"
    # Language the assistant replies in. "auto" answers in the language you spoke.
    language: Literal["en", "ur", "auto"] = "auto"


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8765
    # On a PC, open the kiosk window automatically when the engine starts.
    open_browser: bool = True
    kiosk: bool = True
    # Point the kiosk at the Vite dev server while developing the UI.
    dev_ui_url: str = ""


class WeatherConfig(BaseModel):
    api_key: str = ""
    city: str = "Islamabad"
    units: Literal["metric", "imperial", "standard"] = "metric"
    update_interval_min: int = 10


class NewsConfig(BaseModel):
    api_key: str = ""
    source: str = "bbc-news"
    update_interval_min: int = 30


class CalendarConfig(BaseModel):
    file: str = "calendar_events.json"
    max_events: int = 5
    lookahead_days: int = 7
    ics_url: str = ""


class AIConfig(BaseModel):
    provider: Literal["openai", "google", "anthropic", "ollama", "none"] = "openai"
    api_key: str = ""
    model: str = ""  # empty = provider default
    api_url: str = "http://localhost:11434"  # Ollama base URL
    persona_name: str = "Mirror"
    max_tokens: int = 300
    temperature: float = 0.4


class CameraConfig(BaseModel):
    enabled: bool = True
    device_id: int = 0
    width: int = 640
    height: int = 480
    fps: int = 30
    use_oakd: bool = False
    # Flip horizontally so the cursor moves like a reflection.
    mirror: bool = True


class GesturesConfig(BaseModel):
    enabled: bool = True
    smoothing: float = 0.5
    # Thumb-to-index distance relative to palm size (scale invariant).
    pinch_threshold: float = 0.35
    pinch_release_threshold: float = 0.5
    # Fractions of the screen / frame, so they work at any resolution.
    drag_threshold: float = 0.01
    swipe_min_distance: float = 0.25
    swipe_max_seconds: float = 0.6
    cursor_timeout_s: float = 3.0
    hand_model: str = "hand_landmarker.task"


class VoiceConfig(BaseModel):
    enabled: bool = True
    wake_word: str = "hey mirror"
    wake_aliases: list[str] = Field(
        default_factory=lambda: ["hi mirror", "hello mirror", "a mirror", "high mirror"]
    )
    vosk_model: str = "vosk-model-small-en-us-0.15"
    stt_engine: Literal["whisper_local", "whisper_api", "vosk"] = "whisper_local"
    whisper_model: str = "small"
    whisper_device: str = "auto"
    languages: list[str] = Field(default_factory=lambda: ["en", "ur"])
    tts_engine: Literal["edge", "pyttsx3", "openai"] = "edge"
    voices: dict[str, str] = Field(
        default_factory=lambda: {"en": "en-US-AriaNeural", "ur": "ur-PK-UzmaNeural"}
    )
    follow_up_seconds: float = 8.0
    # Interrupt the mirror by talking over it.
    barge_in: bool = True
    # Speak long replies sentence by sentence (first words sooner).
    sentence_streaming: bool = True
    input_device: int | None = None
    output_device: int | None = None
    max_utterance_seconds: float = 12.0
    silence_seconds: float = 0.8


class FacesConfig(BaseModel):
    enabled: bool = True
    match_threshold: float = 0.363  # SFace cosine similarity default
    greet: bool = True
    confirm_frames: int = 3
    presence_timeout_s: float = 20.0


class BriefingConfig(BaseModel):
    enabled: bool = True
    include_news: bool = True
    # Only brief when first seen between these hours (24 h); outside them a plain greeting is used.
    from_hour: int = 5
    to_hour: int = 12


class FitnessConfig(BaseModel):
    enabled: bool = True
    pose_model: str = "pose_landmarker_lite.task"
    # Gentle posture reminders while you stand at the mirror (outside workouts).
    posture_alerts: bool = True
    posture_alert_after_s: float = 45.0
    posture_cooldown_s: float = 600.0
    posture_every_n_frames: int = 15
    # Say every Nth rep out loud (the first three are always counted).
    count_every: int = 5
    publish_pose_when_idle: bool = False


class SpotifyConfig(BaseModel):
    client_id: str = ""
    client_secret: str = ""
    # Spotify Connect device to play on (e.g. the phone or a speaker); empty = the active device.
    device_name: str = ""


class MusicConfig(BaseModel):
    enabled: bool = True
    backend: Literal["auto", "local", "spotify"] = "auto"
    folder: str = "music"
    default_volume: int = 60
    duck_volume: int = 15  # while the mirror is listening or speaking
    spotify: SpotifyConfig = Field(default_factory=SpotifyConfig)


class AlarmsConfig(BaseModel):
    enabled: bool = True
    ring_seconds: int = 120
    snooze_minutes: int = 9
    volume: int = 80


class UIConfig(BaseModel):
    theme: str = "aurora"
    show_motivation: bool = True
    clock_24h: bool = True
    scale: float = 1.0
    widgets: list[str] = Field(
        default_factory=lambda: ["clock", "weather", "news", "calendar", "notes", "motivation", "music", "alarms"]
    )


class Settings(BaseModel):
    app: AppConfig = Field(default_factory=AppConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    weather: WeatherConfig = Field(default_factory=WeatherConfig)
    news: NewsConfig = Field(default_factory=NewsConfig)
    calendar: CalendarConfig = Field(default_factory=CalendarConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    camera: CameraConfig = Field(default_factory=CameraConfig)
    gestures: GesturesConfig = Field(default_factory=GesturesConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    faces: FacesConfig = Field(default_factory=FacesConfig)
    briefing: BriefingConfig = Field(default_factory=BriefingConfig)
    fitness: FitnessConfig = Field(default_factory=FitnessConfig)
    music: MusicConfig = Field(default_factory=MusicConfig)
    alarms: AlarmsConfig = Field(default_factory=AlarmsConfig)
    ui: UIConfig = Field(default_factory=UIConfig)

    # Where the settings were loaded from (not part of the schema).
    source_path: str | None = Field(default=None, exclude=True)

    # ------------------------------------------------------------------ paths
    def resolve_path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def data_dir(self) -> Path:
        return self.resolve_path(self.app.data_dir)

    @property
    def models_dir(self) -> Path:
        return self.resolve_path(self.app.models_dir)

    # ---------------------------------------------------------------- helpers
    def public_ui_config(self) -> dict[str, Any]:
        """The subset of settings the browser is allowed to see (no secrets)."""
        return {
            "app_name": self.app.name,
            "persona_name": self.ai.persona_name,
            "language": self.app.language,
            "languages": self.voice.languages,
            "ui": self.ui.model_dump(),
            "features": {
                "gestures": self.gestures.enabled and self.camera.enabled,
                "voice": self.voice.enabled,
                "faces": self.faces.enabled and self.camera.enabled,
                "fitness": self.fitness.enabled and self.camera.enabled,
                "music": self.music.enabled,
                "alarms": self.alarms.enabled,
                "ai": self.ai.provider != "none" and (
                    self.ai.provider == "ollama" or not is_placeholder(self.ai.api_key)
                ),
            },
        }


# ------------------------------------------------------------------ loading
_ENV_KEYS: dict[tuple[str, str], list[str]] = {
    ("weather", "api_key"): ["OPENWEATHER_API_KEY", "OPENWEATHERMAP_API_KEY"],
    ("news", "api_key"): ["NEWSAPI_KEY", "NEWS_API_KEY"],
}
_AI_ENV_KEYS: dict[str, list[str]] = {
    "openai": ["OPENAI_API_KEY"],
    "google": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    "anthropic": ["ANTHROPIC_API_KEY"],
}


def _migrate_legacy(raw: dict[str, Any]) -> dict[str, Any]:
    """Accept keys from the 1.x config.json so old installs keep working."""
    voice = raw.get("voice") or {}
    if "model" in voice and "vosk_model" not in voice:
        voice["vosk_model"] = voice.pop("model")
    gestures = raw.get("gestures") or {}
    if "drag_threshold_px" in gestures and "drag_threshold" not in gestures:
        gestures["drag_threshold"] = float(gestures.pop("drag_threshold_px")) / 1080.0
    ai = raw.get("ai") or {}
    if ai.get("api_url", "").endswith("/api/generate"):
        ai["api_url"] = ai["api_url"][: -len("/api/generate")]
    app = raw.get("app") or {}
    app.pop("fullscreen", None)  # kiosk mode lives under server.kiosk now
    app.pop("theme", None)
    return raw


def _apply_env_overrides(settings: Settings) -> None:
    for (section, field), names in _ENV_KEYS.items():
        model = getattr(settings, section)
        if is_placeholder(getattr(model, field)):
            for name in names:
                if os.environ.get(name):
                    setattr(model, field, os.environ[name])
                    break
    if is_placeholder(settings.ai.api_key):
        for name in [*_AI_ENV_KEYS.get(settings.ai.provider, []), "MIRROR_AI_API_KEY"]:
            if os.environ.get(name):
                settings.ai.api_key = os.environ[name]
                break


def _apply_spotify_env(settings: Settings) -> None:
    sp = settings.music.spotify
    if is_placeholder(sp.client_id) and os.environ.get("SPOTIFY_CLIENT_ID"):
        sp.client_id = os.environ["SPOTIFY_CLIENT_ID"]
    if is_placeholder(sp.client_secret) and os.environ.get("SPOTIFY_CLIENT_SECRET"):
        sp.client_secret = os.environ["SPOTIFY_CLIENT_SECRET"]


def load_settings(path: str | os.PathLike | None = None) -> Settings:
    """Load settings from ``path`` or the default locations.

    Order: explicit path → ``config.json`` → ``config.example.json`` → built-in defaults.
    """
    candidates: list[Path] = []
    if path:
        candidates.append(Path(path))
    else:
        candidates += [PROJECT_ROOT / CONFIG_FILE, PROJECT_ROOT / EXAMPLE_CONFIG_FILE]

    raw: dict[str, Any] = {}
    source: str | None = None
    for candidate in candidates:
        if candidate.exists():
            with open(candidate, encoding="utf-8") as f:
                raw = json.load(f)
            source = str(candidate)
            break

    settings = Settings.model_validate(_migrate_legacy(raw))
    settings.source_path = source
    _apply_env_overrides(settings)
    _apply_spotify_env(settings)

    if source is None:
        log.warning("No config file found; using built-in defaults.")
    elif source.endswith(EXAMPLE_CONFIG_FILE):
        log.warning("config.json not found; using %s. Copy it to config.json and add your keys.", EXAMPLE_CONFIG_FILE)
    return settings


def save_settings(settings: Settings, path: str | os.PathLike | None = None) -> Path:
    """Write settings back to disk (used by the companion's settings screen)."""
    target = Path(path) if path else PROJECT_ROOT / CONFIG_FILE
    target.write_text(json.dumps(settings.model_dump(), indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    return target
