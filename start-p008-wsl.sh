#!/bin/bash
# Интерактивный P008 в WSLg. Отдельный каталог на хосте переживает удаление контейнера.
set -euo pipefail
cd -P "$(dirname "$0")"

usage='Использование: P008_LAN_HOST=192.168.1.30 ./start-p008-wsl.sh [--pnp-off] [--client=foxglove|lichtblick|lichtblick-web|none]'
for arg in "$@"; do
    case "$arg" in
        --pnp-off|--client=foxglove|--client=lichtblick|--client=lichtblick-web|--client=none) ;;
        --help) echo "$usage"; exit 0 ;;
        *) echo "$usage" >&2; exit 2 ;;
    esac
done
if [[ -z "${DISPLAY:-}" || ! -d /mnt/wslg/.X11-unix || ! -e /dev/dxg ]]; then
    echo "Нужны WSLg, DISPLAY, /mnt/wslg/.X11-unix и /dev/dxg." >&2
    exit 1
fi

fixture="$PWD/tests/fixtures/p008"
owner="$(id -u):$(id -g)"
command -v python3 >/dev/null
docker compose build ros2 simulator
mkdir -p run
out=$(mktemp -d "$PWD/run/p008-XXXXXXXX")
echo "Файлы на хосте: $out"
mkdir "$out/inputs"
cp "$fixture/"*.xacro "$fixture/"*.json "$out/inputs/"
cp sim/models/wam-v/model.sdf bridge/config/environment.toml "$out/inputs/"
revision=$(git rev-parse --verify HEAD 2>/dev/null || echo unavailable)
docker compose run --rm --no-deps -T --user "$owner" \
    -v "$fixture:/opt/p008:ro" -v "$out:/out" ros2 bash /opt/p008/generate.sh /out

# Compose передаёт Ctrl+C контейнеру. Упаковка на хосте начинается после закрытия MCAP.
status=0
trap ':' INT
docker compose -f compose.yaml -f compose.wslg.yaml run --rm --no-deps \
    --name maritime-p008 --user "$owner" -e HOME=/tmp -e WAMV_RECORD_DISABLE=0 \
    -e WAMV_PORT="${P008_CONTROL_PORT:-18766}" -e MARITIME_CODE_REVISION="$revision" \
    -e P008_LAN_HOST="${P008_LAN_HOST:-0.0.0.0}" \
    -e P008_LOG_PORT="${P008_LOG_PORT:-15760}" -e P008_TELEMETRY_PORT="${P008_TELEMETRY_PORT:-15761}" \
    -v "$out:/opt/maritime/tests/fixtures/p008/generated" \
    simulator ./start-p008.command "$@" 2>&1 | tee -i "$out/console.log" || status=$?
trap - INT
python3 -B -m tools.p008.archive "$out"
exit "$status"
