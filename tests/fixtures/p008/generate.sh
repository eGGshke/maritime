#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
destination="${1:-generated}"

# Отдельные каталоги позволяют сравнить результат переключения PnP без перезаписи.
for pnp_enabled in true false; do
    output="$destination/pnp_$pnp_enabled"
    mkdir -p "$output"
    xacro model.sdf.xacro "pnp_enabled:=$pnp_enabled" -o "$output/model.sdf"
    xacro robot.urdf.xacro "pnp_enabled:=$pnp_enabled" -o "$output/robot.urdf"
done
