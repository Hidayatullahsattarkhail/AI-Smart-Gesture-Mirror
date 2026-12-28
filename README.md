# Smart Mirror 2.0

A smart mirror that **recognizes you**, **talks back in English and Urdu**, is controlled by **hand gestures** or **your phone**, and will coach your workouts. Built as a product, not a demo: a Python engine, a kiosk web UI, a phone companion app and a one-command install.

> Status: **Phase 1 (re-platform) is complete.** Face recognition, streaming conversation with memory, and the fitness coach are the next phases. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

![Kiosk UI](docs/images/kiosk.png)

## What it does today

| | |
|---|---|
| **Widgets** | Clock, weather, news, upcoming events, notes, a motivation line. Glass cards on a near-black background, four themes, scales from 720p to 4K. |
| **Gestures** | Point with your index finger to move a cursor. Pinch to grab a widget, move, release to drop. Pinch-release without moving is a click. Fast open-hand swipes cycle the news. Pinch detection is normalised by hand size, so it works near or far from the camera. |
| **Voice** | Say **"Hey Mirror"** then ask in English or Urdu: time, date, weather, news, calendar, "add note buy milk", "show my notes", "hide the news", "ember theme", or anything else (sent to the AI). Replies are spoken with neural voices (Urdu: `ur-PK-UzmaNeural`) and shown on the mirror. After a reply the mirror keeps listening for a follow-up for 8 s, no wake word needed. |
| **Music** | "Hey Mirror, play some music" / "play Arijit Singh" / "گانا چلاؤ". Plays your own files from the `music/` folder, or your Spotify (Premium) on any Spotify Connect device. Pause, next, previous, volume, "what's playing", all by voice; the volume ducks while the mirror talks. Now-playing card on the mirror, full controls on the phone. |
| **Alarms & timers** | "Set an alarm for 7", "wake me up at 6:30 every day", "صبح ساڑھے سات بجے الارم لگاؤ", "set a timer for 10 minutes", "remind me in 20 minutes to check the oven". The mirror rings, speaks the reminder in your language, shows a full-screen card; say "stop" or "snooze", pinch the button, or dismiss from your phone. |
| **AI** | OpenAI, Google Gemini, Anthropic Claude or a local Ollama model. The assistant knows the time, the weather, your events and notes, and answers in the language you spoke. |
| **Phone companion** | Scan the QR code on the mirror. Add notes and events, show/hide widgets, reset the layout, pick a theme, set the reply language, type a command. Installable as a web app on iPhone and Android. |
| **Engine** | One Python process: camera thread (MediaPipe Tasks), voice thread (VOSK wake word, Whisper speech-to-text, edge-tts), FastAPI server with a WebSocket hub, SQLite memory. Everything degrades gracefully: no camera, no mic, or no API key just switches that feature off. |

## Quick start (PC)

Requirements: **Python 3.11+**, **Node.js 20+** (to build the UI once), a webcam and a microphone. Chrome, Chromium or Edge for the kiosk window.

```bash
git clone https://github.com/Hidayatullahsattarkhail/AI-Smart-Gesture-Mirror.git
cd AI-Smart-Gesture-Mirror
./scripts/run.sh          # Windows: scripts\run.bat
```

The first run creates a virtual environment, installs dependencies, builds the web UI, creates `config.json`, downloads the hand-tracking and wake-word models, and opens the mirror full-screen. Press **Alt+F4** (or **Cmd+Q**) to close the window; **Ctrl+C** in the terminal stops the engine.

Then edit `config.json` and add your keys:

