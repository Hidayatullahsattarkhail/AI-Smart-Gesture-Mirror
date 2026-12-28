"""Current weather from OpenWeatherMap, refreshed in the background."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from mirror.core.bus import EventBus
from mirror.core.config import Settings, is_placeholder

log = logging.getLogger(__name__)

UNIT_SYMBOLS = {"metric": "°C", "imperial": "°F", "standard": "K"}
API_URL = "https://api.openweathermap.org/data/2.5/weather"


class WeatherService:
    TOPIC = "data.weather"

    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self.cfg = settings.weather
        self.bus = bus
        self.unit = UNIT_SYMBOLS.get(self.cfg.units, "°")
        self.data: dict[str, Any] = self._placeholder("Loading…")
        self._task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="weather")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception:
                log.exception("Weather refresh failed")
            await asyncio.sleep(max(60, self.cfg.update_interval_min * 60))

    # ------------------------------------------------------------------ API
    async def refresh(self) -> dict[str, Any]:
        self.data = await self.fetch()
        self.bus.publish(self.TOPIC, self.data, retain=True)
        return self.data

    def current(self) -> dict[str, Any]:
        return self.data

    @property
    def available(self) -> bool:
        return not is_placeholder(self.cfg.api_key)

    # ------------------------------------------------------------ internals
    def _placeholder(self, error: str) -> dict[str, Any]:
        return {
            "temp": None, "feels_like": None, "condition": None, "description": None, "icon": None,
            "city": self.cfg.city, "unit": self.unit, "humidity": None, "wind_kph": None,
            "updated_at": time.time(), "error": error,
        }

    async def fetch(self) -> dict[str, Any]:
        if not self.available:
            return self._placeholder("Add your OpenWeatherMap key in config.json")
        params = {"q": self.cfg.city, "appid": self.cfg.api_key, "units": self.cfg.units}
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                r = await client.get(API_URL, params=params)
            if r.status_code != 200:
                log.warning("Weather HTTP %s: %s", r.status_code, r.text[:120])
                msg = "Invalid API key" if r.status_code == 401 else f"Weather error {r.status_code}"
                return self._placeholder(msg)
            d = r.json()
            wind = d.get("wind", {}).get("speed")
            if wind is not None:
                wind = wind * 3.6 if self.cfg.units == "metric" else wind * 1.609 if self.cfg.units == "imperial" else wind * 3.6
            return {
                "temp": round(d["main"]["temp"]),
                "feels_like": round(d["main"].get("feels_like", d["main"]["temp"])),
                "condition": d["weather"][0]["main"],
                "description": d["weather"][0]["description"].title(),
                "icon": d["weather"][0]["icon"],
                "city": d.get("name") or self.cfg.city,
                "unit": self.unit,
                "humidity": d["main"].get("humidity"),
                "wind_kph": round(wind, 1) if wind is not None else None,
                "updated_at": time.time(),
                "error": None,
            }
        except Exception as e:
            log.warning("Weather fetch failed: %s", e)
            return self._placeholder("Weather offline")
