#!/bin/bash
set -euo pipefail
cd -P "$(dirname "$0")/.."
python=.venv/bin/python

# Аргументы docker compose run имеют приоритет над конфигурацией .env.
if (( $# )); then
    exec "$python" -u -m tools.mavlink "$@"
fi

args=(--web-host "${MAVLINK_WEB_HOST:-127.0.0.1}" --web-port "${MAVLINK_WEB_PORT:-8767}")
case "${MAVLINK_TRANSPORT:-tcp}" in
    tcp) args+=(--tcp-host "${MAVLINK_TCP_HOST:-192.168.1.10}" --tcp-port "${MAVLINK_TCP_PORT:-5760}") ;;
    udp)
        args+=(--udp-host "${MAVLINK_UDP_HOST:-0.0.0.0}" --udp-port "${MAVLINK_UDP_PORT:-14553}")
        if [[ -n "${MAVLINK_SOURCE_IP:-}" ]]; then args+=(--source-ip "$MAVLINK_SOURCE_IP"); fi
        ;;
    *) echo "MAVLINK_TRANSPORT: ожидается tcp или udp." >&2; exit 1 ;;
esac

if [[ -n "${MAVLINK_SYSTEM_ID:-}" ]]; then args+=(--system-id "$MAVLINK_SYSTEM_ID"); fi
args+=(--servo-pwm-range "${MAVLINK_PWM_MIN:-1000}" "${MAVLINK_PWM_MAX:-2000}")
case "${MAVLINK_SERVO_ENABLE:-0}" in
    0) ;;
    1)
        # Не разрешаем управление без всех явно заданных параметров выхода.
        : "${MAVLINK_SYSTEM_ID:?Укажите MAVLINK_SYSTEM_ID}"
        : "${MAVLINK_SERVO_CHANNEL:?Укажите MAVLINK_SERVO_CHANNEL}"
        : "${MAVLINK_PWM_A:?Укажите MAVLINK_PWM_A}"
        : "${MAVLINK_PWM_B:?Укажите MAVLINK_PWM_B}"
        args+=(--servo "$MAVLINK_SERVO_CHANNEL" "$MAVLINK_PWM_A" "$MAVLINK_PWM_B")
        ;;
    *) echo "MAVLINK_SERVO_ENABLE: ожидается 0 или 1." >&2; exit 1 ;;
esac
exec "$python" -u -m tools.mavlink "${args[@]}"
