#!/usr/bin/env bash
set -eo pipefail
source /opt/maritime-ros/install/local_setup.bash

# Оба процесса работают в одном DDS-окружении и завершаются вместе.
python3 -u -m tools.actuators &
actuators=$!
"$@" &
bridge=$!
cleanup() {
    trap - INT TERM
    kill -TERM "$actuators" "$bridge" 2>/dev/null || true
    wait "$actuators" "$bridge" 2>/dev/null || true
}
trap 'cleanup; exit 0' INT TERM
set +e
wait -n "$actuators" "$bridge"
status=$?
cleanup
exit "$status"
