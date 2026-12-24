#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# frames.sh WORK [COUNT] [SAMPLES] [WIDTH] [JOBS] [THREADS]: renders the dive's pictures into WORK/frames, and skips those already there.
# Before it: way.py, then layout.py with the window that way.py prints. After it: encode.sh WORK/frames web/img. BLENDER names the program.
set -euo pipefail
cd "$(dirname "$0")"; export work=$1 count=${2:-96} samples=${3:-32} width=${4:-1920} threads=${6:-8} blender=${BLENDER:-blender}; mkdir -p "$work/frames"
seq 0 $((count - 1)) | xargs -P "${5:-2}" -I{} bash -c 'f=$work/frames/$(printf %03d {}).png; [ -s "$f" ] && exit
"$blender" -b -P scene.py -- "$work" "$(python3 -c "print({} / ($count - 1))")" "$f" $samples $width $threads > "$work/frames/{}.log" 2>&1'
echo "$(ls "$work"/frames/*.png | wc -l) of $count pictures"
