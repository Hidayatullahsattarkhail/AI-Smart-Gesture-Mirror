"""Notes, stored in the database and mirrored to the UI as a retained topic."""

from __future__ import annotations

from typing import Any

from mirror.core.bus import EventBus
from mirror.core.store import GUEST_USER_ID, Store


class NotesService:
    TOPIC = "data.notes"

    def __init__(self, bus: EventBus, store: Store) -> None:
        self.bus = bus
        self.store = store

    async def start(self) -> None:
        self.publish()

    async def stop(self) -> None:
        return None

    def list(self, user_id: int | None = None) -> list[dict[str, Any]]:
        return self.store.list_notes(user_id)

    def add(self, text: str, user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        note = self.store.add_note(text, user_id)
        self.publish(user_id)
        return note

    def set_done(self, note_id: int, done: bool, user_id: int = GUEST_USER_ID) -> None:
        self.store.set_note_done(note_id, done)
        self.publish(user_id)

    def delete(self, note_id: int, user_id: int = GUEST_USER_ID) -> None:
        self.store.delete_note(note_id)
        self.publish(user_id)

    def payload(self, user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        return {"notes": self.store.list_notes(user_id if user_id else None)}

    def publish(self, user_id: int = GUEST_USER_ID) -> None:
        self.bus.publish(self.TOPIC, self.payload(user_id), retain=True)

    def summary(self, user_id: int = GUEST_USER_ID, limit: int = 5) -> list[str]:
        return [n["text"] for n in self.store.list_notes(user_id if user_id else None, include_done=False)[:limit]]
