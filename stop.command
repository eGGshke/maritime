#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh

ORPHAN_PARENT_PID=1
SERVER_COMMAND='gz sim -s '

stop_if_matching() {
    if session_process "$1" "$2"; then
        kill -TERM "$1" 2>/dev/null || true
    fi
}

if [[ -r run/session.pid ]] && read -r server bridge gui < run/session.pid; then
    stop_if_matching "$gui" 'gz sim -g -v'
    stop_if_matching "$bridge" '/maritime/bridge.py'
    stop_if_matching "$server" '/worlds/sydney_regatta.sdf'
fi

# A lost session PID file must not prevent cleanup of orphaned servers.
processes=$(ps -ax -o pid=,ppid=,command=)
while read -r pid ppid command; do
    if [[ "$ppid" == "$ORPHAN_PARENT_PID" && "$command" == "$SERVER_COMMAND"* && "$command" == *" $WORLD" ]]; then
        stop_if_matching "$pid" "$WORLD"
    fi
done <<< "$processes"
