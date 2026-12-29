#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh
export WAMV_PORT="${WAMV_PORT:-8766}"
export MARITIME_LOG_HOST="${MARITIME_LOG_HOST:-0.0.0.0}" MARITIME_LOG_PORT="${MARITIME_LOG_PORT:-5760}"
export MARITIME_TELEMETRY_HOST="${MARITIME_TELEMETRY_HOST:-0.0.0.0}" MARITIME_TELEMETRY_PORT="${MARITIME_TELEMETRY_PORT:-5761}"

log=run
headless=false
usage='Использование: ./start.command [--headless|--test] [--client=foxglove|lichtblick|lichtblick-web|none]'
for arg in "$@"; do
    case "$arg" in
        --test)
            export GZ_PARTITION=bpla_sydney_test WAMV_PORT=18766
            export MARITIME_LOG_PORT=0 MARITIME_TELEMETRY_PORT=0
            log=test
            ;;
        --headless) headless=true ;;
        --client=*) MARITIME_CLIENT="${arg#--client=}" ;;
        --help) echo "$usage"; exit 0 ;;
        *) echo "$usage" >&2; exit 1 ;;
    esac
done
configure_viewer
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

# Ноль отключает отдельный сетевой поток; управляющий порт всегда необходим.
for port in "$WAMV_PORT" "$MARITIME_LOG_PORT" "$MARITIME_TELEMETRY_PORT"; do
    if [[ ! "$port" =~ ^(0|[1-9][0-9]{0,4})$ ]] || (( port > 65535 )); then
        echo "Некорректный TCP-порт: $port" >&2; exit 1
    fi
done
if [[ "$WAMV_PORT" == 0 || "$WAMV_PORT" == "$MARITIME_LOG_PORT" || "$WAMV_PORT" == "$MARITIME_TELEMETRY_PORT" ||
      ( "$MARITIME_LOG_PORT" != 0 && "$MARITIME_LOG_PORT" == "$MARITIME_TELEMETRY_PORT" ) ]]; then
    echo "Управляющий, журнальный и телеметрический порты должны различаться." >&2; exit 1
fi
for port in "$WAMV_PORT" "$MARITIME_LOG_PORT" "$MARITIME_TELEMETRY_PORT"; do
    if [[ "$port" != 0 ]] && lsof -nP -iTCP:"$port" -sTCP:LISTEN; then
        echo "Порт $port уже занят." >&2; exit 1
    fi
done

pids=()
cleanup() {
    for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# Начинаем новый сеанс журналов до запуска сетевого чтения и приложений.
for name in server bridge gui logstream; do : > "$log/$name.log"; done
log_server=0
if [[ "$MARITIME_LOG_PORT" != 0 ]]; then
    "$python" -u -m tools.logstream --directory "$log" --host "$MARITIME_LOG_HOST" --port "$MARITIME_LOG_PORT" >"$log/logstream.log" 2>&1 &
    log_server=$!
    pids+=("$log_server")
fi

server_args=(-s -r -v 3 --force-version "$MARITIME_GZ_SIM_VERSION" --render-engine-api-backend "$MARITIME_RENDER_BACKEND")
if [[ "$headless" == true && "$MARITIME_OS" == Linux ]]; then
    server_args+=(--headless-rendering)
fi
gz sim "${server_args[@]}" "$WORLD" >>"$log/server.log" 2>&1 &
server=$!
pids+=("$server")
"$python" -u "$PWD/bridge.py" >>"$log/bridge.log" 2>&1 &
bridge=$!
pids+=("$bridge")
gui=0
if [[ "$headless" == false ]]; then
    gz sim -g -v 3 --force-version "$MARITIME_GZ_SIM_VERSION" --render-engine ogre2 --render-engine-api-backend "$MARITIME_RENDER_BACKEND" >>"$log/gui.log" 2>&1 &
    gui=$!
    pids+=("$gui")
fi

echo "$server $bridge $gui $log_server" > "$log/session.pid"

check_processes() {
    local pid
    for pid in "${pids[@]}"; do
        if ! kill -0 "$pid" 2>/dev/null; then
            tail -n 10 "$log/"*.log
            echo "Процесс PID $pid завершился при запуске." >&2
            exit 1
        fi
    done
}
for ((i=0;i<60;i++)); do
    check_processes
    if grep -q 'WAM-V:' "$log/bridge.log" && grep -q 'Battery:' "$log/bridge.log"; then break; fi
    sleep 1
done

"$python" check.py
check_processes
if [[ "$log" == test ]]; then
    sleep 7
    gz service --force-version "$MARITIME_GZ_TRANSPORT_VERSION" -s /gui/screenshot --reqtype gz.msgs.StringMsg --reptype gz.msgs.Boolean --timeout 6000 --req "data: \"$PWD/test\""
    sleep 2
    exit 0
fi

if [[ "$headless" == true ]]; then
    "$python" -m tools.viewer "$WAMV_PORT" --no-open
else
    "$python" -m tools.viewer "$WAMV_PORT"
fi
if [[ "$MARITIME_LOG_PORT" != 0 ]]; then
    echo "Журналы (TCP): $MARITIME_LOG_HOST:$MARITIME_LOG_PORT"
fi
if [[ "$MARITIME_TELEMETRY_PORT" != 0 ]]; then
    echo "Телеметрия (только чтение): ws://$MARITIME_TELEMETRY_HOST:$MARITIME_TELEMETRY_PORT"
fi
if [[ "$headless" == true ]]; then
    echo "Sydney Regatta запущена без окна. Остановка: Ctrl+C или ./stop.command."
    wait "$server"
else
    echo "Sydney Regatta запущена. Для остановки закройте окно Gazebo."
    wait "$gui"
fi
