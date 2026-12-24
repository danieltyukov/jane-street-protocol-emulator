#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# loop.sh FRAMES OUT.webp [WIDTH]: the rendered frames as a moving picture for the README, with a rest at both ends
set -euo pipefail
ffmpeg -v error -y -framerate 14 -i "$1/%03d.png" -filter_complex "color=0x0d141a:s=${3:-960}x$((${3:-960} * 9 / 16)):r=14[ground];[0]scale=${3:-960}:-2:flags=lanczos,tpad=start_mode=clone:start_duration=0.8:stop_mode=clone:stop_duration=2.2[dive];[ground][dive]overlay=shortest=1,format=yuv420p" \
  -c:v libwebp_anim -quality 45 -compression_level 5 -loop 0 "$2"
du -h "$2"
