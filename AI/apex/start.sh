#!/usr/bin/env bash
# ── Apex quick-start script ───────────────────────────────────────────────────
# Run from the apex/ directory:   bash start.sh
# Starts Redis (if not running) then Gunicorn on port 5000.
# Set PORT env var to use a different port.
set -euo pipefail

PORT="${PORT:-5000}"
WORKERS="${WORKERS:-4}"
APEX_DIR="$(cd "$(dirname "$0")" && pwd)"

cd "$APEX_DIR"

# ── 1. Redis ──────────────────────────────────────────────────────────────────
if command -v redis-cli &>/dev/null && redis-cli ping &>/dev/null 2>&1; then
  echo "[apex] Redis already running."
else
  echo "[apex] Starting Redis..."
  if command -v systemctl &>/dev/null && systemctl is-enabled redis-server &>/dev/null 2>&1; then
    sudo systemctl start redis-server
  else
    redis-server --daemonize yes --logfile /tmp/redis-apex.log
  fi
  sleep 1
  redis-cli ping || { echo "[apex] ERROR: Redis did not start."; exit 1; }
  echo "[apex] Redis started."
fi

# ── 2. Activate virtualenv (if present) ───────────────────────────────────────
if [ -f "$APEX_DIR/venv/bin/activate" ]; then
  # shellcheck disable=SC1091
  source "$APEX_DIR/venv/bin/activate"
  echo "[apex] virtualenv activated."
fi

# ── 3. Gunicorn ───────────────────────────────────────────────────────────────
echo "[apex] Starting Gunicorn on 0.0.0.0:$PORT with $WORKERS workers..."
exec gunicorn app:app \
  --bind "0.0.0.0:$PORT" \
  --workers "$WORKERS" \
  --worker-class gevent \
  --timeout 120 \
  --keep-alive 5 \
  --log-level info \
  --access-logfile - \
  --error-logfile -
