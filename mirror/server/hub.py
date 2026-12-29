"""WebSocket hub: fans bus events out to connected browsers and routes their messages back.

Frames are JSON objects with a ``type`` field; see docs/ROADMAP.md §2.3 for the
protocol. Cursor frames (``vision.cursor``) are coalesced per client so a slow
network never builds a backlog: only the latest position is ever waiting.
"""

from __future__ import annotations

import asyncio
import fnmatch
import logging
import re
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from mirror.core.bus import Event, EventBus

log = logging.getLogger(__name__)

CURSOR_TOPIC = "vision.cursor"
MAX_OUTBOX = 500

MessageHandler = Callable[["Client", dict[str, Any]], Awaitable[None]]


class Client:
    def __init__(self, ws: WebSocket, role: str, user_id: int = 0) -> None:
        self.ws = ws
        self.role = role
        self.user_id = user_id
        self.patterns: list[re.Pattern[str]] = [re.compile(fnmatch.translate("*"))]
        self.outbox: deque[dict[str, Any]] = deque()
        self.cursor_pending: dict[str, Any] | None = None
        self.wake = asyncio.Event()
        self.closed = False

    def wants(self, topic: str) -> bool:
        return any(p.match(topic) for p in self.patterns)

    def set_topics(self, topics: list[str]) -> None:
        self.patterns = [re.compile(fnmatch.translate(t)) for t in topics] or self.patterns

    def push(self, frame: dict[str, Any]) -> None:
        if self.closed:
            return
        if frame.get("type") == "event" and frame.get("topic") == CURSOR_TOPIC:
            self.cursor_pending = frame
        else:
            if len(self.outbox) >= MAX_OUTBOX:
                self.outbox.popleft()
            self.outbox.append(frame)
        self.wake.set()


class Hub:
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.clients: set[Client] = set()
        self.handlers: dict[str, MessageHandler] = {}
        bus.subscribe("*", self._on_event)

    # ---------------------------------------------------------------- wiring
    def on(self, message_type: str, handler: MessageHandler) -> None:
        self.handlers[message_type] = handler

    def _on_event(self, event: Event) -> None:
        frame = event.to_dict()
        for client in list(self.clients):
            if client.wants(event.topic):
                client.push(frame)

    # ------------------------------------------------------------ broadcast
    def broadcast(self, frame: dict[str, Any], *, role: str | None = None, exclude: Client | None = None) -> None:
        for client in list(self.clients):
            if client is exclude or (role and client.role != role):
                continue
            client.push(frame)

    def count(self, role: str | None = None) -> int:
        return sum(1 for c in self.clients if role is None or c.role == role)

    # ------------------------------------------------------------ connection
    async def serve(self, ws: WebSocket, role: str, hello: dict[str, Any], user_id: int = 0) -> None:
        """Run one client connection until it closes."""
        await ws.accept()
        client = Client(ws, role, user_id)
        self.clients.add(client)
        log.info("WebSocket %s connected (%d clients)", role, len(self.clients))

        client.push({"type": "hello", "role": role, **hello})
        client.push({"type": "snapshot", "retained": self.bus.retained()})

        sender = asyncio.create_task(self._sender(client))
        try:
            while True:
                raw = await ws.receive_json()
                if not isinstance(raw, dict):
                    continue
                await self._handle(client, raw)
        except WebSocketDisconnect:
            pass
        except Exception as e:
            log.debug("WebSocket %s closed: %s", role, e)
        finally:
            client.closed = True
            client.wake.set()
            sender.cancel()
            self.clients.discard(client)
            log.info("WebSocket %s disconnected (%d clients)", role, len(self.clients))

    async def _sender(self, client: Client) -> None:
        try:
            while not client.closed:
                await client.wake.wait()
                client.wake.clear()
                while client.outbox:
                    await client.ws.send_json(client.outbox.popleft())
                if client.cursor_pending is not None:
                    frame, client.cursor_pending = client.cursor_pending, None
                    await client.ws.send_json(frame)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.debug("Sender for %s stopped: %s", client.role, e)
            client.closed = True

    async def _handle(self, client: Client, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "ping":
            client.push({"type": "pong"})
            return
        if kind == "subscribe":
            topics = msg.get("topics") or ["*"]
            client.set_topics([str(t) for t in topics])
            return
        handler = self.handlers.get(str(kind))
        if handler is None:
            client.push({"type": "error", "message": f"unknown message type {kind!r}"})
            return
        try:
            await handler(client, msg)
        except Exception as e:
            log.exception("Error handling %s", kind)
            client.push({"type": "error", "message": str(e)})
