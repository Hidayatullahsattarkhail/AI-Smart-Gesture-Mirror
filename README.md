# Smart Mirror - Gesture & Voice Controlled Display

A smart mirror application with gesture and voice control, featuring draggable widgets, virtual cursor, and minimalist design.

## Features

### ✅ Core Functionality
- **Widgets**: Clock, Weather, Calendar, News, Notes
- **Gesture Control**: Index finger cursor tracking within widget window
- **Drag & Drop**: Pinch to drag widgets, release to drop
- **Virtual Cursor**: Visual cursor overlay (not system cursor)
- **Voice Commands**: Offline "Hey Mirror" wake word (VOSK) with spoken replies
- **AI Assistant**: Free-form questions answered by OpenAI, Google Gemini or a local Ollama model
- **Minimalist Design**: Clean, modern UI with dark theme

### 🎯 Gesture Controls
- **Index Finger**: Move cursor within widget area
- **Pinch (Thumb + Index)**: Start dragging widget
- **Unpinch**: Release widget
- **Cursor Boundary**: Only tracks gestures within widget window

### 🎤 Voice Commands
- **Wake Word**: "Hey Mirror" (fully offline, powered by VOSK; the model downloads automatically on first run)
- **Commands** (say them after the wake word, or say "Hey Mirror" alone and wait for the prompt):
  - "what time is it" / "show clock"
  - "what's the date" / "what day is it"
  - "what's the weather" / "temperature"
  - "show news" / "headlines"
  - "what's on my calendar" / "my schedule"
  - "add note buy milk" / "write note ..."
  - "show my notes" / "read my notes"
  - "open YouTube" / "open Google"
  - "lights on" / "lights off" (mock smart-home action)
  - "help"
  - Anything else is sent to the AI assistant (if configured)

## Prerequisites

- **Python**: 3.9+
- **OS**: Windows 10/11, Linux (Raspberry Pi OS recommended), macOS
- **Hardware**: 
  - Webcam or OAK-D camera
  - Microphone (for voice commands)
  - Display with two-way mirror (optional)

## Installation

### 1. Clone & Setup
```bash
git clone https://github.com/Hidayatullahsattarkhail/AI-Smart-Gesture-Mirror.git
cd AI-Smart-Gesture-Mirror
```

### 2. Install Dependencies
Python 3.11 is recommended (MediaPipe wheels lag behind the newest Python releases).
```bash
pip install -r requirements.txt
```
On Windows you can run `quick_install.bat` instead; it also creates `config.json` for you.

**Note for Raspberry Pi:**
```bash
sudo apt-get update
sudo apt-get install python3-opencv python3-pyaudio libatlas-base-dev portaudio19-dev
```

**Note for Windows:**
- PyAudio might need Visual C++ Build Tools
- Or use pre-built wheels: `pip install pipwin && pipwin install pyaudio`

