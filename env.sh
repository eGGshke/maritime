# Source from the project root (bash or zsh).
export MARITIME_OS="$(uname -s)"
case "$MARITIME_OS" in
    Darwin)
        # Homebrew on Apple Silicon and Intel.
        export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
        export MARITIME_RENDER_BACKEND="${MARITIME_RENDER_BACKEND:-metal}"
        export MARITIME_LIBRARY_SUFFIX=.dylib
        export MARITIME_GZ_SIM_VERSION=8 MARITIME_GZ_TRANSPORT_VERSION=13
        ;;
    Linux)
        export MARITIME_RENDER_BACKEND="${MARITIME_RENDER_BACKEND:-opengl}"
        export MARITIME_LIBRARY_SUFFIX=.so
        export MARITIME_GZ_SIM_VERSION=10 MARITIME_GZ_TRANSPORT_VERSION=15
        ;;
    *)
        echo "Неподдерживаемая платформа: $MARITIME_OS" >&2
        return 1
        ;;
esac
case "$MARITIME_OS:$MARITIME_RENDER_BACKEND" in
    Darwin:metal|Darwin:opengl|Linux:opengl) ;;
    *) echo "Неподдерживаемый графический API: $MARITIME_RENDER_BACKEND" >&2; return 1 ;;
esac

export GZ_PARTITION=bpla_sydney_wamv GZ_IP=127.0.0.1
export GZ_SIM_RESOURCE_PATH="$PWD/sim/models:$PWD/fuel"
export GZ_SIM_SYSTEM_PLUGIN_PATH="$PWD/build"
export GZ_GUI_PLUGIN_PATH="$PWD/build${GZ_GUI_PLUGIN_PATH:+:$GZ_GUI_PLUGIN_PATH}"
export WORLD="$PWD/sim/worlds/sydney_regatta.sdf"
export SDF_PATH="$GZ_SIM_RESOURCE_PATH"

# Match a process by command and physical working directory.
session_process() {
    local pid="$1" match="$2" cmd
    [[ "$pid" =~ ^[0-9]+$ && "$pid" != 0 ]] || return 1
    cmd=$(ps -ww -p "$pid" -o command= 2>/dev/null || true)
    [[ "$cmd" == *"$match"* ]] || return 1
    lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | grep -Fxq "n$PWD"
}

# WSLg exposes an X11 display; OGRE2 uses X11/GLX for OpenGL.
require_gui() {
    if [[ "$MARITIME_OS" == Linux ]]; then
        if [[ -z "${DISPLAY:-}" ]]; then
            echo "Нет X11-дисплея. Настройте WSLg или запустите ./start.command --headless." >&2
            return 1
        fi
        export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
    fi
}

# Jetty may run the native GUI executable instead of the gz CLI process.
session_gui_process() {
    session_process "$1" 'gz sim -g' || session_process "$1" 'gz-sim-gui'
}

# Restrict orphan cleanup to the configured world and server executable.
is_world_server_command() {
    local cmd="$1"
    [[ "$cmd" == *" $WORLD" ]] &&
        [[ "$cmd" == "gz sim -s "* || "$cmd" == */gz\ sim\ -s\ * ||
           "$cmd" == gz-sim-server\ * || "$cmd" == */gz-sim-server\ * ]]
}

# Выбор клиента не изменяет адрес, протокол или права управляющего моста.
configure_viewer() {
    export MARITIME_CLIENT="${MARITIME_CLIENT:-foxglove}"
    export LICHTBLICK_PORT="${LICHTBLICK_PORT:-8080}"
    case "$MARITIME_CLIENT" in
        foxglove|lichtblick|lichtblick-web|none) ;;
        *) echo "Неизвестный клиент: $MARITIME_CLIENT" >&2; return 1 ;;
    esac
    if [[ "$MARITIME_CLIENT" == lichtblick-web ]] &&
       { [[ ! "$LICHTBLICK_PORT" =~ ^[1-9][0-9]{0,4}$ ]] || (( LICHTBLICK_PORT > 65535 )); }; then
        echo "Некорректный порт Lichtblick: $LICHTBLICK_PORT" >&2
        return 1
    fi
}
