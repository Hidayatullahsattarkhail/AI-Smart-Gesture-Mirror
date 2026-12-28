"""REST + WebSocket tests against the real FastAPI app with an in-memory store."""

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


@pytest.fixture
def remote(engine):
    """A client that looks like a phone on the LAN (not loopback)."""
    with TestClient(engine.app, client=("192.168.1.42", 51000)) as c:
        yield c


def test_status_and_not_built_page(client, monkeypatch, tmp_path):
    import mirror.server.app as server_app

    r = client.get("/api/status")
    assert r.status_code == 200 and r.json()["version"] and r.json()["ai"] is False
    monkeypatch.setattr(server_app, "STATIC_DIR", tmp_path / "missing")
    r = client.get("/")
    assert r.status_code == 200 and "not been built" in r.text
    assert client.get("/api/nope").status_code == 404


def test_spa_serves_built_ui_with_fallback(client, monkeypatch, tmp_path):
    import mirror.server.app as server_app

    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html><div id='root'></div></html>")
    (static / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setattr(server_app, "STATIC_DIR", static)
    assert "root" in client.get("/").text
    assert "root" in client.get("/app").text                       # SPA fallback for client routes
    r = client.get("/assets/app.js")
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
    assert client.get("/api/missing").status_code == 404
    assert "root" in client.get("/../../etc/passwd").text          # traversal attempt falls back to index


def test_notes_rest(client):
    assert client.get("/api/notes").json() == []
    r = client.post("/api/notes", json={"text": "buy milk"})
    assert r.status_code == 201
    note_id = r.json()["id"]
    client.patch(f"/api/notes/{note_id}", json={"done": True})
    notes = client.get("/api/notes").json()
    assert notes[0]["done"] is True
    client.delete(f"/api/notes/{note_id}")
    assert client.get("/api/notes").json() == []
    assert client.post("/api/notes", json={"text": ""}).status_code == 422


def test_events_rest(client):
    r = client.post("/api/events", json={"title": "Standup", "time": "9:30 PM", "repeat": "daily"})
    assert r.status_code == 201 and r.json()["time"] == "21:30"
    data = client.get("/api/events").json()
    assert data["events"][0]["title"] == "Standup"
    assert data["upcoming"][0]["when"].endswith("21:30")
    assert client.post("/api/events", json={"title": "x", "time": "soon"}).status_code == 400
    client.delete(f"/api/events/{r.json()['id']}")
    assert client.get("/api/events").json()["events"] == []


def test_layout_and_settings(client):
    layout = client.get("/api/layout").json()["widgets"]
    assert set(layout) >= {"clock", "weather", "news", "calendar", "notes", "motivation"}
    r = client.put("/api/layout", json={"widgets": {"clock": {"x": 0.5, "y": 0.4}, "bogus": {"x": 0}}})
    assert r.json()["widgets"]["clock"]["x"] == 0.5 and "bogus" not in r.json()["widgets"]
    r = client.put("/api/layout", json={"widgets": {"news": {"visible": False}}})
    assert r.json()["widgets"]["news"]["visible"] is False
    client.post("/api/layout/reset")
    assert client.get("/api/layout").json()["widgets"]["clock"]["x"] == 0.04
    r = client.put("/api/settings", json={"theme": "ember", "language": "ur"})
    assert r.json()["theme"] == "ember" and r.json()["language"] == "ur"
    assert client.get("/api/settings").json()["theme"] == "ember"
    # disabling a widget through settings hides it in the layout
    client.put("/api/settings", json={"widgets": ["clock", "weather"]})
    assert client.get("/api/layout").json()["widgets"]["news"]["visible"] is False


def test_pairing_flow(client, remote):
    assert remote.get("/api/notes").status_code == 401
    assert remote.get("/api/pair/code").status_code == 403
    code = client.get("/api/pair/code").json()
    assert code["url"].endswith(f"/app?pair={code['code']}")
    assert remote.post("/api/pair/claim", json={"code": "000000"}).status_code == 400
    r = remote.post("/api/pair/claim", json={"code": code["code"], "label": "Hidayat's phone"})
    assert r.status_code == 200
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert remote.get("/api/notes", headers=headers).status_code == 200
    devices = client.get("/api/pair/devices").json()
    assert devices[0]["label"] == "Hidayat's phone" and "full_token" not in devices[0]
    assert client.get("/api/status").json()["paired_devices"] == 1
    remote.delete(f"/api/pair/devices/{token}", headers=headers)
    assert remote.get("/api/notes", headers=headers).status_code == 401


def test_say_builtin_english_and_urdu(client):
    r = client.post("/api/say", json={"text": "what time is it"})
    assert r.status_code == 200 and r.json()["text"].startswith("It is") and r.json()["lang"] == "en"
    r = client.post("/api/say", json={"text": "موسم کیسا ہے"})
    assert r.json()["lang"] == "ur" and "موسم" in r.json()["text"]
    r = client.post("/api/say", json={"text": "add note call the plumber"})
    assert r.json()["display"].endswith("call the plumber")
    assert client.get("/api/notes").json()[0]["text"] == "call the plumber"
    r = client.post("/api/say", json={"text": "tell me a joke"})
    assert r.json()["source"] == "none"  # no LLM configured → polite fallback


def test_websocket_protocol(client, engine):
    with client.websocket_connect("/ws?role=kiosk") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["role"] == "kiosk"
        assert "clock" in hello["layout"] and hello["settings"]["theme"] == "aurora"
        assert hello["pairing"]["paired_devices"] == 0
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot" and "data.notes" in snapshot["retained"]

        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"

        ws.send_json({"type": "say", "text": "what's the date"})
        seen = {}
        for _ in range(12):
            frame = ws.receive_json()
            if frame["type"] == "event":
                seen[frame["topic"]] = frame["data"]
            if "assistant.reply" in seen and seen.get("voice.state", {}).get("state") == "idle":
                break
        assert seen["voice.transcript"]["text"] == "what's the date"
        assert seen["assistant.reply"]["text"].startswith("Today is")
        assert seen["ui.command"]["action"] == "focus_widget"

        ws.send_json({"type": "layout.save", "widget": "clock", "x": 0.9, "y": 0.9, "w": 0.3, "h": 0.2})
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
        saved = engine.layout()["clock"]
        assert saved["x"] == pytest.approx(0.7) and saved["y"] == pytest.approx(0.8)  # clamped on-screen

        ws.send_json({"type": "command", "action": "set_theme", "theme": "mono"})
        frames = [ws.receive_json() for _ in range(2)]
        kinds = {f["type"] for f in frames}
        assert "settings" in kinds
        assert engine.ui_settings()["theme"] == "mono"

        ws.send_json({"type": "bogus"})
        kinds = []
        for _ in range(4):  # skip the still-queued event frames, stop at the error
            kinds.append(ws.receive_json()["type"])
            if kinds[-1] == "error":
                break
        assert kinds[-1] == "error"


def test_websocket_requires_pairing_from_lan(remote):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with remote.websocket_connect("/ws?role=companion"):
            pass


def test_layout_broadcast_to_other_clients(client):
    with client.websocket_connect("/ws?role=kiosk") as a, client.websocket_connect("/ws?role=companion") as b:
        for ws in (a, b):
            ws.receive_json()  # hello
            ws.receive_json()  # snapshot
        a.send_json({"type": "layout.save", "widget": "notes", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2})
        frame = b.receive_json()
        assert frame["type"] == "layout" and frame["widgets"]["notes"]["x"] == pytest.approx(0.1)
