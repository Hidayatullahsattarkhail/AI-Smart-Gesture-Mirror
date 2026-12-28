"""REST coverage for fitness, facts, workouts and profile endpoints."""

import pytest
from fastapi.testclient import TestClient

from mirror.app import Engine
from mirror.core.config import Settings
from mirror.core.store import Store


@pytest.fixture
def engine():
    settings = Settings()
    settings.ai.provider = "none"
    eng = Engine(settings, enable_camera=False, enable_voice=False, open_browser=False, store=Store(":memory:"))
    yield eng
    eng.store.close()


@pytest.fixture
def client(engine):
    with TestClient(engine.app) as c:
        yield c


def test_fitness_rest_and_voice(client, engine):
    state = client.get("/api/fitness").json()
    assert state["active"] is False and {"squat", "plank", "pushup"} <= {e["key"] for e in state["exercises"]}
    r = client.post("/api/fitness/start", json={"exercise": "squat", "target": 10})
    assert r.status_code == 200 and r.json()["active"] and r.json()["target"] == 10
    assert client.post("/api/fitness/start", json={"exercise": "yoga"}).status_code == 400
    r = client.post("/api/fitness/stop")
    assert r.json()["exercise"] == "squat" and "summary" in r.json()
    assert client.post("/api/fitness/stop").json() == {"active": False}
    assert client.get("/api/fitness/history").json()[0]["exercise"] == "squat"

    r = client.post("/api/say", json={"text": "let's do 15 push ups"})
    assert r.json()["text"].startswith("15 push-ups") and engine.fitness.active
    r = client.post("/api/say", json={"text": "how many so far"})
    assert r.json()["text"].startswith("0 push-ups so far")
    r = client.post("/api/say", json={"text": "stop the workout"})
    assert r.json()["text"].startswith("Great work") and not engine.fitness.active
    r = client.post("/api/say", json={"text": "اسکواٹس شروع کرو"})
    assert r.json()["lang"] == "ur" and engine.fitness.active and engine.fitness.lang == "ur"
    client.post("/api/fitness/stop")
    r = client.post("/api/say", json={"text": "start a workout"})
    assert "Which exercise" in r.json()["text"]


def test_profile_facts_and_workouts(client):
    user = client.post("/api/users", json={"name": "Hidayat"}).json()
    uid = user["id"]
    assert client.get(f"/api/users/{uid}").json()["face_count"] == 0
    r = client.post(f"/api/users/{uid}/facts", json={"fact": "User's daughter is called Sara."})
    assert r.status_code == 201
    facts = client.get(f"/api/users/{uid}/facts").json()
    assert facts[0]["fact"].startswith("User's daughter")
    client.delete(f"/api/users/{uid}/facts/{facts[0]['id']}")
    assert client.get(f"/api/users/{uid}/facts").json() == []
    assert client.post("/api/users/999/facts", json={"fact": "nothing here"}).status_code == 404
    r = client.patch(f"/api/users/{uid}", json={"prefs": {"lang": "ur"}})
    assert r.json()["prefs"] == {"lang": "ur"}
    assert client.get(f"/api/users/{uid}/workouts").json() == []
    assert client.get(f"/api/users/{uid}/faces").json() == {"user_id": uid, "face_count": 0, "enrolment": None}
    assert client.post(f"/api/users/{uid}/faces", json={}).status_code == 409  # no camera running
    assert client.get("/api/vision/state").json()["camera"] is False
