"""Alarms/timers scheduling, local music library and player logic, and the new intents."""

import time
from datetime import datetime, timedelta

import numpy as np
import pytest

from mirror.ai.intents import match_intent
from mirror.core.bus import EventBus
from mirror.core.config import Settings
from mirror.core.store import Store
from mirror.services.alarms import AlarmService, next_fire
from mirror.services.music import LocalLibrary, LocalPlayer, MusicService, Track


class FakeSpeaker:
    def __init__(self):
        self.played = 0
        self.stopped = False

    def play_array(self, audio, rate):
        self.played += 1
        time.sleep(0.01)
        return False  # end the tone loop immediately in tests

    def stop(self):
        self.stopped = True


@pytest.fixture
def alarms(tmp_path):
    store = Store(tmp_path / "a.db")
    bus = EventBus()
    said = []
    svc = AlarmService(Settings(), bus, store, on_announce=lambda t, lang: said.append((t, lang)), speaker=FakeSpeaker())
    svc.said = said  # type: ignore[attr-defined]
    svc.events = []  # type: ignore[attr-defined]
    bus.subscribe("alarm.*", lambda e: svc.events.append(e.topic))  # type: ignore[attr-defined]
    yield svc
    store.close()


# ------------------------------------------------------------------ scheduling
def test_next_fire_once_and_repeating():
    now = datetime(2025, 1, 6, 22, 0)  # Monday
    assert next_fire({"time": "07:00", "enabled": True}, now) == datetime(2025, 1, 7, 7, 0)
    assert next_fire({"time": "23:00", "enabled": True}, now) == datetime(2025, 1, 6, 23, 0)
    assert next_fire({"time": "07:00", "enabled": True, "days": ["fri"]}, now) == datetime(2025, 1, 10, 7, 0)
    assert next_fire({"time": "07:00", "enabled": False}, now) is None
    assert next_fire({"time": "nope", "enabled": True}, now) is None


def test_alarm_fires_once_then_disables(alarms):
    now = datetime.now().replace(second=0, microsecond=0)
    due = now + timedelta(minutes=1)
    alarm = alarms.add_alarm(due.hour, due.minute)
    assert alarm["enabled"] and alarm["next_fire"]
    alarms.check(due)  # the minute arrives
    assert alarms.ringing and alarms.ringing["kind"] == "alarm" and alarms.ringing["id"] == alarm["id"]
    assert "alarm.ring" in alarms.events
    assert alarms.said and alarms.said[0][1] == "en" and "It's" in alarms.said[0][0]
    alarms.check(due + timedelta(seconds=30))  # still ringing, no double fire
    assert len([e for e in alarms.events if e == "alarm.ring"]) == 1
    alarms.dismiss()
    assert alarms.ringing is None and "alarm.dismissed" in alarms.events
    assert alarms.store.get_alarm(alarm["id"])["enabled"] is False  # one-shot
    alarms.check(due + timedelta(minutes=2))
    assert alarms.ringing is None


def test_repeating_alarm_stays_enabled_and_snoozes(alarms):
    now = datetime.now().replace(second=0, microsecond=0)
    due = now + timedelta(minutes=1)
    all_days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    alarm = alarms.add_alarm(due.hour, due.minute, days=all_days, label="Gym")
    alarms.lang = "ur"
    alarms.check(due)
    assert alarms.ringing and alarms.said[-1][1] == "ur"
    result = alarms.snooze(5)
    assert result["minutes"] == 5 and alarms.ringing is None and "alarm.snoozed" in alarms.events
    assert alarms.store.get_alarm(alarm["id"])["enabled"] is True
    alarms.check(datetime.now() + timedelta(minutes=5, seconds=1))
    assert alarms.ringing and alarms.ringing["label"] == "Gym"
    alarms.dismiss()


def test_timer_fires_and_payload(alarms):
    t = alarms.add_timer(1, label="tea")
    assert alarms.timer_payloads()[0]["remaining"] <= 1
    alarms.check(datetime.now())
    assert alarms.ringing is None  # not yet
    alarms.timers[t["id"]]["ends_at"] = time.time() - 0.1
    alarms.check(datetime.now())
    assert alarms.ringing["kind"] == "timer" and alarms.ringing["label"] == "tea"
    assert "tea timer" in alarms.said[-1][0]
    payload = alarms.payload()
    assert payload["ringing"]["kind"] == "timer" and payload["timers"] == []
    alarms.dismiss()
    assert alarms.cancel_timer() is None


def test_ring_timeout_auto_dismisses(alarms):
    alarms.cfg.ring_seconds = 0
    alarms.add_timer(1)
    alarms.timers[1]["ends_at"] = time.time() - 1
    alarms.check(datetime.now())
    assert alarms.ringing
    time.sleep(0.05)
    alarms.check(datetime.now())
    assert alarms.ringing is None


def test_cancel_latest_alarm(alarms):
    alarms.add_alarm(23, 59)
    alarms.add_alarm(0, 1)
    removed = alarms.cancel_latest_alarm()
    assert removed is not None
    assert len([a for a in alarms.list_alarms() if a["enabled"]]) == 1


