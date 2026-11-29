#!/bin/bash
# Stop Compare Model.
# Usage: ./stop.sh            (port 8787)
#        PORT=9000 ./stop.sh  (another port)

cd "$(dirname "$0")" || exit 1
APP_DIR="$(pwd -P)"
PORT="${PORT:-8787}"

PIDS=$(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null)
if [ -z "$PIDS" ]; then
  echo "Compare Model is not running on port $PORT."
  exit 0
fi

for PID in $PIDS; do
  # Only stop our own server.py, never some other program that happens to use the port.
  CMD=$(ps -o command= -p "$PID")
  CWD=$(lsof -a -p "$PID" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')
  if [[ "$CMD" != *server.py* || "$CWD" != "$APP_DIR" ]]; then
    echo "Port $PORT is used by another program (PID $PID: $CMD). Not stopping it."
    continue
  fi

  kill "$PID"
  for _ in $(seq 1 25); do
    kill -0 "$PID" 2>/dev/null || break
    sleep 0.2
  done
  if kill -0 "$PID" 2>/dev/null; then
    kill -9 "$PID"
  fi
  echo "Stopped Compare Model (PID $PID) on port $PORT."
done
