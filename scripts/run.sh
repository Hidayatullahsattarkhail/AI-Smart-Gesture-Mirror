#!/usr/bin/env bash
# Start the Smart Mirror on a PC (Linux / macOS / Git Bash on Windows).
# First run: creates a virtualenv, installs dependencies, builds the web UI, creates config.json.
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  echo "Creating virtual environment…"
  "$PY" -m venv .venv
fi
if [ -f .venv/Scripts/activate ]; then . .venv/Scripts/activate; else . .venv/bin/activate; fi

# Install / update Python dependencies only when requirements.txt changed.
REQ_HASH=$(sha256sum requirements.txt 2>/dev/null | cut -c1-16 || shasum -a 256 requirements.txt | cut -c1-16)
if [ ! -f .venv/.req-hash ] || [ "$(cat .venv/.req-hash)" != "$REQ_HASH" ]; then
  echo "Installing Python dependencies…"
  python -m pip install --upgrade pip >/dev/null
  python -m pip install -r requirements.txt
  echo "$REQ_HASH" > .venv/.req-hash
fi

# Build the web UI if it is missing or older than the sources.
if command -v npm >/dev/null 2>&1; then
  if [ ! -f mirror/server/static/index.html ] || [ -n "$(find web/src web/index.html -newer mirror/server/static/index.html 2>/dev/null | head -1)" ]; then
    echo "Building web UI…"
    (cd web && [ -d node_modules ] || npm install) && (cd web && npm run build)
  fi
elif [ ! -f mirror/server/static/index.html ]; then
  echo "Node.js/npm not found: install Node 20+ from https://nodejs.org to build the UI, or run 'npm run dev' elsewhere."
fi

[ -f config.json ] || { cp config.example.json config.json; echo "Created config.json — add your API keys to it."; }

exec python -m mirror "$@"