### 3. Configuration
Copy the example config and add your API keys:
```bash
cp config.example.json config.json
```
- **Weather**: [OpenWeatherMap](https://openweathermap.org/) API key
- **News**: [NewsAPI](https://newsapi.org/) API key
- **AI** (optional): set `ai.provider` to `openai`, `google` or `ollama` and add the matching key
  - OpenAI: [platform.openai.com](https://platform.openai.com/)
  - Google Gemini: [aistudio.google.com](https://aistudio.google.com/)
  - Ollama: no key needed; runs a local model (set `ai.model`, e.g. `llama3`)

The app still starts without `config.json` (it falls back to the example), but weather, news and AI show "API Key Required" until keys are added.

### 4. Run Application
```bash
python main.py
```

**Controls:**
- `F11`: Toggle fullscreen
- `ESC`: Exit application

## Configuration

`config.json` (see `config.example.json` for the full template):

```json
{
    "app": { "name": "Smart Mirror", "fullscreen": true },
    "weather": {
        "api_key": "YOUR_OPENWEATHERMAP_API_KEY",
        "city": "Islamabad",
        "units": "metric",
        "update_interval_min": 10
    },
    "news": {
        "api_key": "YOUR_NEWSAPI_KEY",
        "source": "bbc-news",
        "update_interval_min": 30
    },
    "calendar": { "max_events": 5 },
    "ai": {
        "provider": "openai",
        "api_key": "YOUR_OPENAI_API_KEY",
        "model": "gpt-4o-mini",
        "api_url": "http://localhost:11434/api/generate"
    },
    "camera": { "device_id": 0, "width": 640, "height": 480, "use_oakd": false },
    "gestures": {
        "enabled": true,
        "smoothing": 0.5,
        "pinch_threshold": 0.35,
        "pinch_release_threshold": 0.5,
        "drag_threshold_px": 10
    },
    "voice": {
        "enabled": true,
        "wake_word": "hey mirror",
        "model": "vosk-model-small-en-us-0.15"
    }
}
```

Notes:
- `gestures.pinch_threshold` is the thumb-to-index distance **relative to hand size**, so it behaves the same whether your hand is near or far from the camera. Lower = must pinch tighter. `pinch_release_threshold` must be higher than it (hysteresis prevents flicker).
- `gestures.smoothing`: 1.0 = no smoothing (fast, jittery), 0.2 = very smooth (laggy).
- Set `gestures.enabled` or `voice.enabled` to `false` to run without a camera or microphone.

## Usage

### Gesture Control
1. **Point with index finger** - Cursor follows your finger within the widget area
2. **Pinch (thumb + index)** - Start dragging a widget
3. **Move while pinching** - Drag the widget
4. **Release pinch** - Drop the widget

### Voice Control
1. Say **"Hey Mirror"** followed by a command, e.g. "Hey Mirror, what's the weather"
2. Or say **"Hey Mirror"** alone, wait for "Yes? How can I help?", then speak the command
3. The mirror answers out loud, shows the reply at the bottom of the screen and brings the relevant widget to the front
4. The microphone is muted while the mirror is speaking so it never answers itself

### Widgets
- **Clock**: Shows current time and date
- **Weather**: Displays temperature and conditions
- **Calendar**: Shows upcoming events
- **News**: Scrolls through news headlines
- **Notes**: Text editor for quick notes (auto-saves)

## Architecture

### Technology Stack
- **UI Framework**: PyQt6 (migrated from Tkinter)
- **Hand Tracking**: MediaPipe
- **Computer Vision**: OpenCV
- **Voice Recognition**: VOSK (offline)
- **Text-to-Speech**: pyttsx3
- **AI**: OpenAI / Google Gemini / Ollama (optional)

### Threading model
The Qt UI thread only paints. Camera + MediaPipe run on a gesture thread, the microphone + VOSK on a voice thread, text-to-speech on its own worker, voice commands (including AI and weather lookups) on a command worker, and weather/news HTTP requests on short-lived background threads. Everything reports back to the UI through Qt signals, so the clock never freezes while the mirror waits on the network.

### Key Components
- `main.py`: Application entry point
- `modules/gesture_controller.py`: Hand tracking and gesture recognition
- `modules/ui_manager.py`: UI management and widget coordination
- `modules/voice_controller.py`: Wake word, speech recognition and text-to-speech
- `modules/command_processor.py`: Turns recognised speech into replies and UI actions
- `modules/ai_assistant.py`: OpenAI / Gemini / Ollama backends
- `ui/draggable_widget.py`: Base class for draggable widgets
- `ui/virtual_cursor.py`: Virtual cursor overlay

## Autostart on Raspberry Pi

1. Copy the service file:
   ```bash
   sudo cp system/smart_mirror.service /etc/systemd/system/
   ```

2. Edit the service file to set the correct path:
   ```bash
   sudo nano /etc/systemd/system/smart_mirror.service
   ```

3. Reload and enable:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable smart_mirror.service
   sudo systemctl start smart_mirror.service
   ```

## Troubleshooting

### Camera Issues
- Check camera permissions
- Try different `device_id` values (0, 1, 2...)
- For OAK-D, ensure USB connection and drivers

### Gesture Not Working
- Ensure good lighting
- Keep hand within camera view
- Check camera is not blocked
- Adjust `sensitivity` in config.json

### Voice Commands Not Working
- Check microphone permissions
- Watch the console: it prints `Heard: ...` for every recognised phrase, so you can see what VOSK understood
- The first run downloads the VOSK model (about 40 MB); make sure the mirror has internet access that one time
- List microphones: `python -c "import pyaudio; p=pyaudio.PyAudio(); print([p.get_device_info_by_index(i)['name'] for i in range(p.get_device_count())])"`

### Widgets Not Dragging
- The cursor turns red while a pinch is detected; if it never turns red, raise `gestures.pinch_threshold` in `config.json` (e.g. 0.45)
- If it flickers red, lower `pinch_threshold` or raise `pinch_release_threshold`
- Ensure the cursor is over the widget when you pinch; the widget glows while it is being dragged

## Development

### Project Structure
```
smart_mirror/
├── main.py                 # Application entry
├── config.example.json     # Configuration template (copy to config.json)
├── modules/                # Core modules
│   ├── gesture_controller.py
│   ├── ui_manager.py
│   ├── voice_controller.py
│   └── [services]
├── ui/                     # UI components
│   ├── virtual_cursor.py
│   ├── draggable_widget.py
│   └── components/
├── gestures/               # Gesture recognition
│   ├── camera.py
│   ├── gesture_recognizer.py
│   └── cursor_controller.py
└── system/                 # System files
```

## License

This project is open source. Feel free to modify and use as needed.

## Credits

- MediaPipe for hand tracking
- PyQt6 for UI framework
- OpenCV for computer vision
