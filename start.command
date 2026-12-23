#!/bin/bash

set -eu
cd -P "$(dirname "$0")"
source env.sh
export WAMV_PORT=8766

log=run

if [[ "${1:-}" == "--test" ]]; then
    export GZ_PARTITION=bpla_sydney_test WAMV_PORT=18766
    log=test
fi
mkdir -p "$log"
python=.venv/bin/python

if [[ ! -x "$python" ]]; then
    echo "Нет Python-окружения $python. См. README.md."
    exit 1
fi

if lsof -nP -iTCP:"$WAMV_PORT" -sTCP:LISTEN; then
    echo "Порт $WAMV_PORT уже занят. Если окно закрыто, откройте gui.command."
    exit 1
fi

for lib in Waves PublisherPlugin Surface WaveVisual PropellerLoad WamvKeys WamvDrive; do
    if [[ ! -f "build/lib$lib.dylib" ]]; then
        ./build.command
        break
    fi
done

pids=()

cleanup() {
    for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
}

trap cleanup EXIT
trap 'exit 130' INT TERM

gz sim -s -r -v 3 --render-engine-api-backend metal "$WORLD" >"$log/server.log" 2>&1 &

server=$!
pids+=("$server")
"$python" "$PWD/bridge.py" >"$log/bridge.log" 2>&1 &
bridge=$!
pids+=("$bridge")
gz sim -g -v 3 --render-engine ogre2 --render-engine-api-backend metal >"$log/gui.log" 2>&1 &
gui=$!
pids+=("$gui")

echo "$server $bridge $gui" > "$log/session.pid"

for ((i=0;i<60;i++)); do
    if ! kill -0 "$server" "$bridge" "$gui" 2>/dev/null; then
        tail -n 10 "$log/"*.log
        exit 1
    fi
    if grep -q 'WAM-V:' "$log/bridge.log" && grep -q 'Battery:' "$log/bridge.log"; then break; fi
    sleep 1
done

"$python" check.py
if [[ "$log" == test ]]; then
    sleep 7
    gz service -s /gui/screenshot --reqtype gz.msgs.StringMsg --reptype gz.msgs.Boolean --timeout 6000 --req "data: \"$PWD/test\""
    sleep 2
    exit 0
fi

open "foxglove://open?ds=foxglove-websocket&ds.url=ws://127.0.0.1:$WAMV_PORT"
echo "Sydney Regatta запущена. Для остановки закройте окно Gazebo."

wait "$gui"
