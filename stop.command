#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh

ORPHAN_PARENT_PID=1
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
    [[ "$uid" == "$EUID" && "$ppid" == "$ORPHAN_PARENT_PID" ]] && is_world_server_command "$command"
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

if [[ -r run/session.pid ]] && read -r server bridge gui log_server < run/session.pid; then
    if session_gui_process "$gui"; then kill -TERM "$gui" 2>/dev/null || true; fi
    stop_if_matching "$bridge" "$PWD/bridge.py"
    stop_if_matching "$server" "$WORLD"
    stop_if_matching "${log_server:-0}" '-m tools.logstream'
fi

# A lost session PID file must not prevent cleanup of orphaned project servers.
processes=$(ps -e -ww -o pid=,ppid=,command=)
failed=0
while read -r pid ppid command; do
    if [[ "$ppid" == "$ORPHAN_PARENT_PID" ]] && is_world_server_command "$command"; then
        stop_orphan_server "$pid" || failed=1
    elif [[ "$ppid" == "$ORPHAN_PARENT_PID" && "$command" == *' -m tools.logstream '* ]]; then
        stop_if_matching "$pid" '-m tools.logstream'
    fi
done <<< "$processes"
exit "$failed"
