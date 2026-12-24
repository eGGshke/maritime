#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh

ORPHAN_PARENT_PID=1
SERVER_COMMAND='gz sim -s '
STOP_GRACE_SECONDS=2

stop_if_matching() {
    if session_process "$1" "$2"; then
        kill -TERM "$1" 2>/dev/null || true
    fi
}

orphan_server_matches() {
    local pid="$1" process uid ppid command
    [[ "$pid" =~ ^[0-9]+$ ]] || return 1
    process=$(ps -ww -p "$pid" -o uid=,ppid=,command= 2>/dev/null) || return 1
    read -r uid ppid command <<< "$process"
    [[ "$uid" == "$EUID" && "$ppid" == "$ORPHAN_PARENT_PID" && "$command" == "$SERVER_COMMAND"* && "$command" == *" $WORLD" ]]
}

stop_orphan_server() {
    local pid="$1"
    orphan_server_matches "$pid" || return 0
    printf 'Остановка оставшегося сервера Gazebo: PID %s\n' "$pid"
    kill -TERM "$pid" 2>/dev/null || true
    sleep "$STOP_GRACE_SECONDS"
    if orphan_server_matches "$pid"; then
        printf 'Принудительное завершение сервера Gazebo: PID %s\n' "$pid"
        kill -KILL "$pid" || ! orphan_server_matches "$pid"
    fi
}

if [[ -r run/session.pid ]] && read -r server bridge gui < run/session.pid; then
    stop_if_matching "$gui" 'gz sim -g -v'
    stop_if_matching "$bridge" '/maritime/bridge.py'
    stop_if_matching "$server" '/worlds/sydney_regatta.sdf'
fi

# A lost session PID file must not prevent cleanup of orphaned servers.
processes=$(ps -axww -o pid=,ppid=,command=)
failed=0
while read -r pid ppid command; do
    if [[ "$ppid" == "$ORPHAN_PARENT_PID" && "$command" == "$SERVER_COMMAND"* && "$command" == *" $WORLD" ]]; then
        stop_orphan_server "$pid" || failed=1
    fi
done <<< "$processes"
exit "$failed"
