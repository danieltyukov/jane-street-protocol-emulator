#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# encode.sh FRAMES OUT [CRF]: the rendered frames on the page's dark ground, as AVIF
set -euo pipefail
in=$1 out=$2; export crf=${3:-39} out; mkdir -p "$out"
ls "$in"/*.png | xargs -P 5 -I{} bash -c 'n=$(basename {} .png); s=$(ffprobe -v error -show_entries stream=width,height -of csv=p=0:s=x {})
ffmpeg -v error -y -f lavfi -i "color=0x0d141a:s=$s,format=rgba" -i {} -filter_complex "[0][1]overlay=shortest=1:format=auto,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p" -frames:v 1 \
  -c:v libaom-av1 -still-picture 1 -cpu-used 5 -crf $crf -b:v 0 -colorspace bt709 -color_primaries bt709 -color_trc iec61966-2-1 "$out/dive_$n.avif"'
middle=$(ls "$in"/*.png | sed -n "$(($(ls "$in"/*.png | wc -l) * 45 / 100))p")    # the picture that link previews show
ffmpeg -v error -y -f lavfi -i color=0x0d141a:s=1200x630 -i "$middle" -filter_complex "[1]scale=1200:-2[top];[0][top]overlay=0:(H-h)/2:shortest=1" -frames:v 1 -q:v 3 "$out/card.jpg"
echo "$(ls "$out"/dive_*.avif | wc -l) pictures, $(du -sh "$out" | cut -f1)"
