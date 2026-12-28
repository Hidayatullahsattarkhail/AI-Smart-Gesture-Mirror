# Legacy PyQt6 app (v1)

This folder holds the original desktop application: a PyQt6 window with draggable widgets,
MediaPipe hand tracking (legacy `mp.solutions` API) and VOSK voice commands.
It is kept for reference and still runs on its own:

```bash
cd legacy
python -m pip install -r requirements.txt     # needs MediaPipe < 1.0, so Python 3.11 is recommended
cp config.example.json config.json            # add your API keys
python main.py
```

The current product lives in `mirror/` (Python engine) and `web/` (kiosk UI + phone companion).
See `../docs/ROADMAP.md`.
