"""FastAPI application: REST API for the companion, WebSocket hub, static web UI."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from mirror.server.hub import Client

if TYPE_CHECKING:
    from mirror.app import Engine

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}

WIDGETS = ["clock", "weather", "news", "calendar", "notes", "motivation", "music", "alarms"]
DEFAULT_LAYOUT: dict[str, dict[str, Any]] = {
    "clock": {"x": 0.04, "y": 0.05, "w": 0.30, "h": 0.20, "visible": True},
    "motivation": {"x": 0.30, "y": 0.04, "w": 0.40, "h": 0.08, "visible": True},
    "weather": {"x": 0.70, "y": 0.05, "w": 0.26, "h": 0.20, "visible": True},
    "calendar": {"x": 0.70, "y": 0.29, "w": 0.26, "h": 0.26, "visible": True},
    "notes": {"x": 0.70, "y": 0.58, "w": 0.26, "h": 0.22, "visible": True},
    # bottom-centre stays free for the assistant overlay
    "news": {"x": 0.04, "y": 0.78, "w": 0.36, "h": 0.16, "visible": True},
    "music": {"x": 0.04, "y": 0.30, "w": 0.30, "h": 0.17, "visible": True},
    "alarms": {"x": 0.04, "y": 0.52, "w": 0.30, "h": 0.20, "visible": True},
}


# --------------------------------------------------------------------- schemas
class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class NotePatch(BaseModel):
    done: bool | None = None
    text: str | None = Field(default=None, max_length=500)


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    time: str
    date: str | None = None
    repeat: str | None = None
    weekday: str | None = None


class LayoutIn(BaseModel):
    widgets: dict[str, dict[str, Any]]


class SettingsIn(BaseModel):
    theme: str | None = None
    language: str | None = None
    widgets: list[str] | None = None


class UserIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class UserPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    prefs: dict[str, Any] | None = None


class EnrolIn(BaseModel):
    samples: int = Field(default=5, ge=1, le=15)


class FactIn(BaseModel):
    fact: str = Field(min_length=3, max_length=200)


class SayIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    lang: str | None = None


class PairClaimIn(BaseModel):
    code: str
    label: str | None = None


class MusicPlayIn(BaseModel):
    query: str | None = Field(default=None, max_length=200)
    source: str | None = None


class VolumeIn(BaseModel):
    volume: int = Field(ge=0, le=100)


class SpotifyCodeIn(BaseModel):
    code: str = Field(min_length=4)


class AlarmIn(BaseModel):
    time: str
    label: str | None = Field(default=None, max_length=80)
    days: list[str] | None = None


class AlarmPatch(BaseModel):
    enabled: bool | None = None
    time: str | None = None
    label: str | None = None
    days: list[str] | None = None


class TimerIn(BaseModel):
    seconds: int = Field(ge=1, le=24 * 3600)
    label: str | None = Field(default=None, max_length=80)


class SnoozeIn(BaseModel):
    minutes: int | None = Field(default=None, ge=1, le=120)


class WorkoutIn(BaseModel):
    exercise: str
    target: int | None = Field(default=None, ge=1, le=500)
    lang: str | None = None


# ------------------------------------------------------------------ factory
def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title=engine.settings.app.name, version=engine.version, docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    pairing = engine.pairing
    store = engine.store
    hub = engine.hub

    # ------------------------------------------------------------- auth
    def _is_local(request: Request) -> bool:
        return bool(request.client) and request.client.host in LOOPBACK

    def _bearer(request: Request) -> str | None:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return request.query_params.get("token")

    async def require_auth(request: Request) -> None:
        if _is_local(request) or pairing.validate(_bearer(request)):
            return
        raise HTTPException(status_code=401, detail="Pair this device with the mirror first")

    async def require_local(request: Request) -> None:
        if _is_local(request) or pairing.validate(_bearer(request)):
            return
        raise HTTPException(status_code=403, detail="Only the mirror itself can request pairing codes")

    auth = Depends(require_auth)

    # ----------------------------------------------------------- status
    @app.get("/api/status")
    async def status() -> dict[str, Any]:
        return engine.status()

    @app.get("/api/config", dependencies=[auth])
    async def config() -> dict[str, Any]:
        return engine.settings.public_ui_config()

    # ---------------------------------------------------------- pairing
    @app.get("/api/pair/code", dependencies=[Depends(require_local)])
    async def pair_code() -> dict[str, Any]:
        return pairing.new_code()

    @app.post("/api/pair/claim")
    async def pair_claim(body: PairClaimIn) -> dict[str, Any]:
        result = pairing.claim(body.code.strip(), body.label)
        if not result:
            raise HTTPException(status_code=400, detail="Invalid or expired pairing code")
        hub.broadcast({"type": "pairing", "paired_devices": pairing.paired_count()})
        engine.bus.publish("ui.command", {"action": "hide_pairing"})
        engine.bus.publish("ui.command", {"action": "toast", "text": f"{result['label']} paired"})
        return {"token": result["token"], "label": result["label"]}

    @app.get("/api/pair/devices", dependencies=[auth])
    async def pair_devices() -> list[dict[str, Any]]:
        return [{k: v for k, v in d.items() if k != "full_token"} for d in pairing.devices()]

    @app.delete("/api/pair/devices/{token}", dependencies=[auth])
    async def pair_revoke(token: str) -> dict[str, Any]:
        for d in pairing.devices():
            if d["full_token"] == token or d["full_token"].startswith(token.rstrip("…")):
                pairing.revoke(d["full_token"])
        hub.broadcast({"type": "pairing", "paired_devices": pairing.paired_count()})
        return {"ok": True, "paired_devices": pairing.paired_count()}

    # ------------------------------------------------------------ notes
    @app.get("/api/notes", dependencies=[auth])
    async def notes_list() -> list[dict[str, Any]]:
        return engine.notes.list()

    @app.post("/api/notes", dependencies=[auth], status_code=201)
    async def notes_add(body: NoteIn) -> dict[str, Any]:
        return engine.notes.add(body.text)

    @app.patch("/api/notes/{note_id}", dependencies=[auth])
    async def notes_patch(note_id: int, body: NotePatch) -> dict[str, Any]:
        if body.done is not None:
            engine.notes.set_done(note_id, body.done)
        if body.text:
            store._exec("UPDATE notes SET text = ? WHERE id = ?", (body.text.strip(), note_id))
            engine.notes.publish()
        return {"ok": True}

    @app.delete("/api/notes/{note_id}", dependencies=[auth])
    async def notes_delete(note_id: int) -> dict[str, Any]:
        engine.notes.delete(note_id)
        return {"ok": True}

    # ----------------------------------------------------------- events
    @app.get("/api/events", dependencies=[auth])
    async def events_list() -> dict[str, Any]:
        return {"events": store.list_events(), "upcoming": engine.calendar.upcoming(limit=50)}

    @app.post("/api/events", dependencies=[auth], status_code=201)
    async def events_add(body: EventIn) -> dict[str, Any]:
        try:
            return engine.calendar.add(body.title, body.time, date=body.date, repeat=body.repeat, weekday=body.weekday)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.delete("/api/events/{event_id}", dependencies=[auth])
    async def events_delete(event_id: int) -> dict[str, Any]:
        engine.calendar.delete(event_id)
        return {"ok": True}

    # ----------------------------------------------------------- layout
    @app.get("/api/layout", dependencies=[auth])
    async def layout_get() -> dict[str, Any]:
        return {"user_id": engine.current_user_id, "widgets": engine.layout()}

    @app.put("/api/layout", dependencies=[auth])
    async def layout_put(body: LayoutIn) -> dict[str, Any]:
        current = engine.layout()
        for widget, spec in body.widgets.items():
            if widget not in WIDGETS:
                continue
            base = {**current.get(widget, DEFAULT_LAYOUT.get(widget, {})), **spec}
            store.save_layout(widget, base["x"], base["y"], base["w"], base["h"],
                              visible=bool(base.get("visible", True)), user_id=engine.current_user_id)
        layout = engine.layout()
        hub.broadcast({"type": "layout", "user_id": engine.current_user_id, "widgets": layout})
        return {"user_id": engine.current_user_id, "widgets": layout}

    @app.post("/api/layout/reset", dependencies=[auth])
    async def layout_reset() -> dict[str, Any]:
        store.reset_layout(engine.current_user_id)
        layout = engine.layout()
        hub.broadcast({"type": "layout", "user_id": engine.current_user_id, "widgets": layout})
        return {"user_id": engine.current_user_id, "widgets": layout}

    # --------------------------------------------------------- settings
    @app.get("/api/settings", dependencies=[auth])
    async def settings_get() -> dict[str, Any]:
        return engine.ui_settings()

    @app.put("/api/settings", dependencies=[auth])
    async def settings_put(body: SettingsIn) -> dict[str, Any]:
        changes = {k: v for k, v in body.model_dump().items() if v is not None}
        settings = engine.set_ui_settings(**changes)
        return settings

    # ------------------------------------------------------------ users
    @app.get("/api/users", dependencies=[auth])
    async def users_list() -> list[dict[str, Any]]:
        return store.list_users()

    @app.post("/api/users", dependencies=[auth], status_code=201)
    async def users_add(body: UserIn) -> dict[str, Any]:
        return store.create_user(body.name)

    @app.delete("/api/users/{user_id}", dependencies=[auth])
    async def users_delete(user_id: int) -> dict[str, Any]:
        store.delete_user(user_id)
        if engine.vision is not None:
            engine.vision.reload_faces()
        return {"ok": True}

    @app.get("/api/users/{user_id}", dependencies=[auth])
    async def users_get(user_id: int) -> dict[str, Any]:
        user = store.get_user(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="No such user")
        user["face_count"] = sum(1 for e in store.all_face_embeddings() if e[0] == user_id)
        return user

    @app.patch("/api/users/{user_id}", dependencies=[auth])
    async def users_patch(user_id: int, body: UserPatch) -> dict[str, Any]:
        user = store.get_user(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="No such user")
        prefs = {**user.get("prefs", {}), **(body.prefs or {})}
        store.update_user(user_id, name=body.name, prefs=prefs if body.prefs is not None else None)
        if engine.vision is not None:
            engine.vision.reload_faces()
        return store.get_user(user_id)  # type: ignore[return-value]

    # ------------------------------------------------------------ memory
    @app.get("/api/users/{user_id}/facts", dependencies=[auth])
    async def facts_list(user_id: int) -> list[dict[str, Any]]:
        return store.list_facts(user_id, limit=100)

    @app.post("/api/users/{user_id}/facts", dependencies=[auth], status_code=201)
    async def facts_add(user_id: int, body: FactIn) -> dict[str, Any]:
        if not store.get_user(user_id):
            raise HTTPException(status_code=404, detail="No such user")
        return store.add_fact(user_id, body.fact)

    @app.delete("/api/users/{user_id}/facts/{fact_id}", dependencies=[auth])
    async def facts_delete(user_id: int, fact_id: int) -> dict[str, Any]:
        store.delete_fact(fact_id)
        return {"ok": True}

    @app.get("/api/users/{user_id}/workouts", dependencies=[auth])
    async def user_workouts(user_id: int) -> list[dict[str, Any]]:
        return store.list_workouts(user_id, limit=50)

    # --------------------------------------------------------- face enrolment
    @app.post("/api/users/{user_id}/faces", dependencies=[auth], status_code=202)
    async def faces_enrol(user_id: int, body: EnrolIn | None = None) -> dict[str, Any]:
        if not store.get_user(user_id):
            raise HTTPException(status_code=404, detail="No such user")
        if engine.vision is None or engine.vision.faces is None:
            raise HTTPException(status_code=409, detail="Camera or face recognition is not running")
        return engine.vision.start_enrolment(user_id, body.samples if body else 5)  # type: ignore[return-value]

    @app.get("/api/users/{user_id}/faces", dependencies=[auth])
    async def faces_status(user_id: int) -> dict[str, Any]:
        status = engine.vision.enrol_status() if engine.vision is not None else None
        count = sum(1 for e in store.all_face_embeddings() if e[0] == user_id)
        return {"user_id": user_id, "face_count": count,
                "enrolment": status if status and status.get("user_id") == user_id else None}

    @app.delete("/api/users/{user_id}/faces", dependencies=[auth])
    async def faces_clear(user_id: int) -> dict[str, Any]:
        store.clear_face_embeddings(user_id)
        if engine.vision is not None:
            engine.vision.reload_faces()
        return {"ok": True, "face_count": 0}

    @app.get("/api/vision/snapshot.jpg", dependencies=[auth])
    async def vision_snapshot():
        if engine.vision is None:
            raise HTTPException(status_code=404, detail="Camera is off")
        data = await asyncio.to_thread(engine.vision.latest_jpeg)
        if not data:
            raise HTTPException(status_code=503, detail="No frame yet")
        return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/vision/state", dependencies=[auth])
    async def vision_state() -> dict[str, Any]:
        v = engine.vision
        faces = v.faces if v is not None else None
        camera_open = bool(v is not None and (v.camera.cap is not None or v.camera.device is not None))
        return {"camera": camera_open, "fps": v.fps if v else 0, "hands": bool(v and v.hands), "faces": faces is not None,
                "present": bool(faces and faces.present), "face_count": faces.face_count if faces else 0,
                "current_user_id": faces.current_user_id if faces else None,
                "scores": faces.last_scores if faces else {}}

    # ------------------------------------------------------------ music
    def _music():
        if engine.music is None:
            raise HTTPException(status_code=404, detail="Music is disabled")
        return engine.music

    def _play_result(result) -> dict[str, Any]:
        return {"ok": result.ok, "reason": result.reason, "detail": result.detail,
                "track": result.track.to_dict() if result.track else None, "state": engine.music.payload()}

    @app.get("/api/music", dependencies=[auth])
    async def music_state() -> dict[str, Any]:
        return _music().payload()

    @app.get("/api/music/library", dependencies=[auth])
    async def music_library() -> list[dict[str, Any]]:
        music = _music()
        await asyncio.to_thread(music.library.scan)
        music.publish()
        return music.library_payload()

    @app.post("/api/music/play", dependencies=[auth])
    async def music_play(body: MusicPlayIn) -> dict[str, Any]:
        return _play_result(await asyncio.to_thread(_music().play, body.query, body.source))

    @app.post("/api/music/{action}", dependencies=[auth])
    async def music_action(action: str) -> dict[str, Any]:
        music = _music()
        fn = {"pause": music.pause, "resume": music.resume, "next": music.next, "previous": music.previous,
              "stop": music.stop_playback}.get(action)
        if fn is None:
            raise HTTPException(status_code=404, detail="Unknown music action")
        return _play_result(await asyncio.to_thread(fn))

    @app.put("/api/music/volume", dependencies=[auth])
    async def music_volume(body: VolumeIn) -> dict[str, Any]:
        return _play_result(await asyncio.to_thread(_music().set_volume, body.volume))

    @app.get("/api/music/spotify/auth", dependencies=[auth])
    async def spotify_auth() -> dict[str, Any]:
        sp = _music().spotify
        return {"configured": sp.configured, "connected": sp.connected, "url": sp.auth_url(),
                "redirect_uri": sp.redirect_uri}

    @app.get("/api/music/spotify/callback", include_in_schema=False)
    async def spotify_callback(code: str | None = None, error: str | None = None):
        sp = _music().spotify
        if error or not code:
            return HTMLResponse(f"<h2>Spotify sign-in failed: {error or 'no code'}</h2>", status_code=400)
        try:
            ok = await asyncio.to_thread(sp.complete_auth, code)
        except Exception as e:
            return HTMLResponse(f"<h2>Spotify sign-in failed</h2><p>{e}</p>", status_code=400)
        engine.music.publish()
        engine.bus.publish("ui.command", {"action": "toast", "text": "Spotify connected"})
        return HTMLResponse("<h2 style='font-family:system-ui'>Spotify connected. You can close this tab.</h2>"
                            if ok else "<h2>Could not connect Spotify</h2>", status_code=200 if ok else 400)

    @app.post("/api/music/spotify/code", dependencies=[auth])
    async def spotify_code(body: SpotifyCodeIn) -> dict[str, Any]:
        sp = _music().spotify
        try:
            ok = await asyncio.to_thread(sp.complete_auth, body.code)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Spotify rejected the code: {e}") from e
        engine.music.publish()
        return {"connected": ok}

    @app.delete("/api/music/spotify", dependencies=[auth])
    async def spotify_disconnect() -> dict[str, Any]:
        sp = _music().spotify
        sp.cache_path.unlink(missing_ok=True)
        sp._sp = None
        engine.music.active = "local"
        engine.music.publish()
        return {"connected": False}

    # ----------------------------------------------------------- alarms
    def _alarms():
        if engine.alarms is None:
            raise HTTPException(status_code=404, detail="Alarms are disabled")
        return engine.alarms

    @app.get("/api/alarms", dependencies=[auth])
    async def alarms_get() -> dict[str, Any]:
        return _alarms().payload(engine.current_user_id)

    @app.post("/api/alarms", dependencies=[auth], status_code=201)
    async def alarms_add(body: AlarmIn) -> dict[str, Any]:
        from mirror.services.calendar import parse_time
        hm = parse_time(body.time)
        if hm is None:
            raise HTTPException(status_code=400, detail="time must look like 07:30 or 7:30 AM")
        days = [d.lower()[:3] for d in body.days] if body.days else None
        return _alarms().add_alarm(hm[0], hm[1], label=body.label, days=days, user_id=engine.current_user_id)

    @app.patch("/api/alarms/{alarm_id}", dependencies=[auth])
    async def alarms_patch(alarm_id: int, body: AlarmPatch) -> dict[str, Any]:
        fields = {k: v for k, v in body.model_dump().items() if v is not None}
        if "time" in fields:
            from mirror.services.calendar import parse_time
            hm = parse_time(fields["time"])
            if hm is None:
                raise HTTPException(status_code=400, detail="bad time")
            fields["time"] = f"{hm[0]:02d}:{hm[1]:02d}"
        if "days" in fields:
            fields["days"] = [d.lower()[:3] for d in fields["days"]] or None
        alarm = _alarms().update_alarm(alarm_id, **fields)
        if alarm is None:
            raise HTTPException(status_code=404, detail="No such alarm")
        return alarm

    @app.delete("/api/alarms/{alarm_id}", dependencies=[auth])
    async def alarms_delete(alarm_id: int) -> dict[str, Any]:
        _alarms().delete_alarm(alarm_id)
        return {"ok": True}

    @app.post("/api/alarms/dismiss", dependencies=[auth])
    async def alarms_dismiss() -> dict[str, Any]:
        return {"dismissed": _alarms().dismiss() is not None}

    @app.post("/api/alarms/snooze", dependencies=[auth])
    async def alarms_snooze(body: SnoozeIn | None = None) -> dict[str, Any]:
        result = _alarms().snooze(body.minutes if body else None)
        if not result:
            raise HTTPException(status_code=409, detail="Nothing is ringing")
        return {"until": result["until"].isoformat(), "minutes": result["minutes"]}

    @app.post("/api/timers", dependencies=[auth], status_code=201)
    async def timers_add(body: TimerIn) -> dict[str, Any]:
        timer = _alarms().add_timer(body.seconds, body.label)
        return {**timer, "remaining": body.seconds}

    @app.delete("/api/timers/{timer_id}", dependencies=[auth])
    async def timers_delete(timer_id: int) -> dict[str, Any]:
        return {"ok": _alarms().cancel_timer(timer_id) is not None}

    # ---------------------------------------------------------- fitness
    def _fitness():
        if engine.fitness is None:
            raise HTTPException(status_code=404, detail="Fitness coach is disabled")
        return engine.fitness

    @app.get("/api/fitness", dependencies=[auth])
    async def fitness_state() -> dict[str, Any]:
        return _fitness().payload()

    @app.post("/api/fitness/start", dependencies=[auth])
    async def fitness_start(body: WorkoutIn) -> dict[str, Any]:
        try:
            return _fitness().start(body.exercise, body.target, user_id=engine.current_user_id,
                                    lang=body.lang or engine.ui_settings().get("language", "en").replace("auto", "en"))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.post("/api/fitness/stop", dependencies=[auth])
    async def fitness_stop() -> dict[str, Any]:
        result = _fitness().stop()
        return result or {"active": False}

    @app.get("/api/fitness/history", dependencies=[auth])
    async def fitness_history() -> list[dict[str, Any]]:
        return _fitness().history(engine.current_user_id)

    # -------------------------------------------------------------- say
    @app.post("/api/say", dependencies=[auth])
    async def say(body: SayIn) -> dict[str, Any]:
        reply = await engine.handle_text(body.text, lang=body.lang, source="companion")
        return reply.to_dict()

    # -------------------------------------------------------- websocket
    @app.websocket("/ws")
    async def websocket(ws: WebSocket, role: str = "kiosk", token: str | None = None) -> None:
        host = ws.client.host if ws.client else ""
        if host not in LOOPBACK and not pairing.validate(token):
            await ws.close(code=4401, reason="pairing required")
            return
        role = "companion" if role == "companion" else "kiosk"
        await hub.serve(ws, role, engine.hello_payload(), user_id=engine.current_user_id)

    # ---------------------------------------------------- hub message routing
    async def on_layout_save(client: Client, msg: dict[str, Any]) -> None:
        widget = str(msg.get("widget"))
        if widget not in WIDGETS:
            raise ValueError(f"unknown widget {widget!r}")
        x, y = float(msg["x"]), float(msg["y"])
        w, h = float(msg.get("w", DEFAULT_LAYOUT[widget]["w"])), float(msg.get("h", DEFAULT_LAYOUT[widget]["h"]))
        x = min(max(x, 0.0), max(0.0, 1.0 - w))
        y = min(max(y, 0.0), max(0.0, 1.0 - h))
        store.save_layout(widget, x, y, w, h, visible=bool(msg.get("visible", True)), user_id=client.user_id)
        hub.broadcast({"type": "layout", "user_id": client.user_id, "widgets": engine.layout(client.user_id)},
                      exclude=client)

    async def on_command(client: Client, msg: dict[str, Any]) -> None:
        action = str(msg.get("action", ""))
        data = {k: v for k, v in msg.items() if k != "type"}
        if action in ("show_widget", "hide_widget") and msg.get("widget") in WIDGETS:
            store.set_widget_visible(str(msg["widget"]), action == "show_widget", user_id=client.user_id)
            hub.broadcast({"type": "layout", "user_id": client.user_id, "widgets": engine.layout(client.user_id)})
        elif action == "set_theme" and msg.get("theme"):
            engine.set_ui_settings(theme=str(msg["theme"]))
        elif action.startswith("music_") and engine.music is not None:
            music = engine.music
            fn = {"music_play": lambda: music.play(msg.get("query"), msg.get("source")),
                  "music_pause": music.pause, "music_resume": music.resume, "music_next": music.next,
                  "music_prev": music.previous, "music_stop": music.stop_playback,
                  "music_volume": lambda: music.set_volume(int(msg.get("volume", 50)))}.get(action)
            if fn is not None:
                await asyncio.to_thread(fn)
        elif action == "alarm_dismiss" and engine.alarms is not None:
            engine.alarms.dismiss()
        elif action == "alarm_snooze" and engine.alarms is not None:
            engine.alarms.snooze(int(msg["minutes"]) if msg.get("minutes") else None)
        elif action == "timer_cancel" and engine.alarms is not None:
            engine.alarms.cancel_timer(int(msg["id"]) if msg.get("id") else None)
        elif action == "workout_start" and engine.fitness is not None and msg.get("exercise"):
            try:
                engine.fitness.start(str(msg["exercise"]), int(msg["target"]) if msg.get("target") else None,
                                     user_id=client.user_id, lang=str(msg.get("lang") or "en"))
            except ValueError as e:
                client.push({"type": "error", "message": str(e)})
        elif action == "workout_stop" and engine.fitness is not None:
            engine.fitness.stop()
        engine.bus.publish("ui.command", data)

    async def on_say(client: Client, msg: dict[str, Any]) -> None:
        text = str(msg.get("text", "")).strip()
        if text:
            await engine.handle_text(text, lang=msg.get("lang"), source=client.role)

    hub.on("layout.save", on_layout_save)
    hub.on("command", on_command)
    hub.on("say", on_say)

    # ----------------------------------------------------------- static UI
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str, request: Request):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        dev_url = engine.settings.server.dev_ui_url
        if full_path:
            candidate = (STATIC_DIR / full_path).resolve()
            if STATIC_DIR.resolve() in candidate.parents and candidate.is_file():
                headers = {"Cache-Control": "public, max-age=31536000, immutable"} if full_path.startswith("assets/") else {}
                return FileResponse(candidate, headers=headers)
        index = STATIC_DIR / "index.html"
        if index.exists():
            return FileResponse(index, headers={"Cache-Control": "no-store"})
        if dev_url:
            return RedirectResponse(f"{dev_url.rstrip('/')}/{full_path}{'?' + str(request.query_params) if request.query_params else ''}")
        return HTMLResponse(_not_built_page(engine), status_code=200)

    return app


def _not_built_page(engine: Engine) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{engine.settings.app.name}</title>
<style>body{{background:#05060a;color:#e5e7eb;font-family:system-ui;display:grid;place-items:center;height:100vh;margin:0}}
main{{max-width:40rem;padding:2rem;border:1px solid #1f2937;border-radius:1rem;background:#0b0d14}}code{{color:#5eead4}}</style></head>
<body><main><h1>Engine is running</h1><p>The web UI has not been built yet. Run:</p>
<pre><code>cd web &amp;&amp; npm install &amp;&amp; npm run build</code></pre>
<p>…or set <code>server.dev_ui_url</code> to <code>http://localhost:5173</code> and run <code>npm run dev</code>.</p>
<p>API docs: <a style="color:#818cf8" href="/api/docs">/api/docs</a> · Status: <a style="color:#818cf8" href="/api/status">/api/status</a></p>
</main></body></html>"""

