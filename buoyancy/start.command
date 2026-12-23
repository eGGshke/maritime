#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
export PATH="/opt/homebrew/bin:$PATH"
export GZ_PARTITION=bpla_intro GZ_IP=127.0.0.1
if lsof -nP -iTCP:8765 -sTCP:LISTEN; then
  echo 'Порт 8765 уже занят. Проверьте, запущен ли стенд.'
  exit 1
fi
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
trap 'exit 130' INT TERM
gz sim -s -r -v 3 graded_buoyancy.sdf &
pids+=($!)
gz sim -g -v 3 --render-engine ogre2 --render-engine-api-backend metal &
gui=$!
pids+=("$gui")
../.venv/bin/python bridge.py &
pids+=($!)
sleep 3
../.venv/bin/python check.py
open 'foxglove://open?ds=foxglove-websocket&ds.url=ws://127.0.0.1:8765'
wait "$gui"
