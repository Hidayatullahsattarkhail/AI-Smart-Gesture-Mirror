"""REST coverage for the music and alarm endpoints."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from mirror.app import Engine
from mirror.core.config import Settings
from mirror.core.store import Store


@pytest.fixture
def engine(tmp_path):
    settings = Settings()
    settings.ai.provider = "none"
    settings.music.folder = str(tmp_path / "music")
    eng = Engine(settings, enable_camera=False, enable_voice=False, open_browser=False, store=Store(":memory:"))
    eng.alarms._speaker = None  # no tone thread in tests
    yield eng
    eng.store.close()


@pytest.fixture
def client(engine):
    with TestClient(engine.app) as c:
        yield c


def test_music_endpoints_without_library(client):
    state = client.get("/api/music").json()
    assert state["state"] == "stopped" and state["library_count"] == 0 and state["spotify_configured"] is False
    r = client.post("/api/music/play", json={})
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["reason"] == "no_music"
    assert client.put("/api/music/volume", json={"volume": 25}).json()["state"]["volume"] == 25
    assert client.post("/api/music/pause").json()["ok"] is True
    assert client.post("/api/music/bogus").status_code == 404
    auth = client.get("/api/music/spotify/auth").json()
    assert auth["configured"] is False and auth["url"] is None and "/api/music/spotify/callback" in auth["redirect_uri"]
    assert client.get("/api/music/library").json() == []
    r = client.post("/api/say", json={"text": "play some music"})
    assert "couldn't find any music" in r.json()["text"]
    r = client.post("/api/say", json={"text": "گانا چلاؤ"})
    assert r.json()["lang"] == "ur" and "Spotify" in r.json()["text"]


def test_alarm_and_timer_endpoints(client):
    r = client.post("/api/alarms", json={"time": "7:30 AM", "label": "Gym", "days": ["Mon", "wed"]})
    assert r.status_code == 201 and r.json()["time"] == "07:30" and r.json()["days"] == ["mon", "wed"]
    alarm_id = r.json()["id"]
    assert client.post("/api/alarms", json={"time": "soon"}).status_code == 400
    data = client.get("/api/alarms").json()
    assert data["alarms"][0]["next_fire"] and data["ringing"] is None
    r = client.patch(f"/api/alarms/{alarm_id}", json={"enabled": False, "time": "8:00 PM"})
    assert r.json()["enabled"] is False and r.json()["time"] == "20:00"
    assert client.patch("/api/alarms/999", json={"enabled": True}).status_code == 404

    r = client.post("/api/timers", json={"seconds": 600, "label": "tea"})
    assert r.status_code == 201 and r.json()["label"] == "tea"
    timer_id = r.json()["id"]
    assert client.get("/api/alarms").json()["timers"][0]["remaining"] <= 600
    assert client.post("/api/alarms/snooze", json={}).status_code == 409   # nothing ringing
    assert client.delete(f"/api/timers/{timer_id}").json()["ok"] is True
    assert client.delete(f"/api/timers/{timer_id}").json()["ok"] is False
    client.delete(f"/api/alarms/{alarm_id}")
    assert client.get("/api/alarms").json()["alarms"] == []


def test_voice_alarm_flow_and_stop_dismisses(client, engine):
    r = client.post("/api/say", json={"text": "set an alarm for 6:45 am on weekdays"})
    assert r.json()["text"].startswith("Alarm set for 6:45 AM, on weekdays")
    r = client.post("/api/say", json={"text": "صبح ساڑھے سات بجے الارم لگاؤ"})
    assert r.json()["lang"] == "ur" and "7:30" in r.json()["text"]
    r = client.post("/api/say", json={"text": "what alarms do i have"})
    assert "2 alarms" in r.json()["text"]
    r = client.post("/api/say", json={"text": "remind me in 10 minutes to check the oven"})
    assert "check the oven" in r.json()["text"] and "10 minutes" in r.json()["text"]
    r = client.post("/api/say", json={"text": "cancel the timer"})
    assert r.json()["text"] == "Timer cancelled."
    r = client.post("/api/say", json={"text": "cancel the alarm"})
    assert r.json()["text"].startswith("Cancelled your")

    # a due timer rings on the next scheduler check; saying "stop" dismisses it
    tid = client.post("/api/timers", json={"seconds": 1}).json()["id"]
    engine.alarms.timers[tid]["ends_at"] -= 5
    engine.alarms.check(datetime.now())
    assert client.get("/api/alarms").json()["ringing"]["kind"] == "timer"
    r = client.post("/api/say", json={"text": "stop"})
    assert r.json()["actions"] == [{"action": "stop_speaking"}]
    assert client.get("/api/alarms").json()["ringing"] is None

    # snooze through REST while ringing
    tid = client.post("/api/timers", json={"seconds": 1, "label": "eggs"}).json()["id"]
    engine.alarms.timers[tid]["ends_at"] -= 5
    engine.alarms.check(datetime.now())
    r = client.post("/api/alarms/snooze", json={"minutes": 3})
    assert r.status_code == 200 and r.json()["minutes"] == 3
    assert client.get("/api/alarms").json()["snoozed"][0]["label"] == "eggs"
    assert client.post("/api/alarms/dismiss").json()["dismissed"] is False
