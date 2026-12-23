#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh
[[ -f run/session.pid ]] || exit 0
read -r server bridge gui < run/session.pid
stop_if_matching() {
    if session_process "$1" "$2"; then
        kill -TERM "$1" 2>/dev/null || true
    fi
}
stop_if_matching "$gui" 'gz sim -g -v'
stop_if_matching "$bridge" '/maritime/bridge.py'
stop_if_matching "$server" '/worlds/sydney_regatta.sdf'
