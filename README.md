# Smart Mirror 2.0

A smart mirror that **recognizes you**, **talks back in English and Urdu**, **remembers**, is controlled by **hand gestures** or **your phone**, plays your **music**, wakes you with **alarms**, and **coaches your workouts**. Built as a product: a Python engine, a kiosk web UI, a phone companion app and a one-command install for a PC today and a Raspberry Pi kit tomorrow.

> **Status:** the engine for every feature below is complete and tested; the kiosk and phone screens for face enrolment, presence dimming and the live workout overlay are the next UI step (everything else has its UI). See [`docs/ROADMAP.md`](docs/ROADMAP.md).

![Kiosk UI](docs/images/kiosk.png)

| | |
|---|---|
| ![Alarm ringing](docs/images/ringing.png) | ![Urdu reply](docs/images/kiosk-urdu.png) |
| ![Companion music](docs/images/companion-music.png) | ![Companion alarms](docs/images/companion-alarms.png) |

## What it does

| | |
|---|---|
| **Recognizes you** | Enrol your face through the mirror's camera (one API call today; the phone screen is next). When you walk up, the mirror greets you by name, switches to **your** layout, notes, events and alarms, and gives you a **morning briefing** the first time it sees you each day: weather, today's events, open notes, top headline. |
| **Talks back, in your language** | Say **"Hey Mirror"** and ask anything in English or Urdu. Built-in answers for time, date, weather, news, calendar, notes, music, alarms, timers and workouts; everything else goes to the AI provider you choose (OpenAI, Gemini, Claude or a local Ollama model) with live context. Replies stream sentence by sentence with neural voices (`ur-PK-UzmaNeural` for Urdu). Talk over it and it stops and listens. For 8 s after a reply you can follow up without the wake word. |
| **Remembers** | Conversation history per person plus durable facts it extracts on its own ("User's sister's wedding is on the 14th"), used in later answers and editable from the phone. |
| **Sees you** | "How do I look?" sends the camera frame to a vision model for an honest comment on your outfit and mood. |
| **Gestures** | Point to move a cursor, pinch to grab a widget, drag, release. Pinch-release is a click (buttons work, e.g. Dismiss on a ringing alarm). Swipe to skip tracks or cycle the news. Pinch detection is normalised by hand size, so it works near or far. |
| **Music** | "Play some music", "play Arijit Singh", "گانا چلاؤ", pause, next, volume. Your own files from `music/` or Spotify (Premium) on any Spotify Connect device. Volume ducks while the mirror talks. |
| **Alarms & timers** | "Set an alarm for 7", "wake me at 6:30 on weekdays", "صبح ساڑھے سات بجے الارم لگاؤ", "timer 10 minutes", "remind me in 20 minutes to check the oven". Rings with a tone and a spoken reminder; say "stop" or "snooze", pinch the button, or dismiss from the phone. |
| **Fitness coach** | "Let's do 10 squats" / "count my push-ups" / "اسکواٹس شروع کرو". Rep counting from joint angles with form cues ("go a little lower"), plank timer, jumping jacks, curls, presses, lunges, sit-ups. Counts out loud, stops at your target, saves history. Between workouts it watches your posture and nudges you gently. (On-screen skeleton overlay: next UI step.) |
| **Phone companion** | Scan the QR on the mirror. Notes, events, alarms, timers, music controls, widget layout, themes, reply language, profiles. Installable web app, no app store. (Face enrolment, memory and workout screens: next UI step; the API for them is live.) |
| **Widgets & themes** | Clock, weather, news, calendar, notes, now playing, alarms, a motivation line. Glass cards on near-black, four themes (Aurora, Midnight, Ember, Mono), 720p to 4K. |

Everything local by default: wake word, speech recognition (Whisper), face recognition, gestures and pose all run on the device. Cloud is used only for the AI provider you configure, Spotify, weather and news.

## Quick start (PC)

Requirements: **Python 3.11+**, **Node.js 20+** (to build the UI once), a webcam, a microphone, speakers. Chrome, Chromium or Edge for the kiosk window.

