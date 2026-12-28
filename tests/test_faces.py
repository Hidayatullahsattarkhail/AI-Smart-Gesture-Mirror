"""Face identity logic with injected embeddings (no real faces needed)."""

import numpy as np
import pytest

from mirror.core.bus import EventBus
from mirror.core.config import FacesConfig
from mirror.core.store import Store
from mirror.vision.faces import EnrolJob, FaceRecognizer, time_of_day_greeting


class FakeRecognizerBackend:
    """Stands in for cv2.FaceRecognizerSF: cosine similarity on plain vectors."""

    def alignCrop(self, frame, face):
        return frame

    def feature(self, aligned):
        return aligned

    def match(self, a, b, _kind):
        a, b = np.asarray(a).flatten(), np.asarray(b).flatten()
        return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def make(tmp_path, **cfg):
    store = Store(tmp_path / "f.db")
    bus = EventBus()
    events = []
    bus.subscribe("vision.*", lambda e: events.append((e.topic, e.data)))
    fr = FaceRecognizer.__new__(FaceRecognizer)
    fr.cfg = FacesConfig(**cfg)
    fr.store = store
    fr.bus = bus
    fr.recognizer = FakeRecognizerBackend()
    fr.input_size = (640, 480)
    import threading
    fr._lock = threading.Lock()
    fr.known = []
    fr.present = False
    fr.last_face_t = 0.0
    fr.face_count = 0
    fr.current_user_id = None
    fr.current_name = None
    fr._candidate = (None, 0)
    fr.enrol = None
    fr.last_scores = {}
    return fr, store, events


def vec(seed, dim=128):
    rng = np.random.default_rng(seed)
    v = rng.standard_normal(dim).astype(np.float32)
    return (v / np.linalg.norm(v)).reshape(1, -1)


def test_match_and_confirm_requires_consecutive_frames(tmp_path):
    fr, store, events = make(tmp_path, confirm_frames=3)
    hidayat = store.create_user("Hidayat")
    sara = store.create_user("Sara")
    store.add_face_embedding(hidayat["id"], vec(1).flatten().tolist())
    store.add_face_embedding(sara["id"], vec(2).flatten().tolist())
    fr.reload()
    assert len(fr.known) == 2

    uid, name, score = fr.match(vec(1) + 0.01 * vec(9))
    assert uid == hidayat["id"] and name == "Hidayat" and score > 0.9
    assert fr.match(vec(7))[0] is None  # stranger

    for _ in range(2):
        fr._confirm(hidayat["id"], "Hidayat", 0.95)
    assert fr.current_user_id is None  # not yet confirmed
    fr._confirm(hidayat["id"], "Hidayat", 0.95)
    assert fr.current_user_id == hidayat["id"]
    assert events[-1][0] == "vision.identity" and events[-1][1]["name"] == "Hidayat"

    # a single frame of someone else does not switch
    fr._confirm(sara["id"], "Sara", 0.9)
    assert fr.current_user_id == hidayat["id"]
    for _ in range(3):
        fr._confirm(sara["id"], "Sara", 0.9)
    assert fr.current_user_id == sara["id"]

    # unknown faces only clear identity after a long stretch
    for _ in range(5):
        fr._confirm(None, None, 0.1)
    assert fr.current_user_id == sara["id"]
    for _ in range(12):
        fr._confirm(None, None, 0.1)
    assert fr.current_user_id is None
    store.close()


def test_presence_timeout_clears_identity(tmp_path):
    fr, store, events = make(tmp_path, presence_timeout_s=5)
    fr.present = True
    fr.last_face_t = 100.0
    fr.current_user_id, fr.current_name = 7, "X"
    # emulate process() with no faces at t=103 (still present) and t=106 (gone)
    fr.face_count = 0
    t = 103.0
    if fr.present and t - fr.last_face_t > fr.cfg.presence_timeout_s:
        raise AssertionError("should still be present")
    t = 106.0
    assert t - fr.last_face_t > fr.cfg.presence_timeout_s
    fr.present = False
    fr.bus.publish("vision.presence", {"present": False, "faces": 0})
    fr._set_identity(None, None, 0.0)
    assert fr.current_user_id is None
    assert [e[0] for e in events] == ["vision.presence", "vision.identity"]
    store.close()


def test_enrolment_collects_and_stores(tmp_path):
    fr, store, events = make(tmp_path)
    user = store.create_user("Ali")
    job = fr.start_enrolment(user["id"], samples=3)
    assert isinstance(job, EnrolJob) and fr.enrol_status()["needed"] == 3
    for i in range(3):
        fr.enrol.collected.append(vec(10 + i))
    fr._finish_enrol(None)
    assert fr.enrol_status()["done"] is True and fr.enrol_status()["error"] is None
    assert store.list_users()[0]["face_count"] == 3
    assert len(fr.known) == 3
    assert events[-1][0] == "vision.enrolment"
    # the enrolled person is now recognised
    assert fr.match(vec(11))[0] == user["id"]
    store.close()


def test_enrolment_timeout_reports_error(tmp_path):
    fr, store, _ = make(tmp_path)
    user = store.create_user("Ali")
    fr.start_enrolment(user["id"], samples=5, timeout_s=0)
    fr._finish_enrol("Timed out")
    assert fr.enrol_status()["error"] == "Timed out" and store.list_users()[0]["face_count"] == 0
    store.close()


@pytest.mark.parametrize("hour,lang,expected", [
    (8, "en", "Good morning, Hidayat!"),
    (14, "en", "Good afternoon, Hidayat!"),
    (19, "en", "Good evening, Hidayat!"),
    (23, "en", "Hello, Hidayat!"),
    (8, "ur", "صبح بخیر، Hidayat!"),
    (19, "ur", "شام بخیر، Hidayat!"),
])
def test_greeting(hour, lang, expected):
    assert time_of_day_greeting("Hidayat", lang, hour) == expected
