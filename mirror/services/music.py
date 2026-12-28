"""Music: "Hey Mirror, play some music".

Two backends behind one service:
  * local   – plays files from the ``music/`` folder (mp3/flac/ogg/wav) through the
              speakers, streamed block by block so memory stays small.
  * spotify – controls the user's Spotify (Premium) via the Web API: search, play on
              the active Spotify Connect device, pause/next/volume. Auth happens once
              through the mirror's own server.

Volume is ducked automatically while the mirror listens or speaks.
"""

from __future__ import annotations

import asyncio
import difflib
import logging
import random
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mirror.core.bus import EventBus
from mirror.core.config import Settings, is_placeholder

log = logging.getLogger(__name__)

AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".oga", ".wav", ".aiff", ".aif", ".m4a"}


@dataclass
class Track:
    path: Path | None = None
    title: str = ""
    artist: str = ""
    album: str = ""
    duration: float | None = None
    uri: str | None = None  # spotify
    art_url: str | None = None
    folder: str = ""

    def label(self) -> str:
        return f"{self.title} — {self.artist}" if self.artist else self.title

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "artist": self.artist, "album": self.album, "duration": self.duration,
                "art_url": self.art_url, "folder": self.folder, "path": str(self.path) if self.path else None}


@dataclass
class PlayResult:
    ok: bool
    track: Track | None = None
    reason: str = ""           # machine-readable: no_music | not_found | no_device | premium | error | not_connected
    detail: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


# ===================================================================== local player
class LocalLibrary:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.tracks: list[Track] = []

    def scan(self) -> list[Track]:
        tracks: list[Track] = []
        if self.folder.is_dir():
            for path in sorted(self.folder.rglob("*")):
                if path.suffix.lower() in AUDIO_EXTS and path.is_file():
                    tracks.append(self._read(path))
        self.tracks = tracks
        return tracks

    def _read(self, path: Path) -> Track:
        title, artist, album, duration = "", "", "", None
        try:
            import mutagen
            m = mutagen.File(path, easy=True)
            if m is not None:
                title = (m.get("title") or [""])[0]
                artist = (m.get("artist") or [""])[0]
                album = (m.get("album") or [""])[0]
                duration = float(getattr(m.info, "length", 0) or 0) or None
        except Exception:
            pass
        if not title:
            stem = path.stem
            if " - " in stem:
                artist_guess, title = (s.strip() for s in stem.split(" - ", 1))
                artist = artist or artist_guess
            else:
                title = stem
        folder = path.parent.name if path.parent != self.folder else ""
        return Track(path=path, title=title, artist=artist, album=album, duration=duration, folder=folder)

    def search(self, query: str) -> list[Track]:
        """Best matching tracks for a free-text query (folder, artist, album, title)."""
        q = query.lower().strip()
        if not q or not self.tracks:
            return []
        scored: list[tuple[float, Track]] = []
        for t in self.tracks:
            fields = [t.title, t.artist, t.album, t.folder]
            best = 0.0
            for f in fields:
                f = (f or "").lower()
                if not f:
                    continue
                if q == f:
                    best = max(best, 1.0)
                elif q in f or f in q:
                    best = max(best, 0.85)
                else:
                    best = max(best, difflib.SequenceMatcher(None, q, f).ratio())
            # token overlap helps "arijit songs" → artist "Arijit Singh"
            overlap = len(set(q.split()) & set(" ".join(fields).lower().split()))
            best = max(best, 0.7 + 0.1 * overlap if overlap else 0.0)
            if best >= 0.6:
                scored.append((best, t))
        scored.sort(key=lambda s: -s[0])
        if not scored:
            return []
        top = scored[0][0]
        return [t for s, t in scored if s >= top - 0.15]