```bash
git clone https://github.com/Hidayatullahsattarkhail/AI-Smart-Gesture-Mirror.git
cd AI-Smart-Gesture-Mirror
./scripts/run.sh          # Windows: scripts\run.bat
```

The first run creates a virtual environment, installs dependencies, builds the web UI, creates `config.json`, downloads the models (hand tracking, face detection and recognition, pose, VOSK wake word, Whisper) and opens the mirror full-screen. **Ctrl+C** in the terminal stops it.

Then edit `config.json`:

| Key | Where to get it | Enables |
|---|---|---|
| `weather.api_key` | [openweathermap.org](https://openweathermap.org/api) (free) | weather |
| `news.api_key` | [newsapi.org](https://newsapi.org) (free for development) | news |
| `ai.provider` + `ai.api_key` | OpenAI, Google AI Studio, Anthropic, or `"ollama"` for a local model | open questions, memory, "how do I look" (needs a vision-capable model) |
| `music.spotify.client_id/secret` | [developer.spotify.com](https://developer.spotify.com/dashboard) | Spotify playback (optional) |

Keys can also come from environment variables: `OPENWEATHER_API_KEY`, `NEWSAPI_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`.

Flags: `./scripts/run.sh --no-camera --no-voice` (UI only), `--no-browser` (serve only), `--port 9000`, `--log-level DEBUG`. Mirror: `http://localhost:8765/?kiosk=1`. Companion: `http://<your-ip>:8765/app` (or scan the QR on the mirror). API docs: `http://localhost:8765/api/docs`.

## Set it up for you

1. **Pair your phone**: scan the QR card on the mirror (or open `/app` and type the 6-digit code).
2. **Create your profile** in the companion (Mirror → Profiles → add). Then, standing in front of the mirror, enrol your face with one request (the phone screen for this is next):
   ```bash
   curl -X POST http://localhost:8765/api/users/1/faces     # collects 5 samples over the next seconds
   curl http://localhost:8765/api/users/1/faces              # → face_count
   ```
3. **Put songs** in `music/` (sub-folders become collections) or connect Spotify from the Music tab.
4. Walk away and come back: the mirror greets you by name.

## Talking to the mirror

```
Hey Mirror, what time is it            Hey Mirror, موسم کیسا ہے؟
Hey Mirror, what's on my calendar      Hey Mirror, add note call the plumber
Hey Mirror, play some music            Hey Mirror, next song / volume down / what's playing
Hey Mirror, set an alarm for 7         Hey Mirror, remind me in 20 minutes to check the oven
Hey Mirror, let's do 10 squats         Hey Mirror, how many so far / stop the workout
Hey Mirror, how do I look?             Hey Mirror, hide the news / ember theme
Hey Mirror                             → "Yes?"  (then just speak)
stop · snooze · five more minutes      (while something rings or plays)
```

Anything else is answered by the AI with the current time, weather, your events, notes, name and remembered facts as context, in the language you spoke.

## Configuration

`config.example.json` is the template; `config.json` is yours (git-ignored). Highlights:

```jsonc
"app":      { "language": "auto" },                     // reply language: auto (match the speaker), en, ur
"server":   { "port": 8765, "open_browser": true, "kiosk": true },
"camera":   { "device_id": 0, "width": 640, "height": 480, "mirror": true },
"gestures": { "smoothing": 0.5, "pinch_threshold": 0.35, "pinch_release_threshold": 0.5 },
"voice":    { "stt_engine": "whisper_local", "whisper_model": "small", "languages": ["en", "ur"],
              "tts_engine": "edge", "barge_in": true, "sentence_streaming": true },
"faces":    { "enabled": true, "greet": true, "match_threshold": 0.363 },
"briefing": { "enabled": true, "from_hour": 5, "to_hour": 12 },
"music":    { "backend": "auto", "folder": "music", "spotify": { "client_id": "", "client_secret": "", "device_name": "" } },
"alarms":   { "ring_seconds": 120, "snooze_minutes": 9 },
"fitness":  { "posture_alerts": true, "count_every": 5 },
"ui":       { "theme": "aurora", "clock_24h": true }
```

Gesture tuning: pinch never detected → raise `pinch_threshold` (0.45); cursor turns red on its own → lower it. Voice: `whisper_model` `medium` on a strong PC for the best Urdu; `stt_engine: "whisper_api"` for cloud Whisper; `vosk` for English-only offline on weak hardware.

## Raspberry Pi

Target: Raspberry Pi 5, Raspberry Pi OS Bookworm 64-bit, USB webcam or Camera Module, USB microphone, speakers.

```bash
./scripts/install.sh --service      # dependencies, UI build, models, config, two systemd services
./scripts/update.sh                 # later: pull, rebuild, restart
```

`smart-mirror.service` runs the engine at boot, `smart-mirror-kiosk.service` opens Chromium full-screen. Logs: `journalctl -u smart-mirror -f`. The installer picks `whisper_model: "base"`; use `whisper_api` for the best Urdu accuracy on a Pi.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q                         # 170+ engine tests
ruff check .
python -m mirror --no-camera --no-voice --no-browser

cd web && npm install
npm run dev                       # Vite on :5173, proxies /api and /ws to the engine
npm run mock && npm run shots     # mock engine + Playwright screenshots
npm run build                     # → mirror/server/static
```

### Architecture

```
mirror/            Python engine  (python -m mirror)
  core/            settings (pydantic), event bus, SQLite store with migrations
  vision/          camera, MediaPipe HandLandmarker, YuNet+SFace faces, PoseLandmarker
  voice/           VOSK wake word, VAD, Whisper STT, edge-tts TTS, speech queue, barge-in
  ai/              intents (en+ur), providers (OpenAI/Gemini/Claude/Ollama, streaming, vision),
                   assistant, memory, briefing, time parsing
  fitness/         exercise maths, rep counter, posture monitor, coach
  services/        weather, news, calendar, notes, music (local + Spotify), alarms
  server/          FastAPI REST, WebSocket hub, pairing, static UI
web/               React + Vite + Tailwind: kiosk (/) and companion (/app)
scripts/           run.sh, run.bat, install.sh (Pi), update.sh
system/            systemd units
tests/             pytest
docs/              ROADMAP (architecture + protocol), PLUGINS (add a widget), DEMO (pitch script)
legacy/            the original PyQt6 app (v1)
```

Engine ⇄ UI protocol: [`docs/ROADMAP.md`](docs/ROADMAP.md#23-websocket-protocol-ws). Adding a widget: [`docs/PLUGINS.md`](docs/PLUGINS.md). Demo flow: [`docs/DEMO.md`](docs/DEMO.md).

## Troubleshooting

- **"Engine is running" page instead of the mirror**: the UI is not built; `cd web && npm install && npm run build` (needs Node 20+).
- **Cursor does not move**: try `camera.device_id` 1 or 2, better light, close other apps using the camera. The status chip top-left shows "Camera off" when the engine could not open it.
- **No voice**: first start downloads VOSK (40 MB) and Whisper (≈500 MB for `small`). Linux: `sudo apt install portaudio19-dev libsndfile1`. List microphones: `python -c "import sounddevice as sd; print(sd.query_devices())"`.
- **It hears itself / never stops**: lower the speaker volume or set `voice.barge_in` to `false`.
- **Not recognised**: enrol again in the light you normally use; lower `faces.match_threshold` slightly (0.33) if it never matches, raise it if it confuses people.
- **Urdu mis-heard as Hindi**: use `whisper_model: "medium"` or `stt_engine: "whisper_api"`.
- **MediaPipe import error on Linux**: `sudo apt install libgles2 libegl1`.
- **Spotify says no device**: open the Spotify app on your phone or PC first; playback needs Premium.

## License

MIT — see [LICENSE](LICENSE).
