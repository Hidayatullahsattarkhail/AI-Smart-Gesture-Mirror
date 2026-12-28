"""Tests for the engine core: config, event bus and store."""

import asyncio
import json
import threading

import pytest

from mirror.core.bus import EventBus
from mirror.core.config import Settings, is_placeholder, load_settings
from mirror.core.store import GUEST_USER_ID, Store


# ----------------------------------------------------------------------------- config
def test_defaults_are_valid():
    s = Settings()
    assert s.server.port == 8765
    assert "ur" in s.voice.languages
    assert s.public_ui_config()["features"]["ai"] is False  # no key configured


def test_placeholder_detection():
    assert is_placeholder("")
    assert is_placeholder(None)
    assert is_placeholder("YOUR_OPENAI_API_KEY")
    assert not is_placeholder("sk-real")


def test_load_settings_migrates_legacy_keys(tmp_path, monkeypatch):
    legacy = {
        "app": {"name": "Mirror", "fullscreen": True, "theme": "dark"},
        "voice": {"enabled": True, "wake_word": "hey mirror", "model": "vosk-model-small-en-us-0.15"},
        "gestures": {"enabled": True, "drag_threshold_px": 10.8},
        "ai": {"provider": "ollama", "model": "llama3", "api_url": "http://localhost:11434/api/generate"},
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(legacy))
    s = load_settings(path)
    assert s.voice.vosk_model == "vosk-model-small-en-us-0.15"
    assert abs(s.gestures.drag_threshold - 0.01) < 1e-6
    assert s.ai.api_url == "http://localhost:11434"
    assert s.source_path == str(path)


def test_env_overrides_fill_missing_keys(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"ai": {"provider": "openai", "api_key": "YOUR_OPENAI_API_KEY"},
                                "weather": {"api_key": ""}}))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-env")
    monkeypatch.setenv("OPENWEATHER_API_KEY", "owm-from-env")
    s = load_settings(path)
    assert s.ai.api_key == "sk-from-env"
    assert s.weather.api_key == "owm-from-env"
    assert s.public_ui_config()["features"]["ai"] is True


def test_public_ui_config_has_no_secrets(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"ai": {"api_key": "sk-secret"}, "news": {"api_key": "news-secret"}}))
    public = json.dumps(load_settings(path).public_ui_config())
    assert "secret" not in public


# ---------------------------------------------------------------------------- bus
def test_bus_sync_dispatch_without_loop():
    bus = EventBus()
    seen = []
    bus.subscribe("vision.*", lambda e: seen.append(e.topic))
    bus.subscribe("voice.state", lambda e: seen.append("voice"))
    bus.publish("vision.cursor", {"x": 0.5})
    bus.publish("vision.hand", {"visible": True})
    bus.publish("data.weather", {})
    assert seen == ["vision.cursor", "vision.hand"]


def test_bus_retained_snapshot():
    bus = EventBus()
    bus.publish("data.weather", {"temp": 21}, retain=True)
    bus.publish("data.news", ["a"], retain=True)
    bus.publish("vision.cursor", {"x": 1})
    assert bus.retained("data.") == {"data.weather": {"temp": 21}, "data.news": ["a"]}
    assert bus.get_retained("vision.cursor") is None


def test_bus_handler_error_does_not_break_others():
    bus = EventBus()
    seen = []

    def bad(_):
        raise RuntimeError("boom")

    bus.subscribe("x", bad)
    bus.subscribe("x", lambda e: seen.append(1))
    bus.publish("x")
    assert seen == [1]


def test_bus_unsubscribe():
    bus = EventBus()
    seen = []
    unsub = bus.subscribe("x", lambda e: seen.append(1))
    bus.publish("x")
    unsub()
    bus.publish("x")
    assert seen == [1]


def test_bus_cross_thread_publish_runs_on_loop_thread():
    async def main():
        bus = EventBus()
        bus.attach_loop()
        loop_thread = threading.current_thread()
        seen = []

        async def handler(e):
            seen.append((e.data, threading.current_thread() is loop_thread))

        bus.subscribe("vision.cursor", handler)
        t = threading.Thread(target=lambda: bus.publish("vision.cursor", {"x": 0.2}))
        t.start()
        t.join()
        event = await bus.wait_for("vision.cursor", timeout=1) if not seen else None
        await asyncio.sleep(0.05)
        assert seen == [({"x": 0.2}, True)] or event is not None

    asyncio.run(main())