class LocalPlayer:
    """Streams audio files to the speakers on a background thread."""

    def __init__(self, on_change) -> None:
        self.on_change = on_change
        self.queue: list[Track] = []
        self.index = -1
        self.state = "stopped"  # playing | paused | stopped
        self.volume = 0.6
        self.duck = 1.0
        self.position = 0.0
        self.duration: float | None = None
        self._pause = threading.Event()
        self._stop = threading.Event()
        self._skip = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def current(self) -> Track | None:
        return self.queue[self.index] if 0 <= self.index < len(self.queue) else None

    def play_queue(self, tracks: list[Track], start: int = 0) -> None:
        self.stop()
        self.queue = list(tracks)
        self.index = start - 1
        self._stop.clear()
        self._pause.clear()
        self._thread = threading.Thread(target=self._run, name="music", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        if self.state == "playing":
            self._pause.set()
            self.state = "paused"
            self.on_change()

    def resume(self) -> None:
        if self.state == "paused":
            self._pause.clear()
            self.state = "playing"
            self.on_change()

    def stop(self) -> None:
        self._stop.set()
        self._pause.clear()
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2)
        self.state = "stopped"
        self.position = 0.0

    def next(self) -> bool:
        if self.index + 1 >= len(self.queue):
            return False
        self._skip.set()
        self._pause.clear()
        return True

    def previous(self) -> bool:
        if self.index <= 0:
            return False
        with self._lock:
            self.index -= 2  # the loop increments before playing
        self._skip.set()
        self._pause.clear()
        return True

    def set_volume(self, volume: int) -> None:
        self.volume = max(0.0, min(1.0, volume / 100))
        self.on_change()

    # ------------------------------------------------------------ thread
    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                self.index += 1
                if self.index >= len(self.queue):
                    break
                track = self.queue[self.index]
            self._play_file(track)
            if self._stop.is_set():
                break
        if not self._stop.is_set():
            self.state = "stopped"
            self.index = len(self.queue)
            self.on_change()

    def _play_file(self, track: Track) -> None:
        try:
            import sounddevice as sd
            import soundfile as sf
        except Exception as e:
            log.error("Audio playback unavailable: %s", e)
            self._stop.set()
            return
        self._skip.clear()
        try:
            with sf.SoundFile(str(track.path)) as f:
                self.duration = f.frames / f.samplerate if f.frames else track.duration
                self.position = 0.0
                self.state = "playing"
                self.on_change()
                last_report = time.monotonic()
                block = max(1024, f.samplerate // 10)
                with sd.OutputStream(samplerate=f.samplerate, channels=f.channels, dtype="float32") as out:
                    for data in f.blocks(blocksize=block, dtype="float32", always_2d=True):
                        if self._stop.is_set() or self._skip.is_set():
                            break
                        while self._pause.is_set() and not self._stop.is_set() and not self._skip.is_set():
                            time.sleep(0.05)
                        out.write(data * (self.volume * self.duck))
                        self.position += len(data) / f.samplerate
                        if time.monotonic() - last_report > 5:
                            last_report = time.monotonic()
                            self.on_change()
        except Exception as e:
            log.warning("Could not play %s: %s", track.path, e)
            time.sleep(0.2)


# ===================================================================== spotify backend
class SpotifyBackend:
    SCOPE = "user-modify-playback-state user-read-playback-state user-read-currently-playing user-library-read"

    def __init__(self, settings: Settings) -> None:
        self.cfg = settings.music.spotify
        self.port = settings.server.port
        self.cache_path = settings.data_dir / "spotify_token.json"
        self._oauth = None
        self._sp = None
        self.last_error = ""

    @property
    def configured(self) -> bool:
        return not is_placeholder(self.cfg.client_id) and not is_placeholder(self.cfg.client_secret)

    @property
    def redirect_uri(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/music/spotify/callback"

    def _auth(self):
        if self._oauth is None:
            from spotipy.oauth2 import SpotifyOAuth
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self._oauth = SpotifyOAuth(client_id=self.cfg.client_id, client_secret=self.cfg.client_secret,
                                       redirect_uri=self.redirect_uri, scope=self.SCOPE,
                                       cache_path=str(self.cache_path), open_browser=False)
        return self._oauth

    @property
    def connected(self) -> bool:
        if not self.configured:
            return False
        try:
            return bool(self._auth().get_cached_token())
        except Exception:
            return False

    def auth_url(self) -> str | None:
        return self._auth().get_authorize_url() if self.configured else None

    def complete_auth(self, code_or_url: str) -> bool:
        auth = self._auth()
        code = auth.parse_response_code(code_or_url) if "code=" in code_or_url else code_or_url.strip()
        auth.get_access_token(code, as_dict=False, check_cache=False)
        self._sp = None
        return self.connected

    def client(self):
        if self._sp is None:
            import spotipy
            self._sp = spotipy.Spotify(auth_manager=self._auth(), requests_timeout=10)
        return self._sp

    # ------------------------------------------------------------ playback
    def _device_id(self) -> str | None:
        devices = self.client().devices().get("devices", [])
        if not devices:
            return None
        if self.cfg.device_name:
            for d in devices:
                if d["name"].lower() == self.cfg.device_name.lower():
                    return d["id"]
        for d in devices:
            if d.get("is_active"):
                return d["id"]
        return devices[0]["id"]

    def play(self, query: str | None) -> PlayResult:
        try:
            sp = self.client()
            device = self._device_id()
            if device is None:
                return PlayResult(False, reason="no_device")
            if not query:
                current = sp.current_playback()
                if current and current.get("item") and not current.get("is_playing"):
                    sp.start_playback(device_id=device)
                else:
                    saved = sp.current_user_saved_tracks(limit=50).get("items", [])
                    uris = [i["track"]["uri"] for i in saved if i.get("track")]
                    if not uris:
                        return PlayResult(False, reason="not_found", detail="no liked songs")
                    random.shuffle(uris)
                    sp.start_playback(device_id=device, uris=uris[:50])
                return PlayResult(True, track=self._current_track(), extra={"source": "spotify"})

            q = query.strip()
            want_playlist = any(w in q.lower() for w in ("playlist", "mix", "radio"))
            kinds = "playlist,album,artist,track" if want_playlist else "track,artist,album,playlist"
            res = sp.search(q=q.replace("playlist", "").strip() or q, type=kinds, limit=3)
            context_uri: str | None = None
            uris: list[str] | None = None
            if want_playlist and res.get("playlists", {}).get("items"):
                context_uri = res["playlists"]["items"][0]["uri"]
            elif res.get("artists", {}).get("items") and _similar(q, res["artists"]["items"][0]["name"]) > 0.8:
                context_uri = res["artists"]["items"][0]["uri"]
            elif res.get("tracks", {}).get("items"):
                uris = [res["tracks"]["items"][0]["uri"]]
            elif res.get("albums", {}).get("items"):
                context_uri = res["albums"]["items"][0]["uri"]
            elif res.get("playlists", {}).get("items"):
                context_uri = res["playlists"]["items"][0]["uri"]
            else:
                return PlayResult(False, reason="not_found")
            if context_uri:
                sp.start_playback(device_id=device, context_uri=context_uri)
            else:
                sp.start_playback(device_id=device, uris=uris)
            time.sleep(0.6)
            return PlayResult(True, track=self._current_track(), extra={"source": "spotify"})
        except Exception as e:
            return self._error(e)

    def _error(self, e: Exception) -> PlayResult:
        msg = str(e)
        self.last_error = msg
        log.warning("Spotify error: %s", msg)
        if "PREMIUM_REQUIRED" in msg or "Premium" in msg:
            return PlayResult(False, reason="premium", detail=msg)
        if "NO_ACTIVE_DEVICE" in msg or "Device not found" in msg:
            return PlayResult(False, reason="no_device", detail=msg)
        return PlayResult(False, reason="error", detail=msg)

    def simple(self, action: str, value: int | None = None) -> PlayResult:
        try:
            sp = self.client()
            if action == "pause":
                sp.pause_playback()
            elif action == "resume":
                sp.start_playback(device_id=self._device_id())
            elif action == "next":
                sp.next_track()
            elif action == "previous":
                sp.previous_track()
            elif action == "volume" and value is not None:
                sp.volume(max(0, min(100, int(value))))
            return PlayResult(True, track=self._current_track())
        except Exception as e:
            return self._error(e)

    def _current_track(self) -> Track | None:
        try:
            cur = self.client().current_playback()
        except Exception:
            return None
        if not cur or not cur.get("item"):
            return None
        item = cur["item"]
        images = (item.get("album") or {}).get("images") or []
        return Track(title=item.get("name", ""), artist=", ".join(a["name"] for a in item.get("artists", [])),
                     album=(item.get("album") or {}).get("name", ""), duration=(item.get("duration_ms") or 0) / 1000,
                     uri=item.get("uri"), art_url=images[0]["url"] if images else None)

    def state(self) -> dict[str, Any] | None:
        try:
            cur = self.client().current_playback()
        except Exception:
            return None
        if not cur:
            return {"state": "stopped"}
        track = self._current_track()
        return {
            "state": "playing" if cur.get("is_playing") else "paused",
            "position": (cur.get("progress_ms") or 0) / 1000,
            "volume": (cur.get("device") or {}).get("volume_percent"),
            "device": (cur.get("device") or {}).get("name"),
            **(track.to_dict() if track else {}),
        }


def _similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


# ===================================================================== service
class MusicService:
    TOPIC = "data.music"

    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self.settings = settings
        self.cfg = settings.music
        self.bus = bus
        self.library = LocalLibrary(settings.resolve_path(self.cfg.folder))
        self.spotify = SpotifyBackend(settings)
        self.active = "local"  # which backend is currently in charge of the state
        self.error: str | None = None
        self._task: asyncio.Task[None] | None = None
        self.player = LocalPlayer(on_change=self.publish)
        self.player.volume = max(0.0, min(1.0, self.cfg.default_volume / 100))
        bus.subscribe("voice.state", self._on_voice_state)

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        await asyncio.to_thread(self.library.scan)
        log.info("Music library: %d tracks in %s%s", len(self.library.tracks), self.library.folder,
                 " · Spotify connected" if self.spotify.connected else "")
        self.publish()
        self._task = asyncio.create_task(self._loop(), name="music")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        self.player.stop()

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            if self.active == "spotify" and self.spotify.connected:
                self.publish()

    # ------------------------------------------------------------ helpers
    def _use_spotify(self, source: str | None) -> bool:
        if source == "spotify":
            return True
        if source == "local":
            return False
        if self.cfg.backend == "spotify":
            return True
        if self.cfg.backend == "local":
            return False
        return (self.spotify.connected and not self.library.tracks) or (self.spotify.connected and self.active == "spotify")

    def _on_voice_state(self, event: Any) -> None:
        state = (event.data or {}).get("state")
        self.player.duck = (self.cfg.duck_volume / max(1, self.cfg.default_volume)) if state in ("listening", "speaking", "thinking") else 1.0
        self.player.duck = min(1.0, self.player.duck)

    # ------------------------------------------------------------ actions
    def play(self, query: str | None = None, source: str | None = None) -> PlayResult:
        query = (query or "").strip() or None
        if self._use_spotify(source):
            if not self.spotify.connected:
                return PlayResult(False, reason="not_connected")
            result = self.spotify.play(query)
            if result.ok:
                self.active = "spotify"
                self.player.stop()
                self.publish()
            return result

        if not self.library.tracks:
            self.library.scan()
        if not self.library.tracks:
            if self.spotify.connected and source is None:
                return self.play(query, source="spotify")
            return PlayResult(False, reason="no_music", detail=str(self.library.folder))

        if query:
            tracks = self.library.search(query)
            if not tracks:
                if self.spotify.connected and source is None:
                    return self.play(query, source="spotify")
                return PlayResult(False, reason="not_found", detail=query)
        else:
            tracks = list(self.library.tracks)
            random.shuffle(tracks)
        self.active = "local"
        self.player.play_queue(tracks)
        return PlayResult(True, track=tracks[0], extra={"source": "local", "count": len(tracks)})

    def pause(self) -> PlayResult:
        if self.active == "spotify":
            return self.spotify.simple("pause")
        self.player.pause()
        return PlayResult(True, track=self.player.current)

    def resume(self) -> PlayResult:
        if self.active == "spotify":
            return self.spotify.simple("resume")
        if self.player.state == "paused":
            self.player.resume()
            return PlayResult(True, track=self.player.current)
        return self.play()

    def stop_playback(self) -> PlayResult:
        if self.active == "spotify":
            return self.spotify.simple("pause")
        self.player.stop()
        self.publish()
        return PlayResult(True)

    def next(self) -> PlayResult:
        if self.active == "spotify":
            r = self.spotify.simple("next")
            time.sleep(0.5)
            self.publish()
            return r
        ok = self.player.next()
        time.sleep(0.2)
        return PlayResult(ok, track=self.player.current, reason="" if ok else "end_of_queue")

    def previous(self) -> PlayResult:
        if self.active == "spotify":
            return self.spotify.simple("previous")
        ok = self.player.previous()
        time.sleep(0.2)
        return PlayResult(ok, track=self.player.current, reason="" if ok else "start_of_queue")

    def set_volume(self, volume: int) -> PlayResult:
        volume = max(0, min(100, int(volume)))
        self.cfg.default_volume = volume
        if self.active == "spotify":
            return self.spotify.simple("volume", volume)
        self.player.set_volume(volume)
        return PlayResult(True, extra={"volume": volume})

    def volume_delta(self, delta: int) -> PlayResult:
        current = round(self.player.volume * 100) if self.active != "spotify" else \
            ((self.spotify.state() or {}).get("volume") or self.cfg.default_volume)
        return self.set_volume(int(current) + delta)

    @property
    def is_playing(self) -> bool:
        if self.active == "spotify":
            return (self.spotify.state() or {}).get("state") == "playing"
        return self.player.state == "playing"

    def now_playing(self) -> Track | None:
        if self.active == "spotify":
            return self.spotify._current_track()
        return self.player.current

    # ------------------------------------------------------------ state
    def payload(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "source": self.active, "volume": round(self.player.volume * 100),
            "library_count": len(self.library.tracks), "spotify_connected": self.spotify.connected,
            "spotify_configured": self.spotify.configured, "updated_at": time.time(), "error": self.error,
            "state": "stopped", "title": None, "artist": None, "album": None, "art_url": None,
            "position": 0, "duration": None, "queue_length": 0, "queue_index": 0,
        }
        if self.active == "spotify" and self.spotify.connected:
            st = self.spotify.state() or {}
            base.update({k: v for k, v in st.items() if v is not None})
            return base
        t = self.player.current
        base.update({
            "state": self.player.state,
            "title": t.title if t else None, "artist": t.artist if t else None, "album": t.album if t else None,
            "position": round(self.player.position, 1),
            "duration": self.player.duration or (t.duration if t else None),
            "queue_length": len(self.player.queue), "queue_index": self.player.index,
        })
        return base

    def publish(self) -> None:
        self.bus.publish(self.TOPIC, self.payload(), retain=True)

    def library_payload(self) -> list[dict[str, Any]]:
        return [t.to_dict() for t in self.library.tracks]
