#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh
export WAMV_PORT=8766

log=run
headless=false
case "${1:-}" in
    --test)
        export GZ_PARTITION=bpla_sydney_test WAMV_PORT=18766
        log=test
        ;;
    --headless) headless=true ;;
    "") ;;
    *) echo "Использование: ./start.command [--headless|--test]" >&2; exit 1 ;;
esac
if [[ "$headless" == false ]]; then require_gui; fi
mkdir -p "$log"
python=.venv/bin/python

if [[ ! -x "$python" ]]; then
    echo "Нет Python-окружения $python. См. README.md."
    exit 1
fi
if ! command -v gz >/dev/null; then
    echo "Gazebo не установлен. См. README.md."
    exit 1
fi
if [[ ! -f "build/libWavefieldControl$MARITIME_LIBRARY_SUFFIX" || ! -f "build/libWaveVisual$MARITIME_LIBRARY_SUFFIX" || ! -f "build/libWamvDrive$MARITIME_LIBRARY_SUFFIX" ]]; then
    echo "Плагины не собраны для $MARITIME_OS. Выполните ./build.command."
    exit 1
fi

if lsof -nP -iTCP:"$WAMV_PORT" -sTCP:LISTEN; then
    echo "Порт $WAMV_PORT уже занят. Если окно закрыто, откройте gui.command."
    exit 1
fi

pids=()
cleanup() {
    for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
trap 'exit 130' INT TERM

server_args=(-s -r -v 3 --force-version "$MARITIME_GZ_SIM_VERSION" --render-engine-api-backend "$MARITIME_RENDER_BACKEND")
if [[ "$headless" == true && "$MARITIME_OS" == Linux ]]; then
    server_args+=(--headless-rendering)
fi
gz sim "${server_args[@]}" "$WORLD" >"$log/server.log" 2>&1 &
server=$!
pids+=("$server")
"$python" "$PWD/bridge.py" >"$log/bridge.log" 2>&1 &
bridge=$!
pids+=("$bridge")
gui=0
if [[ "$headless" == false ]]; then
    gz sim -g -v 3 --force-version "$MARITIME_GZ_SIM_VERSION" --render-engine ogre2 --render-engine-api-backend "$MARITIME_RENDER_BACKEND" >"$log/gui.log" 2>&1 &
    gui=$!
    pids+=("$gui")
fi

echo "$server $bridge $gui" > "$log/session.pid"

for ((i=0;i<60;i++)); do
    if ! kill -0 "${pids[@]}" 2>/dev/null; then
        tail -n 10 "$log/"*.log
        exit 1
    fi
    if grep -q 'WAM-V:' "$log/bridge.log" && grep -q 'Battery:' "$log/bridge.log"; then break; fi
    sleep 1
done

"$python" check.py
if [[ "$log" == test ]]; then
    sleep 7
    gz service --force-version "$MARITIME_GZ_TRANSPORT_VERSION" -s /gui/screenshot --reqtype gz.msgs.StringMsg --reptype gz.msgs.Boolean --timeout 6000 --req "data: \"$PWD/test\""
    sleep 2
    exit 0
fi

if [[ "$MARITIME_OS" == Darwin ]]; then
    open "foxglove://open?ds=foxglove-websocket&ds.url=ws://127.0.0.1:$WAMV_PORT" || true
fi
echo "Foxglove: ws://127.0.0.1:$WAMV_PORT"
if [[ "$headless" == true ]]; then
    echo "Sydney Regatta запущена без окна. Остановка: Ctrl+C или ./stop.command."
    wait "$server"
else
    echo "Sydney Regatta запущена. Для остановки закройте окно Gazebo."
    wait "$gui"
fi
