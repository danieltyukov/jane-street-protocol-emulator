#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The chip tests on a finished layout, with the delays of its cells and wires.
#
#   run.sh FINAL CORNER OUT [JOBS]
#
# FINAL is the folder "final" of a LibreLane run, CORNER one of the folders in FINAL/sdf. Each test is a simulation of its own,
# JOBS (5) at a time, and calibrates the chip before anything else. OUT/summary.txt lists what passed.
set -uo pipefail
cd "$(dirname "$0")/../.."
FINAL=$(realpath "$1"); CORNER=$2; mkdir -p "$3"; OUT=$(realpath "$3"); JOBS=${4:-5}
export PDK_ROOT="${CMOS5L_PDK_ROOT:-$HOME/.local/share/pdk/tt-cmos5l}" PDK=ihp-sg13cmos5l CALIBRATE=1
IV="${IVERILOG13:-$HOME/.local/opt/iverilog-13/bin}"; export PATH="$IV:$PWD/.venv/bin:$PATH"
SRC=$PWD/src
python test/routed/prepare.py "$FINAL" "$CORNER" "$PDK_ROOT/$PDK/libs.ref" "$OUT/chip" | tee "$OUT/summary.txt" || exit 1
ln -sfn "$PWD/tools" "$OUT/tools"; ln -sfn "$PWD/programs" "$OUT/programs"     # where the tests look for them
one() {
  d="$OUT/$(tr -c 'a-z0-9_.\n' '-' <<< "$1")"; rm -rf "${d:?}"; mkdir -p "$d"
  cp -r test/*.py test/Makefile test/tb.v test/protocols "$d"; cp "$OUT/chip/delays.sdf" "$d"
  (cd "$d" && COCOTB_TEST_FILTER="'^test\\.$1\$\$'" timeout 14000 make -f Makefile PWD="$d" SRC_DIR="$SRC" GATES=yes ROUTED="$OUT/chip" > run.log 2>&1)
  rm -rf "$d/sim_build"
  if grep -q "SDF ERROR" "$d/run.log"; then echo "FAIL $1: delays not applied"
  elif grep -q "TESTS=1 PASS=1 " "$d/run.log"; then echo "pass $1"
  else echo "FAIL $1: $(grep -E 'Error|error' "$d/run.log" | tail -1 | cut -c1-160)"; fi
}
export -f one; export OUT SRC
[ $# -gt 4 ] && LIST=("${@:5}") || mapfile -t LIST < <(python test/routed/tests.py)
printf '%s\n' "${LIST[@]}" | xargs -P "$JOBS" -I{} bash -c 'one "$1"' _ {} | tee -a "$OUT/summary.txt"
echo "$(grep -c ^pass "$OUT/summary.txt") of ${#LIST[@]} tests pass at $CORNER" | tee -a "$OUT/summary.txt"
