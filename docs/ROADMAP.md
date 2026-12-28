# Smart Mirror 2.0 — Vision, Architecture and Roadmap

> From "widgets on a dark screen" to a mirror that knows who is standing in front of it,
> talks back in your language, remembers you, coaches your workout, and can be set up from
> your phone in a minute.

This document is the single source of truth for the rebuild. It records the decisions that
were taken, the architecture every component follows, the protocol between engine and UI,
and the phased plan with acceptance criteria.

---

## 1. Decisions (locked)

| Question | Decision | Why |
|---|---|---|
| Where does it run? | **PC first, Raspberry Pi 5 later.** Develop and demo on a Windows/macOS/Linux PC behind the mirror; ship a one-command Raspberry Pi installer in Phase 5. | PCs have the GPU/CPU for local speech and vision models today; the Pi is the product kit. |
| UI technology | **Web UI (React) driven by a Python engine over WebSocket.** The screen is a Chromium kiosk page. | Modern animation, themes, JavaScript widgets and a phone companion all come for free from the browser; Python keeps camera, audio and AI. |
| Headline features | **All four:** recognizes you · real conversation with memory · phone companion · fitness and posture coach. | Each one is a demo moment. Together they are a product. |
| Voice languages | **English + Urdu.** | Differentiator for the home market. English can stay offline; Urdu uses Whisper (local or cloud) and Microsoft neural voices via `edge-tts`. |
| Vision stack | **MediaPipe Tasks API** (HandLandmarker, PoseLandmarker, FaceDetector) + **OpenCV YuNet/SFace** for face recognition. | MediaPipe ≥1.0 removed the legacy `mp.solutions` API the old code used. Tasks works on current MediaPipe on every platform. OpenCV ships the face models with no extra dependency. |
| Companion app | **Progressive Web App** served by the mirror itself at `/app`, paired with a QR code. | Works on iPhone and Android with zero app-store work; can be wrapped in a native shell later. |
| Storage | **SQLite** in `data/mirror.db`. | Zero setup, one file, trivial backup. |
| AI providers | OpenAI, Google Gemini, Anthropic Claude, local Ollama, selected in config. | Users pick on cost/privacy; local Ollama keeps everything on-device. |

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                           mirror/  (Python engine)                       │
│                                                                          │
│  vision/            voice/              ai/               services/      │
│  camera thread      wake word (VOSK)    providers         weather        │
│  hands → cursor,    VAD + STT (Whisper  (OpenAI, Gemini,  news           │
│  pinch, swipe       local/cloud, en+ur) Claude, Ollama)   calendar       │
│  faces → identity   TTS (edge-tts /     tools (UI actions,notes          │
│  pose  → reps,      pyttsx3)            notes, lights…)   timers         │
│  posture            conversation mgr    memory + facts                   │
│        │                 │              morning briefing                 │
│        └────────┬────────┴───────────────────┬──────────────┘            │
│                 ▼                            ▼                           │
│          core/bus.py  (async event bus, retained state)                  │
│          core/store.py (SQLite: users, layouts, notes, events, memory)   │
│                 │                                                        │
│          server/ (FastAPI)  REST /api/*   WebSocket /ws   static /       │
└─────────────────┼──────────────────────────────┼─────────────────────────┘
                  │                              │
        ┌─────────▼──────────┐         ┌─────────▼──────────┐
        │  Kiosk UI  (/)     │         │ Companion PWA (/app)│
        │  React, full-screen│         │ phone: pair by QR,  │
        │  widgets, cursor,  │         │ notes, events,      │
        │  assistant overlay,│         │ layout, themes,     │
        │  fitness overlay   │         │ face enrolment      │
        └────────────────────┘         └─────────────────────┘
```

### 2.1 Engine (`mirror/`)

| Package | Responsibility |
|---|---|
| `mirror/core/config.py` | Typed settings (pydantic) loaded from `config.json`, with environment-variable overrides for API keys. Backwards compatible with the old config keys. |
| `mirror/core/bus.py` | Async event bus. `publish()` is thread-safe so camera/audio threads can post into the asyncio loop. Topics are dotted strings with wildcard subscriptions. Retained topics hold the latest value for late joiners. |
| `mirror/core/store.py` | SQLite store with versioned migrations. Users, layouts (normalised 0–1 coordinates so layouts survive resolution changes), notes, calendar events, conversation messages, facts, pairings, workouts. |
| `mirror/vision/` | One camera capture thread feeding independent detectors: hands (cursor/pinch/drag/swipe), faces (presence + identity), pose (fitness). Each detector can be switched off. |
| `mirror/voice/` | Wake-word spotting, voice-activity capture, speech-to-text with language detection, text-to-speech with per-language voices, and a conversation manager (follow-up window, interruption). |
| `mirror/ai/` | LLM provider adapters behind one interface, tool definitions the model can call (show/hide widget, add note, add event, set timer, lights), per-user memory, morning briefing. |
| `mirror/services/` | Weather, news, calendar, notes, timers. All network calls off the UI path, results published on the bus. |
| `mirror/server/` | FastAPI app: REST for the companion, WebSocket hub for realtime, static hosting of the built UI. |

### 2.2 Event topics (bus)

| Topic | Payload | Producer |
|---|---|---|
| `vision.cursor` | `{x, y}` normalised 0–1 | hands |
| `vision.gesture` | `{type: pinch_start\|click\|drag_start\|drag_move\|drag_end\|swipe, x, y, dx, dy, direction}` | hands |
| `vision.hand` | `{visible: bool}` | hands |
| `vision.presence` | `{present: bool, faces: n}` | faces |
| `vision.identity` | `{user_id, name, confidence}` or `{user_id: null}` | faces |
| `vision.pose` | `{landmarks: [...], exercise, reps, feedback}` (throttled) | pose |
| `voice.state` | `{state: idle\|listening\|thinking\|speaking, lang}` | conversation |
| `voice.transcript` | `{text, lang, final: bool}` | STT |
| `assistant.reply` | `{text, lang, user_text}` | conversation |
| `data.weather` / `data.news` / `data.calendar` / `data.notes` | service payloads (retained) | services |
| `vision.enrolment` | `{active, user_id, collected, needed, done, error}` | faces |
| `assistant.partial` | `{text}` while a streamed answer is still being generated | assistant |
| `data.music` / `data.alarms` | now-playing state · alarms, timers, ringing (retained) | music / alarms |
| `alarm.ring` / `alarm.dismissed` / `alarm.snoozed` | `{kind, id, label, ...}` | alarms |
| `fitness.state` | `{active, exercise, reps, hold_seconds, target, stage, feedback, posture, exercises}` (retained) | coach |
| `fitness.posture_alert` | `{score, tips, ...}` | coach |
| `ui.command` | `{action, ...}` e.g. focus widget, set theme, show overlay | AI tools / companion |
| `system.status` | `{camera, mic, ai, music, alarms, fitness, spotify, uptime}` (retained) | engine |
| `system.vision` | `{fps, hands, faces, present}` (retained) | vision |

### 2.3 WebSocket protocol (`/ws`)

All frames are JSON `{ "type": string, ...fields }`.

Server → client:

```jsonc
{ "type": "hello", "role": "kiosk", "screen": {"w":1920,"h":1080}, "config": {...public ui config...} }
{ "type": "event", "topic": "vision.cursor", "data": {"x":0.41,"y":0.62}, "ts": 1735000000.12 }
{ "type": "snapshot", "retained": { "data.weather": {...}, "data.news": {...}, ... } }
{ "type": "layout", "user_id": 0, "widgets": { "clock": {"x":0.5,"y":0.1,"w":0.2,"h":0.15,"visible":true}, ... } }
```

Client → server:

```jsonc
{ "type": "subscribe", "topics": ["vision.*", "voice.*", "assistant.*", "data.*", "ui.*"] }
{ "type": "layout.save", "widget": "clock", "x": 0.5, "y": 0.1, "w": 0.2, "h": 0.15 }
{ "type": "command", "action": "focus_widget", "widget": "weather" }
{ "type": "say", "text": "what's the weather" }          // typed command (companion / debugging)
{ "type": "ping" }
```

Cursor events are sent at camera rate (≈30 Hz); everything else is event-driven.

### 2.4 REST API (`/api`)

| Method & path | Purpose |
|---|---|
| `GET /api/status` | engine health, camera/mic/AI availability |
| `GET /api/pair` | current pairing token + QR (kiosk shows it); `POST /api/pair/claim` from phone |
| `GET/POST/DELETE /api/notes` | notes per user |
| `GET/POST/DELETE /api/events` | calendar events |
| `GET/PUT /api/layout` | widget layout per user |
| `GET/PUT /api/settings` | theme, language, enabled widgets |
| `GET/POST/DELETE /api/users`, `POST /api/users/{id}/faces` | profiles + face enrolment (Phase 2) |
| `POST /api/say` | send a text command to the assistant |

Companion requests carry the pairing token in `Authorization: Bearer <token>`; the kiosk on
`localhost` needs none.

---

## 3. Phases

Every phase ends with a mirror that runs end-to-end and can be demoed.

### Phase 1 — Re-platform (parity + better UX) ✅ done
- [x] 1.1 This document
- [x] 1.2 Engine core: config, event bus, SQLite store
- [x] 1.3 FastAPI server, WebSocket hub, static hosting, pairing tokens
- [x] 1.4 Kiosk UI: clock, weather, news, calendar, notes, motivation; themes; virtual cursor; gesture drag; assistant overlay with live transcript; 1080p and 4K layouts
- [x] 1.5 Vision: camera thread + HandLandmarker (Tasks API), normalised pinch, swipe
- [x] 1.6 Voice: VOSK wake word → VAD capture → Whisper (local `faster-whisper` or OpenAI API) with en/ur detection → LLM with tools → `edge-tts` (Urdu + English voices, pyttsx3 fallback)
- [x] 1.7 Companion PWA: QR pairing, notes, events, widget layout, themes, settings
- [x] 1.8 `run.sh` / `run.bat` for PC; Raspberry Pi `install.sh` + kiosk + systemd
- [x] 1.9 Tests + CI; old PyQt app moved to `legacy/`; README rewritten

**Accept when:** fresh clone → `run.sh` → browser opens full-screen mirror; hand moves cursor and drags widgets; "Hey Mirror, what's the weather" answers out loud in English; "Hey Mirror, موسم کیسا ہے" answers in Urdu; phone scans QR and adds a note that appears on the mirror.

### Phase 1.5 — Music, alarms and timers ✅ done
- [x] `MusicService`: local library (streamed decode, tags via mutagen, fuzzy search by title/artist/album/folder, shuffle, pause/next/previous/volume, auto-duck while listening/speaking) and Spotify backend (OAuth through the mirror's server, playback on the active Spotify Connect device, search for track/artist/album/playlist)
- [x] `AlarmService`: alarms in SQLite (once / every day / weekdays / weekends / chosen days), in-memory timers, 1 s scheduler, synthesized ring tone, spoken announcement through the voice pipeline, snooze, auto-dismiss after `ring_seconds`
- [x] Natural time parsing in English and Urdu ("7", "6:30 am", "half past seven", "quarter to eight", "ساڑھے سات صبح", "پونے نو"), durations ("an hour and a half", "ڈیڑھ گھنٹے"), repeat days
- [x] Intents: play/pause/resume/next/previous/volume/what's playing; set/list/cancel alarm; set/cancel timer; snooze; "stop" dismisses a ringing alarm or pauses music
- [x] REST + WS commands, kiosk now-playing + alarms widgets, ringing overlay, companion Music and Alarms tabs

### Phase 2 — The mirror recognizes you ✅ done
- [x] Face detection → presence (`vision.presence`, with a leave timeout)
- [x] Face enrolment through the mirror camera (`POST /api/users/{id}/faces`, samples over consecutive frames)
- [x] Recognition (YuNet + SFace, cosine match, N-frame confirmation) → `vision.identity`; per-user layouts, notes, calendar, alarms switch automatically
- [x] Greeting by name with time-of-day, at most every 30 min per person, in the person's language
- [x] "How do I look?" → current frame to a vision-capable model (OpenAI / Gemini / Claude / Ollama vision)
- [x] Companion: enrolment flow with live camera preview, memory and workout screens; kiosk: presence-based dimming, enrolment toast

**Accept when:** two enrolled people walk up in turn and each sees their own layout and hears their own name.

### Phase 3 — Real conversation and memory ✅ done
- [x] Sentence-chunked TTS with one-ahead synthesis (first words sooner on long replies)
- [x] Barge-in: speaking over the mirror stops it and it listens immediately (echo-calibrated detector)
- [x] Follow-up window: no wake word needed for 8 s after a reply
- [x] Memory: conversation history per user plus extracted durable facts, both fed to the model; `GET/POST/DELETE /api/users/{id}/facts`
- [x] Proactive morning briefing on first appearance of the day: weather, events, open notes, top headline
- [x] Urdu replies when the user spoke Urdu; Roman Urdu handled by the LLM
- [x] Token-streaming LLM providers: sentences are spoken while the rest of the answer is still being generated; `assistant.partial` events let the kiosk show the text as it forms

### Phase 4 — Fitness and posture coach ✅ done
- [x] PoseLandmarker (Tasks API), every frame during workouts, every 15th frame for posture checks
- [x] Exercise library: squats, lunges, push-ups, bicep curls, shoulder press, sit-ups, jumping jacks, plank (hold timer)
- [x] Rep counting from joint angles with hysteresis; spoken counts and form cues ("go a little lower") with cooldown; auto-stop at target
- [x] Posture monitor (shoulder tilt, forward head, torso collapse) with one gentle reminder per 10 minutes
- [x] Workout history per user (`/api/fitness/history`, `/api/users/{id}/workouts`)
- [x] Kiosk: skeleton + rep overlay, posture chip; companion: Fitness tab with start/stop, live card and history

### Phase 5 — Product (in progress)
- [x] Raspberry Pi installer with kiosk autostart (`scripts/install.sh --service`)
- [x] `scripts/update.sh` (pull, rebuild, restart)
- [x] Plugin guide (`docs/PLUGINS.md`)
- [x] Demo script (`docs/DEMO.md`) and screenshots
- [ ] Read-only root / SD-card image, version banner, pitch deck assets
- [ ] Real-hardware test pass: camera, microphone, speakers, Spotify sign-in, each AI provider with a live key

---

## 4. Repository layout (target)

```
AI-Smart-Gesture-Mirror/
├── mirror/                 Python engine (python -m mirror)
│   ├── core/               config, bus, store
│   ├── vision/             camera, hands, faces, pose
│   ├── voice/              wake, stt, tts, conversation
│   ├── ai/                 providers, tools, memory, briefing
│   ├── services/           weather, news, calendar, notes
│   └── server/             FastAPI app, websocket hub, static/ (built UI)
├── web/                    React UI (kiosk + companion), Vite
├── legacy/                 previous PyQt6 app (kept for reference)
├── scripts/                run.sh, run.bat, install.sh (Pi)
├── system/                 systemd units, kiosk config
├── tests/                  pytest (engine) + Playwright smoke (UI)
├── docs/                   this roadmap, architecture notes, plugin SDK
├── config.example.json
└── README.md
```

---

## 5. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Urdu speech quality | Whisper `small`/`medium` handle Urdu reasonably; cloud Whisper API as the high-quality option. Urdu TTS via `edge-tts` neural voices (`ur-PK-UzmaNeural`, `ur-PK-AsadNeural`). |
| Local STT too slow on Pi | Pi defaults to VOSK (English) + cloud Whisper for Urdu; PC runs `faster-whisper` locally. |
| Face recognition false positives | SFace cosine threshold (0.363 default) + require 3 consistent frames before switching user; never auto-switch mid-conversation. |
| Wake-word misfires | Keep VOSK keyword list tuned; add visual "listening" state so misfires are obvious; follow-up window closes after 8 s. |
| MediaPipe API churn | Only the Tasks API is used; model files are downloaded once into `models/` and versioned in config. |
| Privacy | Everything local by default; cloud calls only for the configured AI/STT provider; camera frames never leave the device except an explicit "how do I look" request. |
