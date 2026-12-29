#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh

variant=pnp_true
regenerate=false
for arg in "$@"; do
    case "$arg" in
        --pnp-off) variant=pnp_false ;;
        --regenerate) regenerate=true ;;
        --client=*) MARITIME_CLIENT="${arg#--client=}" ;;
        --help) echo "Использование: ./start-p008.command [--pnp-off] [--regenerate] [--client=foxglove|lichtblick|lichtblick-web|none]"; exit 0 ;;
        *) echo "Неизвестный параметр: $arg. См. --help." >&2; exit 2 ;;
    esac
done
configure_viewer
require_gui
python=.venv/bin/python
if [[ ! -x "$python" ]]; then
    echo "Нет Python-окружения $python. См. README.md." >&2; exit 1
fi
if ! command -v gz >/dev/null; then
    echo "Gazebo не установлен. См. README.md." >&2; exit 1
fi
for plugin in Waves Surface WavefieldControl WaveVisual WamvDrive PropellerLoad PublisherPlugin; do
    if [[ ! -f "build/lib$plugin$MARITIME_LIBRARY_SUFFIX" ]]; then
        echo "Не собран $plugin. Выполните ./build.command." >&2; exit 1
    fi
done

export WAMV_PORT="${WAMV_PORT:-18766}"
if [[ ! "$WAMV_PORT" =~ ^[1-9][0-9]{0,4}$ ]] || (( WAMV_PORT > 65535 )); then
    echo "Некорректный TCP-порт: $WAMV_PORT" >&2; exit 1
fi
if lsof -nP -iTCP:"$WAMV_PORT" -sTCP:LISTEN; then
    echo "Порт $WAMV_PORT уже занят. Остановите прежний сеанс или измените WAMV_PORT." >&2; exit 1
fi

fixture="$PWD/tests/fixtures/p008"
generated="$fixture/generated"
# Готовая модель не требует Docker для повторного интерактивного запуска.
if [[ "$regenerate" == true || ! -s "$generated/$variant/model.sdf" || ! -s "$generated/$variant/robot.urdf" ]]; then
    echo "P008: генерация SDF и URDF"
    if command -v xacro >/dev/null; then
        bash "$fixture/generate.sh"
    else
        if ! command -v docker >/dev/null; then
            echo "Для генерации установите Xacro или Docker с Compose." >&2; exit 1
        fi
        docker compose build ros2
        docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" \
            --volume "$fixture:/opt/p008" ros2 bash /opt/p008/generate.sh
    fi
fi

# Supervisor владеет отдельными группами процессов и корректно завершает мост и Gazebo.
exec "$python" -B -m tests.p008_manual "$variant"
