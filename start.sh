#!/bin/bash
# Start Compare Model in the background and open it in the browser.
# Stop it with ./stop.sh. Server output goes to server.log.
# Usage: ./start.sh            (port 8787)
#        PORT=9000 ./start.sh  (another port)

cd "$(dirname "$0")" || exit 1
PORT="${PORT:-8787}"
URL="http://127.0.0.1:$PORT"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found. Install Python 3 from https://www.python.org/downloads/"
  exit 1
fi

if [ ! -f .env ] || ! grep -q '^OPENROUTER_API_KEY=.' .env; then
  echo "Warning: OPENROUTER_API_KEY is missing from .env. You can browse models, but tests will fail."
fi

# Already running? Just open it.
if curl -s -o /dev/null "$URL/api/models"; then
  echo "Compare Model is already running at $URL"
  open "$URL"
  exit 0
fi

if lsof -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port $PORT is used by another program. Try: PORT=9000 ./start.sh"
  exit 1
fi

LOG="server.log"
echo "Starting Compare Model at $URL"
PORT="$PORT" nohup python3 server.py >"$LOG" 2>&1 &
PID=$!

# Wait for the server to answer, then open the browser.
for _ in $(seq 1 50); do
  if curl -s -o /dev/null "$URL/"; then
    echo "Compare Model is running (PID $PID). Stop it with ./stop.sh. Logs: $LOG"
    open "$URL"
    exit 0
  fi
  if ! kill -0 "$PID" 2>/dev/null; then
    echo "Compare Model failed to start. Last lines of $LOG:"
    tail -n 20 "$LOG"
    exit 1
  fi
  sleep 0.2
done

echo "Compare Model started (PID $PID) but is not answering yet. Check $LOG."