# ------------------------------------------------------------------ music: library + player
def make_library(tmp_path):
    import soundfile as sf
    folder = tmp_path / "music"
    (folder / "bollywood").mkdir(parents=True)
    tone = (0.1 * np.sin(np.linspace(0, 440 * 2 * np.pi, 8000))).astype(np.float32)
    sf.write(folder / "Arijit Singh - Tum Hi Ho.wav", tone, 8000)
    sf.write(folder / "bollywood" / "Kesariya.wav", tone, 8000)
    sf.write(folder / "Rain Sounds.wav", tone, 8000)
    (folder / "notes.txt").write_text("not audio")
    return folder


def test_library_scan_and_search(tmp_path):
    lib = LocalLibrary(make_library(tmp_path))
    tracks = lib.scan()
    assert len(tracks) == 3
    by_title = {t.title: t for t in tracks}
    assert by_title["Tum Hi Ho"].artist == "Arijit Singh"
    assert by_title["Kesariya"].folder == "bollywood"
    assert [t.title for t in lib.search("arijit")] == ["Tum Hi Ho"]
    assert [t.title for t in lib.search("bollywood")] == ["Kesariya"]
    assert [t.title for t in lib.search("rain")] == ["Rain Sounds"]
    assert lib.search("mozart") == []


def test_player_queue_logic(monkeypatch):
    changes = []
    player = LocalPlayer(on_change=lambda: changes.append(player.state))

    def fake_play(track):
        player.state = "playing"
        player.on_change()
        for _ in range(50):           # "play" for up to 0.5 s unless skipped/stopped
            if player._stop.is_set() or player._skip.is_set():
                break
            time.sleep(0.01)
        player._skip.clear()

    monkeypatch.setattr(player, "_play_file", fake_play)
    tracks = [Track(title=f"t{i}") for i in range(3)]
    player.play_queue(tracks)
    time.sleep(0.05)
    assert player.state == "playing" and player.current.title == "t0"
    assert player.next()
    time.sleep(0.05)
    assert player.current.title == "t1"
    player.pause()
    assert player.state == "paused"
    player.resume()
    assert player.state == "playing"
    assert player.previous()
    time.sleep(0.05)
    assert player.current.title == "t0"
    player.stop()
    assert player.state == "stopped"


def test_music_service_play_paths(tmp_path, monkeypatch):
    settings = Settings()
    settings.music.folder = str(tmp_path / "music")
    svc = MusicService(settings, EventBus())
    r = svc.play()
    assert not r.ok and r.reason == "no_music"

    make_library(tmp_path)
    monkeypatch.setattr(LocalPlayer, "_play_file", lambda self, track: time.sleep(0.02))
    r = svc.play()
    assert r.ok and r.extra["count"] == 3 and svc.payload()["source"] == "local"
    r = svc.play("arijit")
    assert r.ok and r.track.title == "Tum Hi Ho"
    r = svc.play("mozart")
    assert not r.ok and r.reason == "not_found"
    r = svc.set_volume(30)
    assert r.ok and svc.payload()["volume"] == 30
    svc.player.stop()


# ------------------------------------------------------------------ intents
@pytest.mark.parametrize("text,name,slot", [
    ("play some music", "music_play", {"query": ""}),
    ("play arijit singh", "music_play", {"query": "arijit singh"}),
    ("play some bollywood songs on spotify", "music_play", {"query": "bollywood", "source": "spotify"}),
    ("گانا چلاؤ", "music_play", {"query": ""}),
    ("عاطف اسلم کے گانے چلاؤ", "music_play", {"query": "عاطف اسلم"}),
    ("pause the music", "music_pause", {}),
    ("stop the music", "music_pause", {}),
    ("گانا بند کرو", "music_pause", {}),
    ("next song", "music_next", {}),
    ("اگلا گانا", "music_next", {}),
    ("volume up", "music_volume", {"delta": "15"}),
    ("set volume to 40", "music_volume", {"level": "40"}),
    ("آواز کم کرو", "music_volume", {"delta": "-15"}),
    ("what's playing", "music_now", {}),
    ("set an alarm for 7", "alarm_set", None),
    ("wake me up at 6:30", "alarm_set", None),
    ("صبح 7 بجے الارم لگاؤ", "alarm_set", None),
    ("what alarms do i have", "alarm_list", None),
    ("cancel the alarm", "alarm_cancel", None),
    ("الارم بند کرو", "alarm_cancel", None),
    ("set a timer for 10 minutes", "timer_set", None),
    ("remind me in 20 minutes to check the oven", "timer_set", {"label": "check the oven"}),
    ("10 منٹ کا ٹائمر لگاؤ", "timer_set", None),
    ("cancel the timer", "timer_cancel", None),
    ("snooze", "snooze", {}),
    ("five more minutes", "snooze", {}),
])
def test_music_and_alarm_intents(text, name, slot):
    intent = match_intent(text)
    assert intent is not None and intent.name == name, (text, intent)
    if slot:
        for k, v in slot.items():
            assert intent.slots.get(k) == v, (text, intent.slots)
    elif slot == {}:
        pass


def test_existing_intents_still_win():
    assert match_intent("what time is it").name == "time"
    assert match_intent("add note play football tomorrow").name == "note_add"
    assert match_intent("hide the alarms").name == "hide_widget"
    assert match_intent("what's the weather").name == "weather"
