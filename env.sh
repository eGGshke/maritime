# Source from the project root (bash or zsh).
export PATH="/opt/homebrew/bin:$PATH"
export GZ_PARTITION=bpla_sydney_wamv GZ_IP=127.0.0.1
export GZ_SIM_RESOURCE_PATH="$PWD/sim/models:$PWD/fuel"
export GZ_SIM_SYSTEM_PLUGIN_PATH="$PWD/build"
export GZ_GUI_PLUGIN_PATH="$PWD/build${GZ_GUI_PLUGIN_PATH:+:$GZ_GUI_PLUGIN_PATH}"
export WORLD="$PWD/sim/worlds/sydney_regatta.sdf"
export SDF_PATH="$GZ_SIM_RESOURCE_PATH"

# The first session was started from the former directory. Match its working
# directory by physical path too, so both launch paths can manage that session.
session_process() {
    local pid="$1" match="$2" cmd
    [[ "$pid" =~ ^[0-9]+$ ]] || return 1
    cmd=$(ps -p "$pid" -o command= || true)
    [[ "$cmd" == *"$match"* ]] || return 1
    lsof -a -p "$pid" -d cwd -Fn | grep -Fxq "n$PWD"
}
