#!/bin/bash
set -euo pipefail
cd -P "$(dirname "$0")"

# Harmonic binaries and native Python bindings must come from the same Ubuntu release.
if [[ "$(uname -s)" != Linux || ! -r /etc/os-release ]]; then
    echo "Установщик предназначен для Ubuntu 24.04 (WSL2/Linux), не для macOS." >&2
    exit 1
fi
source /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_ID:-}" != 24.04 || "$(dpkg --print-architecture)" != amd64 ]]; then
    echo "Требуется Ubuntu 24.04 LTS (amd64)." >&2
    exit 1
fi
if [[ "$EUID" == 0 ]]; then
    echo "Запустите от обычного пользователя Ubuntu; sudo используется только для apt." >&2
    exit 1
fi
if [[ "$PWD" == /mnt/[a-z]/* ]]; then
    echo "Перенесите репозиторий в домашний каталог Linux (~/...), а не на диск Windows." >&2
    exit 1
fi

# Gazebo Transport's pybind extension is built for the system Python.
# Never reuse a macOS or incompatible Linux virtual environment.
python=/usr/bin/python3
venv="$PWD/.venv"
if [[ -e "$venv" || -L "$venv" ]]; then
    if [[ ! -x "$venv/bin/python" ]] ||
       ! grep -Eqi '^include-system-site-packages[[:space:]]*=[[:space:]]*true[[:space:]]*$' "$venv/pyvenv.cfg" ||
       [[ "$("$venv/bin/python" -c 'import os,sys; print(os.path.realpath(sys._base_executable))' 2>/dev/null)" != "$(readlink -f "$python")" ]] ||
       [[ "$("$venv/bin/python" -c 'import sys; print(sys.version_info[:2])' 2>/dev/null)" != "$("$python" -c 'import sys; print(sys.version_info[:2])')" ]]; then
        echo "Несовместимое .venv. Переименуйте его и повторите установку." >&2
        exit 1
    fi
fi

sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg lsb-release
sudo curl -fsSL https://packages.osrfoundation.org/gazebo.gpg -o /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg
printf '%s\n' 'deb [arch=amd64 signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable noble main' |
    sudo tee /etc/apt/sources.list.d/gazebo-stable.list >/dev/null
sudo apt-get update
sudo apt-get install -y \
    gz-harmonic libgz-sim8-dev libgz-gui8-dev libgz-common5-graphics-dev \
    build-essential cmake pkg-config git lsof mesa-utils libeigen3-dev \
    python3 python3-venv python3-pip python3-gz-transport13 python3-gz-msgs10

if [[ ! -e "$venv" ]]; then
    "$python" -m venv --system-site-packages "$venv"
fi
"$venv/bin/python" -m pip install -r requirements.txt
# Import the actual modules used by the bridge; catch ABI or package mismatches early.
"$venv/bin/python" -c 'from gz.transport13 import Node; from gz.msgs10.battery_state_pb2 import BatteryState; import foxglove, websockets, tomllib'
echo "Зависимости установлены. Выполните ./build.command, затем ./start.command."
