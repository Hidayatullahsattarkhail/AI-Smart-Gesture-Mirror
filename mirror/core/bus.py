"""Asynchronous event bus.

Every engine component talks through this bus instead of calling each other
directly. Topics are dotted strings (``vision.cursor``), subscriptions accept
glob patterns (``vision.*``). ``publish()`` is safe to call from worker threads
such as the camera or microphone loops: the event is handed to the asyncio loop
and handlers always run on the loop thread.

Retained topics keep their latest value so late subscribers (a browser that
just connected) can get a snapshot.
"""

from __future__ import annotations

import asyncio
import contextlib
import fnmatch
import inspect
import logging
import re
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

Handler = Callable[["Event"], Awaitable[None] | None]


@dataclass(slots=True)
class Event:
    topic: str
    data: Any = None
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {"type": "event", "topic": self.topic, "data": self.data, "ts": self.ts}


class EventBus:
    def __init__(self) -> None:
        self._subs: list[tuple[re.Pattern[str], Handler]] = []
        self._retained: dict[str, Any] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ setup
    def attach_loop(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        """Bind the bus to the asyncio loop handlers should run on (call from that loop's thread)."""
        self._loop = loop or asyncio.get_running_loop()
        self._loop_thread = threading.current_thread()

    # -------------------------------------------------------------- subscribe
    def subscribe(self, pattern: str, handler: Handler) -> Callable[[], None]:
        """Subscribe ``handler`` to topics matching ``pattern``. Returns an unsubscribe function."""
        compiled = re.compile(fnmatch.translate(pattern))
        entry = (compiled, handler)
        with self._lock:
            self._subs.append(entry)

        def unsubscribe() -> None:
            with self._lock, contextlib.suppress(ValueError):
                self._subs.remove(entry)

        return unsubscribe

    async def wait_for(self, pattern: str, timeout: float | None = None) -> Event:
        """Await the next event matching ``pattern`` (handy for tests and flows)."""
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Event] = loop.create_future()

        def _resolve(event: Event) -> None:
            if not future.done():
                future.set_result(event)

        unsubscribe = self.subscribe(pattern, _resolve)
        try:
            return await asyncio.wait_for(future, timeout)
        finally:
            unsubscribe()

    # ---------------------------------------------------------------- publish
    def publish(self, topic: str, data: Any = None, *, retain: bool = False) -> Event:
        """Publish from any thread. Handlers run on the attached loop (or inline if none)."""
        event = Event(topic, data)
        if retain:
            with self._lock:
                self._retained[topic] = data

        loop = self._loop
        if loop is None or loop.is_closed() or threading.current_thread() is self._loop_thread:
            self._dispatch(event)
        else:
            loop.call_soon_threadsafe(self._dispatch, event)
        return event

    def retained(self, prefix: str = "") -> dict[str, Any]:
        with self._lock:
            return {k: v for k, v in self._retained.items() if k.startswith(prefix)}

    def get_retained(self, topic: str, default: Any = None) -> Any:
        with self._lock:
            return self._retained.get(topic, default)

    # --------------------------------------------------------------- internals
    def _dispatch(self, event: Event) -> None:
        with self._lock:
            handlers = [h for pattern, h in self._subs if pattern.match(event.topic)]
        for handler in handlers:
            try:
                result = handler(event)
                if inspect.isawaitable(result):
                    if self._loop is not None and not self._loop.is_closed():
                        task = self._loop.create_task(_await_logged(result, event.topic))
                        _keep(task)
                    else:
                        asyncio.run(result)  # no loop (tests): run to completion
            except Exception:
                log.exception("Handler for %s failed", event.topic)


_background: set[asyncio.Task[Any]] = set()


def _keep(task: asyncio.Task[Any]) -> None:
    _background.add(task)
    task.add_done_callback(_background.discard)


async def _await_logged(awaitable: Awaitable[None], topic: str) -> None:
    try:
        await awaitable
    except Exception:
        log.exception("Async handler for %s failed", topic)
