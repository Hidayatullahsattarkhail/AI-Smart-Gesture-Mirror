#!/usr/bin/env bash
# Smart Mirror installer for Raspberry Pi OS (Bookworm, 64-bit) and Debian/Ubuntu.
#
#   ./scripts/install.sh            install dependencies, build the UI, create config.json
#   ./scripts/install.sh --service  …and install systemd services (engine + Chromium kiosk) that start on boot
#
# Re-running is safe.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
USER_NAME="${SUDO_USER:-$(id -un)}"
INSTALL_SERVICE=0
[ "${1:-}" = "--service" ] && INSTALL_SERVICE=1

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

say "System packages"
sudo apt-get update -q
sudo apt-get install -y -q \
  python3 python3-venv python3-dev python3-pip git curl \
  portaudio19-dev libportaudio2 libsndfile1 \
  libgles2 libegl1 libgl1 libxkbcommon0 libatlas-base-dev \
  espeak-ng alsa-utils

# Chromium for the kiosk window (package name differs between distributions)
if ! command -v chromium >/dev/null 2>&1 && ! command -v chromium-browser >/dev/null 2>&1; then
  sudo apt-get install -y -q chromium || sudo apt-get install -y -q chromium-browser || true
fi

say "Node.js 22 (for building the web UI)"
NODE_MAJOR=$(node -v 2>/dev/null | sed 's/^v\([0-9]*\).*/\1/' || echo 0)
if [ "${NODE_MAJOR:-0}" -lt 20 ]; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
  sudo apt-get install -y -q nodejs
fi

say "Python environment"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip wheel >/dev/null
python -m pip install -r requirements.txt

say "Web UI"
(cd web && npm ci && npm run build)

say "Configuration"
if [ ! -f config.json ]; then
  cp config.example.json config.json
  # Raspberry Pi defaults: lighter Whisper model, no auto-opened browser (the kiosk service does that).
  python - <<'EOF'
import json
cfg = json.load(open("config.json"))
cfg.setdefault("server", {})["open_browser"] = False
cfg.setdefault("voice", {})["whisper_model"] = "base"
json.dump(cfg, open("config.json", "w"), indent=4, ensure_ascii=False)
EOF
  echo "Created config.json (edit it to add your API keys)."
fi

say "Downloading models (hand tracking, wake word) so first start is fast"
python - <<'EOF' || echo "Model download skipped (offline?). They will download on first start."
from mirror.core.config import load_settings
from mirror.vision.models import ensure_model
from mirror.voice.wake import ensure_vosk_model
s = load_settings()
ensure_model(s.models_dir, s.gestures.hand_model)
ensure_vosk_model(s.models_dir, s.voice.vosk_model)
EOF

if [ "$INSTALL_SERVICE" = "1" ]; then
  say "systemd services"
  CHROME=$(command -v chromium-browser || command -v chromium || echo chromium)
  for unit in smart-mirror.service smart-mirror-kiosk.service; do
    sed -e "s|__USER__|$USER_NAME|g" -e "s|__ROOT__|$ROOT|g" -e "s|__CHROMIUM__|$CHROME|g" \
        "system/$unit" | sudo tee "/etc/systemd/system/$unit" >/dev/null
  done
  sudo systemctl daemon-reload
  sudo systemctl enable --now smart-mirror.service
  sudo systemctl enable smart-mirror-kiosk.service
  sudo systemctl restart smart-mirror-kiosk.service || true
  echo "Services installed. Logs: journalctl -u smart-mirror -f"
fi

say "Done"
echo "Start manually:   ./scripts/run.sh"
echo "Companion app:    http://$(hostname -I | awk '{print $1}'):8765/app   (scan the QR code on the mirror)"
