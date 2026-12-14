#!/usr/bin/env bash
# Build the public engines (and our LNS if present) on a Linux server.
#
#   bash py/build_server_engines.sh
#
# Requires a C++20 compiler.  If your system g++ is too old, install one:
#   conda install -y --override-channels -c conda-forge gxx_linux-64
# then either put it on PATH or pass CXX=x86_64-conda-linux-gnu-g++.
set -euo pipefail
cd "$(dirname "$0")/.."

BIN_DIR=${BIN_DIR:-bin_server}
mkdir -p "$BIN_DIR"

try_cxx() {
    local c="$1"
    command -v "$c" >/dev/null 2>&1 || return 1
    echo 'int main(){return 0;}' | "$c" -std=c++20 -x c++ - -o /tmp/elf_cxx_probe 2>/dev/null
}

CXX_BIN=""
for c in "${CXX:-}" g++ clang++ x86_64-conda-linux-gnu-g++; do
    [ -z "$c" ] && continue
    if try_cxx "$c"; then CXX_BIN="$c"; break; fi
done
if [ -z "$CXX_BIN" ]; then
    echo "!! no C++20 compiler found. Install one, e.g.:"
    echo "   conda install -y --override-channels -c conda-forge gxx_linux-64"
    exit 1
fi
echo "compiler: $CXX_BIN ($("$CXX_BIN" --version | head -1))"

build() {
    local name="$1" src="$2"
    if [ -z "$src" ]; then echo "skip $name (source not found)"; return 0; fi
    echo "building $name from $src"
    if "$CXX_BIN" -O3 -march=native -std=c++20 "$src" -o "$BIN_DIR/$name" -pthread 2>/tmp/elf_build_$name.err; then
        echo "  OK -> $BIN_DIR/$name"
    else
        # triwalk may need the <bits/stdc++.h> substitute on non-GCC toolchains
        if grep -q "bits/stdc++.h" "$src" 2>/dev/null; then
            python3 - "$src" "$BIN_DIR/${name}_src.cpp" <<'PY'
import sys
src, dst = sys.argv[1], sys.argv[2]
hdr = """#include <algorithm>
#include <array>
#include <cassert>
#include <cctype>
#include <chrono>
#include <climits>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <numeric>
#include <queue>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
"""
s = open(src).read().replace("#include <bits/stdc++.h>", hdr, 1)
open(dst, "w").write(s)
PY
            if "$CXX_BIN" -O3 -march=native -std=c++20 "$BIN_DIR/${name}_src.cpp" -o "$BIN_DIR/$name" -pthread; then
                echo "  OK (patched) -> $BIN_DIR/$name"
            else
                echo "  FAIL $name:"; tail -5 /tmp/elf_build_$name.err; return 1
            fi
        else
            echo "  FAIL $name:"; tail -5 /tmp/elf_build_$name.err; return 1
        fi
    fi
}

HY=$(find data -name hyperwalk.cpp 2>/dev/null | head -1 || true)
MG=$(find data -name mega_lns.cpp 2>/dev/null | head -1 || true)
RB=$(find data -name rb_wrs.cpp 2>/dev/null | head -1 || true)
TW=$(find data -name triwalk.cpp 2>/dev/null | head -1 || true)

build hyperwalk "$HY"
build mega_lns  "$MG"
build rb_wrs    "$RB"
build triwalk   "$TW"

if [ -f src/lns.cpp ]; then
    echo "building our lns"
    "$CXX_BIN" -O3 -march=native -std=c++20 src/lns.cpp -o "$BIN_DIR/lns" -pthread \
        && echo "  OK -> $BIN_DIR/lns" || echo "  FAIL lns"
fi

echo "done. engines in $BIN_DIR:"
ls -la "$BIN_DIR" | sed -n '2,20p'
