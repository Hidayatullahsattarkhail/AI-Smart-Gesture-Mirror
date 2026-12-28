"""Top headlines from NewsAPI, refreshed in the background."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from mirror.core.bus import EventBus
from mirror.core.config import Settings, is_placeholder

log = logging.getLogger(__name__)

API_URL = "https://newsapi.org/v2/top-headlines"


class NewsService:
    TOPIC = "data.news"

    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self.cfg = settings.news
        self.bus = bus
        self.data: dict[str, Any] = {"headlines": [], "updated_at": time.time(), "error": "Loading…"}
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="news")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception:
                log.exception("News refresh failed")
            await asyncio.sleep(max(120, self.cfg.update_interval_min * 60))

    async def refresh(self) -> dict[str, Any]:
        self.data = await self.fetch()
        self.bus.publish(self.TOPIC, self.data, retain=True)
        return self.data

    def current(self) -> dict[str, Any]:
        return self.data

    def headlines(self, limit: int = 10) -> list[str]:
        return [h["title"] for h in self.data.get("headlines", [])[:limit]]

    @property
    def available(self) -> bool:
        return not is_placeholder(self.cfg.api_key)

    async def fetch(self) -> dict[str, Any]:
        if not self.available:
            return {"headlines": [], "updated_at": time.time(), "error": "Add your NewsAPI key in config.json"}
        params = {"sources": self.cfg.source, "apiKey": self.cfg.api_key, "pageSize": 10}
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                r = await client.get(API_URL, params=params)
            if r.status_code != 200:
                log.warning("News HTTP %s: %s", r.status_code, r.text[:120])
                msg = "Invalid API key" if r.status_code == 401 else f"News error {r.status_code}"
                return {"headlines": [], "updated_at": time.time(), "error": msg}
            articles = r.json().get("articles", [])
            headlines = [
                {
                    "title": a.get("title", "").split(" - ")[0].strip(),
                    "source": (a.get("source") or {}).get("name"),
                    "url": a.get("url"),
                    "published_at": a.get("publishedAt"),
                }
                for a in articles if a.get("title")
            ]
            return {"headlines": headlines, "updated_at": time.time(),
                    "error": None if headlines else "No news available"}
        except Exception as e:
            log.warning("News fetch failed: %s", e)
            return {"headlines": [], "updated_at": time.time(), "error": "News offline"}