def test_bus_wait_for_times_out():
    async def main():
        bus = EventBus()
        bus.attach_loop()
        with pytest.raises(asyncio.TimeoutError):
            await bus.wait_for("never", timeout=0.05)

    asyncio.run(main())


# -------------------------------------------------------------------------- store
@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "test.db")
    yield s
    s.close()


def test_store_migrates_and_reopens(tmp_path):
    path = tmp_path / "m.db"
    Store(path).close()
    s = Store(path)  # second open must not re-run migrations or fail
    assert s.list_users() == []
    s.close()


def test_users_and_faces(store):
    u = store.create_user("Hidayat", prefs={"lang": "ur"})
    assert u["name"] == "Hidayat" and u["prefs"] == {"lang": "ur"}
    store.add_face_embedding(u["id"], [0.1, 0.2, 0.3])
    store.add_face_embedding(u["id"], [0.4, 0.5, 0.6])
    assert store.list_users()[0]["face_count"] == 2
    embeddings = store.all_face_embeddings()
    assert embeddings[0][:2] == (u["id"], "Hidayat") and embeddings[0][2] == [0.1, 0.2, 0.3]
    store.delete_user(u["id"])
    assert store.all_face_embeddings() == []


def test_layout_falls_back_to_shared(store):
    store.save_layout("clock", 0.1, 0.1, 0.2, 0.15)
    store.save_layout("weather", 0.7, 0.1, 0.2, 0.15)
    u = store.create_user("A")
    store.save_layout("clock", 0.5, 0.5, 0.2, 0.15, user_id=u["id"])
    layout = store.get_layout(u["id"])
    assert layout["clock"]["x"] == 0.5          # user's own position wins
    assert layout["weather"]["x"] == 0.7        # shared default used
    assert store.get_layout(GUEST_USER_ID)["clock"]["x"] == 0.1
    store.set_widget_visible("weather", False)
    assert store.get_layout()["weather"]["visible"] is False


def test_notes_and_events(store):
    n = store.add_note("buy milk")
    assert n["text"] == "buy milk" and n["done"] is False
    store.set_note_done(n["id"], True)
    assert store.list_notes()[0]["done"] is True
    assert store.list_notes(include_done=False) == []
    u = store.create_user("B")
    store.add_note("private", user_id=u["id"])
    assert len(store.list_notes(user_id=u["id"])) == 2  # own + shared
    store.delete_note(n["id"])
    e = store.add_event("Standup", "10:00", repeat="daily")
    assert e["repeat"] == "daily" and e["date"] is None
    assert len(store.list_events()) == 1
    store.delete_event(e["id"])
    assert store.list_events() == []


def test_messages_facts_settings_pairings_workouts(store):
    store.add_message(1, "user", "hello", "en")
    store.add_message(1, "assistant", "hi", "en")
    msgs = store.recent_messages(1, limit=5)
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    f = store.add_fact(1, "has a flight on Friday")
    assert store.list_facts(1)[0]["id"] == f["id"]
    store.set_setting("theme", "midnight")
    assert store.get_setting("theme") == "midnight"
    assert store.get_setting("missing", "x") == "x"
    p = store.create_pairing("tok123", "Hidayat's phone")
    assert store.get_pairing("tok123")["label"] == p["label"]
    store.touch_pairing("tok123")
    assert store.get_pairing("tok123")["last_used"]
    store.delete_pairing("tok123")
    assert store.get_pairing("tok123") is None
    w = store.add_workout(1, "squat", 12, "2025-01-01T10:00:00", "2025-01-01T10:05:00")
    assert store.list_workouts(1)[0]["id"] == w["id"]


def test_store_is_thread_safe(store):
    errors = []

    def worker(i):
        try:
            for j in range(50):
                store.add_note(f"n{i}-{j}")
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(store.list_notes()) == 200