| Key | Where to get it | Enables |
|---|---|---|
| `weather.api_key` | [openweathermap.org](https://openweathermap.org/api) (free) | weather widget + weather questions |
| `news.api_key` | [newsapi.org](https://newsapi.org) (free for development) | news widget + headlines |
| `ai.api_key` + `ai.provider` | OpenAI / Google AI Studio / Anthropic, or `"ollama"` for a local model | free-form questions |

Keys can also be given as environment variables: `OPENWEATHER_API_KEY`, `NEWSAPI_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`.

Useful flags: `./scripts/run.sh --no-camera --no-voice` (UI only), `--no-browser` (serve only), `--port 9000`, `--log-level DEBUG`.

Open the mirror at `http://localhost:8765/?kiosk=1` and the companion at `http://<your-ip>:8765/app` (or scan the QR card on the mirror).

## Configuration

`config.example.json` is the template; `config.json` is yours (git-ignored). The interesting knobs:

```jsonc
"app":      { "language": "auto" },                 // reply language: auto (match the speaker), en, ur
"server":   { "port": 8765, "open_browser": true, "kiosk": true },
"camera":   { "device_id": 0, "width": 640, "height": 480, "mirror": true },
"gestures": { "smoothing": 0.5, "pinch_threshold": 0.35, "pinch_release_threshold": 0.5 },
"voice":    {
  "wake_word": "hey mirror",
  "stt_engine": "whisper_local",                    // whisper_local | whisper_api | vosk (English only)
  "whisper_model": "small",                         // tiny / base / small / medium (bigger = better Urdu, slower)
  "languages": ["en", "ur"],
  "tts_engine": "edge",                             // edge | openai | pyttsx3
  "voices": { "en": "en-US-AriaNeural", "ur": "ur-PK-UzmaNeural" }
},
"ui":       { "theme": "aurora", "clock_24h": true }
```

Gesture tuning: if a pinch is never detected, raise `pinch_threshold` (e.g. 0.45); if the cursor turns red by itself, lower it. `smoothing` 1.0 is instant and jittery, 0.3 is smooth and slightly laggy.

## Talking to the mirror

```
Hey Mirror, what time is it            →  It is 7:45 PM.
Hey Mirror, what's the weather         →  It is 24 degrees in Islamabad with clear sky.
Hey Mirror, موسم کیسا ہے               →  اسلام آباد میں درجہ حرارت 24 ڈگری ہے اور موسم صاف ہے۔
Hey Mirror, add note call the plumber  →  Note saved.   (appears in the Notes card)
Hey Mirror, what's on my calendar      →  You have 2 upcoming events: Standup at 10:00, …
Hey Mirror, hide the news / show news widget / mono theme
Hey Mirror                             →  Yes?   (then just speak)
```

Anything it does not recognise locally goes to the configured AI provider with the current context (time, weather, events, notes, who you are).

## Music

- **Your files:** drop songs into the `music/` folder (sub-folders become collections: "play bollywood"). Tags are read with mutagen; `Artist - Title.mp3` file names work too.
- **Spotify:** create an app at [developer.spotify.com](https://developer.spotify.com/dashboard), add the redirect URI shown in the companion's Music tab (`http://127.0.0.1:8765/api/music/spotify/callback`), put `client_id` and `client_secret` under `music.spotify` in `config.json` (or env `SPOTIFY_CLIENT_ID` / `SPOTIFY_CLIENT_SECRET`), then press **Connect Spotify** in the companion. Playback happens on whichever Spotify app is active (phone, PC, speaker), or the device named in `music.spotify.device_name`. Spotify's API needs a Premium account.
- `music.backend`: `auto` (Spotify when connected and the local folder is empty, else local), `local`, or `spotify`. Say "play … on Spotify" or "play … from my library" to force one.

## Alarms and timers

```
set an alarm for 7                  → next 7 o'clock (7 AM if you ask at night)
wake me up at 6:30 am on weekdays   → repeating
set an alarm for 9 pm every day
what alarms do I have / cancel the alarm
set a timer for 10 minutes          → "Timer set for 10 minutes."
remind me in 20 minutes to check the oven
stop  ·  snooze  ·  five more minutes
```

Alarms persist across restarts; timers do not. The ring stops by itself after `alarms.ring_seconds` (default 120).

## Phone companion

1. On the mirror, the **Pair your phone** card shows a QR code and a 6-digit code.
2. Scan it (or open `http://<mirror-ip>:8765/app` and type the code). The phone receives a token; the card disappears.
3. Tabs: **Home** (status, type a command), **Notes**, **Events** (one-off, daily or weekly), **Mirror** (widgets on/off, reset layout, theme, reply language), **Profiles** (people; face enrolment arrives in Phase 2).
4. Add it to your home screen for an app-like experience. Manage paired phones with `GET/DELETE /api/pair/devices`.

The REST API is documented live at `http://localhost:8765/api/docs`.

## Raspberry Pi

Tested target: Raspberry Pi 5 with Raspberry Pi OS Bookworm (64-bit), a USB webcam or Camera Module, a USB microphone, speakers or HDMI audio.

```bash
git clone https://github.com/Hidayatullahsattarkhail/AI-Smart-Gesture-Mirror.git
cd AI-Smart-Gesture-Mirror
./scripts/install.sh --service      # installs everything and two systemd services
```

`smart-mirror.service` runs the engine at boot, `smart-mirror-kiosk.service` opens Chromium full-screen on the attached display. Logs: `journalctl -u smart-mirror -f`. The installer picks `whisper_model: "base"` for the Pi; switch `stt_engine` to `whisper_api` for the best Urdu accuracy if you have an OpenAI key.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                         # engine tests (config, bus, store, intents, server, gestures, voice logic)
ruff check .                      # lint
python -m mirror --no-camera --no-voice --no-browser

cd web && npm install
npm run dev                       # Vite dev server on :5173, proxies /api and /ws to the engine on :8765
npm run mock && npm run shots     # mock engine + Playwright screenshots of kiosk and companion
npm run build                     # → mirror/server/static (served by the engine)
```

Set `"server": {"dev_ui_url": "http://localhost:5173"}` to have the engine redirect to the Vite dev server while you work on the UI.

### Architecture

```
mirror/            Python engine  (python -m mirror)
  core/            config (pydantic), event bus, SQLite store
  vision/          camera, MediaPipe HandLandmarker, gesture state machine  (faces, pose next)
  voice/           VOSK wake word, VAD, Whisper STT, edge-tts/pyttsx3 TTS, conversation loop
  ai/              intent router (en + ur), LLM providers, assistant with context + memory
  services/        weather, news, calendar, notes
  server/          FastAPI REST, WebSocket hub, pairing, static UI
web/               React + Vite + Tailwind: kiosk (/) and companion (/app)
scripts/           run.sh, run.bat, install.sh (Raspberry Pi)
system/            systemd units
tests/             pytest
docs/ROADMAP.md    vision, protocol, phases
legacy/            the original PyQt6 app (v1), kept runnable for reference
```

Engine ⇄ UI protocol (WebSocket frames, REST endpoints, event topics) is specified in [`docs/ROADMAP.md`](docs/ROADMAP.md#23-websocket-protocol-ws).

## Roadmap

- **Phase 2 — Recognizes you:** face enrolment from the phone, per-person layouts and notes, greeting by name, presence wake/sleep, "how do I look?" via a vision model.
- **Phase 3 — Real conversation:** streaming speech in and out, interrupt the mirror by talking, memory of past conversations, proactive morning briefing.
- **Phase 4 — Fitness coach:** pose tracking, rep counting with form feedback, posture alerts.
- **Phase 5 — Product:** hardened Pi image, update command, plugin SDK, demo kit.

## Troubleshooting

- **Blank window / "Engine is running" page:** the UI is not built. Run `cd web && npm install && npm run build`, or let `scripts/run.sh` do it (needs Node 20+).
- **Cursor does not move:** check `camera.device_id` (try 1 or 2), good lighting, and that the camera is not used by another app. The status chip top-left shows "Camera off" when the engine could not open it.
- **No voice:** the first start downloads the VOSK (40 MB) and Whisper (≈500 MB for `small`) models; watch the console. On Linux install `portaudio19-dev libsndfile1`. If no speech is heard at all, check the microphone with `python -c "import sounddevice as sd; print(sd.query_devices())"`.
- **Urdu is mis-heard as Hindi:** expected with the smallest models; use `whisper_model: "medium"` on a PC, or `stt_engine: "whisper_api"`.
- **MediaPipe import error on Linux:** `sudo apt install libgles2 libegl1`.

## License

MIT — see [LICENSE](LICENSE).
