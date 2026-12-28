"""Long-term memory: distil durable facts about a person from conversations.

After an open-ended exchange the model is asked, cheaply, whether anything
worth remembering was said ("my daughter is called Sara", "I fly to Dubai on
Friday", "I don't drink coffee"). Facts are stored per user and fed back
into the assistant's system prompt.
"""

from __future__ import annotations

import asyncio
import logging
import re

from mirror.ai.providers import LLMProvider
from mirror.core.store import GUEST_USER_ID, Store

log = logging.getLogger(__name__)

EXTRACT_SYSTEM = (
    "You extract durable personal facts from a short conversation between a user and their smart mirror. "
    "Only keep facts useful for future conversations: names of people, preferences, routines, plans with dates, "
    "health or diet notes, work details. Ignore small talk, questions, weather, and anything already obvious. "
    "Write each fact as one short sentence in English starting with 'User', one per line. "
    "If there is nothing worth remembering, answer exactly NONE."
)

MAX_FACTS = 60


def parse_facts(text: str) -> list[str]:
    facts = []
    for line in text.splitlines():
        line = re.sub(r"^[\s\-\*\d\.\)]+", "", line).strip()
        if not line or line.upper() == "NONE" or len(line) < 8 or len(line) > 200:
            continue
        facts.append(line)
    return facts[:5]


class MemoryExtractor:
    def __init__(self, provider: LLMProvider | None, store: Store) -> None:
        self.provider = provider
        self.store = store

    def should_consider(self, user_id: int, user_text: str, source: str) -> bool:
        if user_id == GUEST_USER_ID or not self.provider or not self.provider.available:
            return False
        if source != "llm":
            return False
        return len(user_text.split()) >= 4

    async def extract(self, user_id: int, user_text: str, assistant_text: str) -> list[str]:
        """Ask the model for facts and store the new ones. Returns the facts added."""
        convo = f"User: {user_text}\nMirror: {assistant_text}"
        try:
            raw = await asyncio.to_thread(self.provider.complete, [{"role": "user", "content": convo}], EXTRACT_SYSTEM)  # type: ignore[union-attr]
        except Exception as e:
            log.debug("memory extraction failed: %s", e)
            return []
        new = parse_facts(raw)
        if not new:
            return []
        existing = {f["fact"].strip().lower() for f in self.store.list_facts(user_id, limit=MAX_FACTS)}
        added = []
        for fact in new:
            if fact.lower() in existing:
                continue
            self.store.add_fact(user_id, fact)
            added.append(fact)
        # keep the list bounded
        facts = self.store.list_facts(user_id, limit=MAX_FACTS + 20)
        for old in facts[MAX_FACTS:]:
            self.store.delete_fact(old["id"])
        if added:
            log.info("Remembered %d fact(s) for user %d", len(added), user_id)
        return added
