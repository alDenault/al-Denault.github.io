#!/usr/bin/env bash
# One-command local run: sets up Python + Node dependencies (first time only), builds the screens,
# and serves the whole app at http://localhost:8000
#
#   ./start.sh           only this computer can open it
#   ./start.sh --phone   phones on the same Wi-Fi can open it too (prints the address to type)
set -euo pipefail
cd "$(dirname "$0")"

HOST=127.0.0.1
if [ "${1:-}" = "--phone" ]; then HOST=0.0.0.0; fi

if [ ! -d .venv ]; then
  echo "Creating Python virtual environment (first run only)..."
  python3 -m venv .venv
fi
source .venv/bin/activate 2>/dev/null || source .venv/Scripts/activate
pip install -q -r backend/requirements.txt

if [ ! -d frontend/node_modules ]; then
  echo "Installing frontend packages (first run only)..."
  (cd frontend && npm install --no-fund --no-audit)
fi
echo "Building the frontend..."
(cd frontend && npm run build --silent)

echo ""
echo "MenoEase is running (Ctrl+C to stop):"
echo "  Showcase site (laptop):  http://localhost:8000"
echo "  Phone app:               http://localhost:8000/app/"
if [ "$HOST" = "0.0.0.0" ]; then
  IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}' || true)
  echo "  On your phone (same Wi-Fi), open:  http://${IP:-YOUR-LAPTOP-IP}:8000/app/"
fi
cd backend
exec uvicorn menoease_api.main:app --host "$HOST" --port 8000
