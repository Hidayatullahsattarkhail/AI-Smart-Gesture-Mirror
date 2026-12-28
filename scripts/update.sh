#!/usr/bin/env bash
# Update an installed mirror to the latest code: pull, reinstall changed dependencies, rebuild the UI,
# restart the services if they are installed.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "==> Pulling latest code"
git pull --ff-only
if [ -f .venv/bin/activate ]; then . .venv/bin/activate; elif [ -f .venv/Scripts/activate ]; then . .venv/Scripts/activate; fi
echo "==> Python dependencies"
python -m pip install -q -r requirements.txt
if command -v npm >/dev/null 2>&1; then
  echo "==> Web UI"
  (cd web && npm install --no-audit --no-fund >/dev/null && npm run build)
fi
if systemctl list-unit-files 2>/dev/null | grep -q '^smart-mirror.service'; then
  echo "==> Restarting services"
  sudo systemctl restart smart-mirror.service
  sudo systemctl restart smart-mirror-kiosk.service || true
fi
echo "==> Done: $(git log --oneline -1)"
