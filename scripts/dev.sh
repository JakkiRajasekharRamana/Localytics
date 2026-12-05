#!/usr/bin/env bash
# Local development: start the API on 127.0.0.1:8766, wait until it is healthy, then run the Vite
# dev server for web/ (which proxies /api/localytics to the API). Ctrl-C stops both.
#   scripts/dev.sh
#   LOCALYTICS_PYTHON=.venv/bin/python scripts/dev.sh
# Local development only: this is not a deployment script.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${LOCALYTICS_PYTHON:-python3}"
HOST=127.0.0.1
PORT=8766
HEALTH="http://$HOST:$PORT/api/health"

cd "$ROOT"
"$PYTHON" -m api --host "$HOST" --port "$PORT" &
API_PID=$!

stop_api() {
  if kill -0 "$API_PID" 2>/dev/null; then
    kill "$API_PID" 2>/dev/null || true
    wait "$API_PID" 2>/dev/null || true
  fi
}
trap stop_api EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Waiting for the API at $HEALTH ..."
for _ in $(seq 1 60); do
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo "The API stopped before it was ready (see the error above)." >&2
    exit 1
  fi
  if "$PYTHON" -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2)" "$HEALTH" 2>/dev/null; then
    echo "API ready."
    break
  fi
  sleep 0.5
done
if ! "$PYTHON" -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2)" "$HEALTH" 2>/dev/null; then
  echo "The API did not answer $HEALTH within 30 seconds." >&2
  exit 1
fi

cd "$ROOT/web"
if [ ! -d node_modules ]; then
  npm ci
fi
npm run dev -- --host 127.0.0.1 --strictPort
