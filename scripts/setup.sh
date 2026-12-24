#!/usr/bin/env bash
# Fetch what the local checks need: the Tiny Tapeout support tools, a Python
# environment, and the CMOS5L cell, IO and SRAM views (about 20 MB to download).
# The PDK version is the one LibreLane 3.1.0 and the Tiny Tapeout precheck pin.
set -euo pipefail
cd "$(dirname "$0")/.."

PDK_VERSION=e73adb4045731ddec21634146d536380057f6a26
PDK_ROOT="${CMOS5L_PDK_ROOT:-$HOME/.local/share/pdk/tt-cmos5l}"
BASE="https://github.com/fossi-foundation/ciel-releases/releases/download/ihp-sg13-$PDK_VERSION"

[ -d tt ] || git clone -q --depth 1 https://github.com/TinyTapeout/tt-support-tools tt

[ -d .venv ] || uv venv -q --python 3.11 .venv
# Two installs, because both lists pin pytest. The versions in test/ win.
uv pip install -q --python .venv/bin/python -r tt/requirements.txt
uv pip install -q --python .venv/bin/python -r test/requirements.txt

mkdir -p "$PDK_ROOT"
for part in stdcell io sram; do
  [ -d "$PDK_ROOT/ihp-sg13cmos5l/libs.ref/sg13cmos5l_$part/verilog" ] && continue
  curl -fsSL "$BASE/sg13cmos5l_$part.tar.zst" | tar --zstd -x -C "$PDK_ROOT"
done
echo "ready: tools in tt/, Python in .venv/, PDK in $PDK_ROOT"
