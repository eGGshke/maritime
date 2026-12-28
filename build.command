#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
source env.sh

# Qt is supplied by Homebrew on macOS and apt on Linux.
if [[ "$MARITIME_OS" == Darwin ]]; then
    qt_prefix=$(brew --prefix qt@5)
    cmake -S sim -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$qt_prefix"
else
    cmake -S sim -B build -DCMAKE_BUILD_TYPE=Release
fi
cmake --build build --parallel "${MARITIME_BUILD_JOBS:-4}"
