#!/bin/bash
set -eu
cd -P "$(dirname "$0")"
export PATH="/opt/homebrew/bin:$PATH"
cmake -S sim -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH=/opt/homebrew/opt/qt@5 -DCMAKE_INSTALL_RPATH=@loader_path
cmake --build build --parallel 4
