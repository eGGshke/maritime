#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh
require_gui
if [[ ! -r run/session.pid ]]; then exec ./start.command; fi
read -r server bridge gui log_server < run/session.pid
if ! session_process "$server" "$WORLD"; then exec ./start.command; fi
if session_gui_process "$gui"; then
    echo "Окно Gazebo уже открыто."
    exit 0
fi
echo "$server $bridge $$ ${log_server:-0}" > run/session.pid
exec gz sim -g -v 3 --force-version "$MARITIME_GZ_SIM_VERSION" --render-engine ogre2 --render-engine-api-backend "$MARITIME_RENDER_BACKEND" >> run/gui.log 2>&1
