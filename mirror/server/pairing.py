"""Pairing phones with the mirror.

The kiosk shows a QR code that opens ``http://<mirror-ip>:<port>/app?pair=<code>``.
The phone claims the short-lived code and receives a long-lived bearer token.
"""

from __future__ import annotations

import secrets
import socket
import time
from typing import Any

from mirror.core.store import Store


def lan_ip() -> str:
    """Best-effort LAN address (no packets are sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class PairingManager:
    CODE_TTL = 10 * 60

    def __init__(self, store: Store, port: int) -> None:
        self.store = store
        self.port = port
        self._codes: dict[str, float] = {}

    def new_code(self) -> dict[str, Any]:
        self._prune()
        code = f"{secrets.randbelow(900000) + 100000}"
        expires = time.time() + self.CODE_TTL
        self._codes[code] = expires
        return {"code": code, "url": f"http://{lan_ip()}:{self.port}/app?pair={code}", "expires_at": expires}

    def claim(self, code: str, label: str | None = None) -> dict[str, Any] | None:
        self._prune()
        if code not in self._codes:
            return None
        del self._codes[code]
        token = secrets.token_urlsafe(24)
        return self.store.create_pairing(token, (label or "Phone").strip()[:60])

    def validate(self, token: str | None) -> bool:
        if not token:
            return False
        pairing = self.store.get_pairing(token)
        if pairing:
            self.store.touch_pairing(token)
            return True
        return False

    def devices(self) -> list[dict[str, Any]]:
        return [
            {"token": p["token"][:6] + "…", "full_token": p["token"], "label": p["label"],
             "created_at": p["created_at"], "last_used": p["last_used"]}
            for p in self.store.list_pairings()
        ]

    def paired_count(self) -> int:
        return len(self.store.list_pairings())

    def revoke(self, token: str) -> None:
        self.store.delete_pairing(token)

    def _prune(self) -> None:
        now = time.time()
        self._codes = {c: exp for c, exp in self._codes.items() if exp > now}
