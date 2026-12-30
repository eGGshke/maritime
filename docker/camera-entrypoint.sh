#!/usr/bin/env bash
set -eo pipefail
source /opt/maritime-ros/install/local_setup.bash
exec python3 -u -m bridge.camera
