"""SQLite persistence for everything the mirror remembers.

One file (``data/mirror.db``), thread-safe through a re-entrant lock, with
versioned migrations. ``user_id = 0`` means "everyone / guest": shared layout,
shared notes and events that show for whoever is standing at the mirror.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

GUEST_USER_ID = 0

MIGRATIONS: list[str] = [
    # v1
    """
    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_seen TEXT,
        prefs TEXT NOT NULL DEFAULT '{}'
    );
    CREATE TABLE IF NOT EXISTS face_embeddings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        embedding TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS layouts (
        user_id INTEGER NOT NULL,
        widget TEXT NOT NULL,
        x REAL NOT NULL, y REAL NOT NULL, w REAL NOT NULL, h REAL NOT NULL,
        visible INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (user_id, widget)
    );
    CREATE TABLE IF NOT EXISTS notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        text TEXT NOT NULL,
        done INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        title TEXT NOT NULL,
        date TEXT,
        time TEXT NOT NULL,
        repeat TEXT,
        weekday TEXT,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        role TEXT NOT NULL,
        text TEXT NOT NULL,
        lang TEXT,
        created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id, id);
    CREATE TABLE IF NOT EXISTS facts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        fact TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS pairings (
        token TEXT PRIMARY KEY,
        label TEXT,
        created_at TEXT NOT NULL,
        last_used TEXT
    );
    CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS workouts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        exercise TEXT NOT NULL,
        reps INTEGER NOT NULL DEFAULT 0,
        started_at TEXT NOT NULL,
        ended_at TEXT,
        notes TEXT
    );
    """,
    # v2: alarms
    """
    CREATE TABLE IF NOT EXISTS alarms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        time TEXT NOT NULL,
        label TEXT,
        days TEXT,
        enabled INTEGER NOT NULL DEFAULT 1,
        last_fired TEXT,
        created_at TEXT NOT NULL
    );
    """,
]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = Path(path) if path != ":memory:" else None
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            if self.path:
                self._conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    # ------------------------------------------------------------------ infra
    def _migrate(self) -> None:
        with self._lock:
            version = self._conn.execute("PRAGMA user_version").fetchone()[0]
            for i, sql in enumerate(MIGRATIONS[version:], start=version + 1):
                self._conn.executescript(sql)
                self._conn.execute(f"PRAGMA user_version = {i}")
                log.info("Database migrated to version %d", i)
            self._conn.commit()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def _query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def _one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        with self._lock:
            return _row(self._conn.execute(sql, params).fetchone())

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ users
    def create_user(self, name: str, prefs: dict[str, Any] | None = None) -> dict[str, Any]:
        cur = self._exec(
            "INSERT INTO users(name, created_at, prefs) VALUES (?, ?, ?)",
            (name.strip(), _now(), json.dumps(prefs or {})),
        )
        return self.get_user(cur.lastrowid)  # type: ignore[return-value]

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        user = self._one("SELECT * FROM users WHERE id = ?", (user_id,))
        if user:
            user["prefs"] = json.loads(user["prefs"] or "{}")
        return user

    def list_users(self) -> list[dict[str, Any]]:
        users = self._query("SELECT * FROM users ORDER BY id")
        for u in users:
            u["prefs"] = json.loads(u["prefs"] or "{}")
            u["face_count"] = self._one(
                "SELECT COUNT(*) AS n FROM face_embeddings WHERE user_id = ?", (u["id"],)
            )["n"]  # type: ignore[index]
        return users

    def update_user(self, user_id: int, *, name: str | None = None, prefs: dict[str, Any] | None = None) -> None:
        if name is not None:
            self._exec("UPDATE users SET name = ? WHERE id = ?", (name.strip(), user_id))
        if prefs is not None:
            self._exec("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps(prefs), user_id))

    def touch_user(self, user_id: int) -> None:
        self._exec("UPDATE users SET last_seen = ? WHERE id = ?", (_now(), user_id))

    def delete_user(self, user_id: int) -> None:
        self._exec("DELETE FROM users WHERE id = ?", (user_id,))
        for table in ("layouts", "notes", "events", "messages", "facts", "workouts"):
            self._exec(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))

    # ------------------------------------------------------------------ faces
    def add_face_embedding(self, user_id: int, embedding: list[float]) -> int:
        cur = self._exec(
            "INSERT INTO face_embeddings(user_id, embedding, created_at) VALUES (?, ?, ?)",
            (user_id, json.dumps([float(x) for x in embedding]), _now()),
        )
        return cur.lastrowid  # type: ignore[return-value]

    def all_face_embeddings(self) -> list[tuple[int, str, list[float]]]:
        rows = self._query(
            "SELECT f.user_id, u.name, f.embedding FROM face_embeddings f JOIN users u ON u.id = f.user_id"
        )
        return [(r["user_id"], r["name"], json.loads(r["embedding"])) for r in rows]

    def clear_face_embeddings(self, user_id: int) -> None:
        self._exec("DELETE FROM face_embeddings WHERE user_id = ?", (user_id,))

    # ---------------------------------------------------------------- layouts
    def get_layout(self, user_id: int = GUEST_USER_ID) -> dict[str, dict[str, Any]]:
        """Widget layout for a user; falls back to the shared layout for widgets they haven't moved."""
        layout: dict[str, dict[str, Any]] = {}
        for uid in (GUEST_USER_ID, user_id) if user_id != GUEST_USER_ID else (GUEST_USER_ID,):
            for r in self._query("SELECT * FROM layouts WHERE user_id = ?", (uid,)):
                layout[r["widget"]] = {
                    "x": r["x"], "y": r["y"], "w": r["w"], "h": r["h"], "visible": bool(r["visible"]),
                }
        return layout

    def save_layout(
        self, widget: str, x: float, y: float, w: float, h: float, *,
        visible: bool = True, user_id: int = GUEST_USER_ID,
    ) -> None:
        self._exec(
            """INSERT INTO layouts(user_id, widget, x, y, w, h, visible) VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id, widget) DO UPDATE SET x=excluded.x, y=excluded.y, w=excluded.w,
               h=excluded.h, visible=excluded.visible""",
            (user_id, widget, float(x), float(y), float(w), float(h), int(visible)),
        )

    def set_widget_visible(self, widget: str, visible: bool, user_id: int = GUEST_USER_ID) -> None:
        existing = self.get_layout(user_id).get(widget)
        if existing:
            self.save_layout(widget, existing["x"], existing["y"], existing["w"], existing["h"],
                             visible=visible, user_id=user_id)
        else:
            self.save_layout(widget, 0.5, 0.5, 0.2, 0.2, visible=visible, user_id=user_id)

    def reset_layout(self, user_id: int = GUEST_USER_ID) -> None:
        self._exec("DELETE FROM layouts WHERE user_id = ?", (user_id,))

    # ------------------------------------------------------------------ notes
    def list_notes(self, user_id: int | None = None, include_done: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM notes"
        params: tuple = ()
        clauses = []
        if user_id is not None:
            clauses.append("(user_id = ? OR user_id = 0)")
            params += (user_id,)
        if not include_done:
            clauses.append("done = 0")
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY done, id DESC"
        notes = self._query(sql, params)
        for n in notes:
            n["done"] = bool(n["done"])
        return notes

    def add_note(self, text: str, user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        cur = self._exec(
            "INSERT INTO notes(user_id, text, created_at) VALUES (?, ?, ?)", (user_id, text.strip(), _now())
        )
        note = self._one("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,))
        note["done"] = bool(note["done"])  # type: ignore[index]
        return note  # type: ignore[return-value]

    def set_note_done(self, note_id: int, done: bool) -> None:
        self._exec("UPDATE notes SET done = ? WHERE id = ?", (int(done), note_id))

    def delete_note(self, note_id: int) -> None:
        self._exec("DELETE FROM notes WHERE id = ?", (note_id,))

    def clear_notes(self, user_id: int = GUEST_USER_ID) -> None:
        self._exec("DELETE FROM notes WHERE user_id = ?", (user_id,))

    # ----------------------------------------------------------------- events
    def list_events(self, user_id: int | None = None) -> list[dict[str, Any]]:
        if user_id is None:
            return self._query("SELECT * FROM events ORDER BY date, time")
        return self._query(
            "SELECT * FROM events WHERE user_id = ? OR user_id = 0 ORDER BY date, time", (user_id,)
        )

    def add_event(
        self, title: str, time: str, *, date: str | None = None, repeat: str | None = None,
        weekday: str | None = None, user_id: int = GUEST_USER_ID,
    ) -> dict[str, Any]:
        cur = self._exec(
            "INSERT INTO events(user_id, title, date, time, repeat, weekday, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, title.strip(), date, time, repeat, weekday, _now()),
        )
        return self._one("SELECT * FROM events WHERE id = ?", (cur.lastrowid,))  # type: ignore[return-value]

    def delete_event(self, event_id: int) -> None:
        self._exec("DELETE FROM events WHERE id = ?", (event_id,))

    # --------------------------------------------------------------- messages
    def add_message(self, user_id: int, role: str, text: str, lang: str | None = None) -> None:
        self._exec(
            "INSERT INTO messages(user_id, role, text, lang, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, role, text, lang, _now()),
        )

    def recent_messages(self, user_id: int, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._query(
            "SELECT * FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
        )
        return list(reversed(rows))

    def clear_messages(self, user_id: int) -> None:
        self._exec("DELETE FROM messages WHERE user_id = ?", (user_id,))

    # ------------------------------------------------------------------ facts
    def add_fact(self, user_id: int, fact: str) -> dict[str, Any]:
        cur = self._exec(
            "INSERT INTO facts(user_id, fact, created_at) VALUES (?, ?, ?)", (user_id, fact.strip(), _now())
        )
        return self._one("SELECT * FROM facts WHERE id = ?", (cur.lastrowid,))  # type: ignore[return-value]

    def list_facts(self, user_id: int, limit: int = 50) -> list[dict[str, Any]]:
        return self._query("SELECT * FROM facts WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit))

    def delete_fact(self, fact_id: int) -> None:
        self._exec("DELETE FROM facts WHERE id = ?", (fact_id,))

    # --------------------------------------------------------------- pairings
    def create_pairing(self, token: str, label: str | None = None) -> dict[str, Any]:
        self._exec("INSERT INTO pairings(token, label, created_at) VALUES (?, ?, ?)", (token, label, _now()))
        return self.get_pairing(token)  # type: ignore[return-value]

    def get_pairing(self, token: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM pairings WHERE token = ?", (token,))

    def touch_pairing(self, token: str) -> None:
        self._exec("UPDATE pairings SET last_used = ? WHERE token = ?", (_now(), token))

    def list_pairings(self) -> list[dict[str, Any]]:
        return self._query("SELECT * FROM pairings ORDER BY created_at")

    def delete_pairing(self, token: str) -> None:
        self._exec("DELETE FROM pairings WHERE token = ?", (token,))

    # --------------------------------------------------------------- settings
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self._exec(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    # --------------------------------------------------------------- workouts
    def add_workout(
        self, user_id: int, exercise: str, reps: int, started_at: str, ended_at: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        cur = self._exec(
            "INSERT INTO workouts(user_id, exercise, reps, started_at, ended_at, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, exercise, int(reps), started_at, ended_at, notes),
        )
        return self._one("SELECT * FROM workouts WHERE id = ?", (cur.lastrowid,))  # type: ignore[return-value]

    def list_workouts(self, user_id: int, limit: int = 30) -> list[dict[str, Any]]:
        return self._query(
            "SELECT * FROM workouts WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
        )

    # ----------------------------------------------------------------- alarms
    @staticmethod
    def _alarm_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        row["days"] = json.loads(row["days"]) if row.get("days") else None
        row["enabled"] = bool(row["enabled"])
        return row

    def list_alarms(self, user_id: int | None = None) -> list[dict[str, Any]]:
        if user_id is None:
            rows = self._query("SELECT * FROM alarms ORDER BY time")
        else:
            rows = self._query("SELECT * FROM alarms WHERE user_id = ? OR user_id = 0 ORDER BY time", (user_id,))
        return [self._alarm_row(r) for r in rows]  # type: ignore[misc]

    def get_alarm(self, alarm_id: int) -> dict[str, Any] | None:
        return self._alarm_row(self._one("SELECT * FROM alarms WHERE id = ?", (alarm_id,)))

    def add_alarm(self, time: str, *, label: str | None = None, days: list[str] | None = None,
                  user_id: int = GUEST_USER_ID) -> dict[str, Any]:
        cur = self._exec(
            "INSERT INTO alarms(user_id, time, label, days, enabled, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (user_id, time, label, json.dumps(days) if days else None, _now()),
        )
        return self.get_alarm(cur.lastrowid)  # type: ignore[return-value]

    def update_alarm(self, alarm_id: int, **fields: Any) -> dict[str, Any] | None:
        allowed = {"time", "label", "days", "enabled", "last_fired"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if "days" in updates:
            updates["days"] = json.dumps(updates["days"]) if updates["days"] else None
        if "enabled" in updates:
            updates["enabled"] = int(bool(updates["enabled"]))
        if updates:
            sets = ", ".join(f"{k} = ?" for k in updates)
            self._exec(f"UPDATE alarms SET {sets} WHERE id = ?", (*updates.values(), alarm_id))
        return self.get_alarm(alarm_id)

    def mark_alarm_fired(self, alarm_id: int, stamp: str) -> None:
        self._exec("UPDATE alarms SET last_fired = ? WHERE id = ?", (stamp, alarm_id))

    def delete_alarm(self, alarm_id: int) -> None:
        self._exec("DELETE FROM alarms WHERE id = ?", (alarm_id,))
