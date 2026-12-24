#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Unit benches of the timing blocks at the corners' step delays, then the same benches on broken copies of the
# design, each of which has to fail. At most JOBS (5) simulations run at a time.
set -uo pipefail
cd "$(dirname "$0")/../.."
O=$(mktemp -d); trap 'rm -rf "${O:?}"' EXIT
slot() { while [ "$(jobs -rp | wc -l)" -ge "${JOBS:-5}" ]; do wait -n; done; }
# one NAME BLOCK STEP_PS PARAMETER=VALUE DESIGN_FILE
one() { iverilog -g2012 -P "tb_$2.PS=$3" -P "tb_$2.$4" -o "$O/$1" src/vn_line.v "$5" "test/unit/tb_$2.v" &&
        timeout 60 vvp -n "$O/$1" | grep -v finish > "$O/$1.txt"; }
# pause NAME JUMPS FOLDER: the whole chip, see tb_pause.v
pause() { iverilog -g2012 -DVN_FAST -P "tb_pause.JUMPS=$2" -s tb_pause -o "$O/$1" "$3"/*.v test/unit/tb_pause.v &&
          timeout 60 vvp -n "$O/$1" | grep -v finish > "$O/$1.txt"; }
want=0
for ps in 135 150 220 350; do for m in 1 2; do slot; want=$((want+1)); one "good.p$ps.$m" placer $ps MIN=$m src/vn_placer.v & done; done
for ps in 220 350; do for d in 33 42 67; do slot; want=$((want+1)); one "good.d$ps.$d" placer $ps DUTY=$d src/vn_placer.v & done; done
slot; want=$((want+1)); one good.short placer 150 DUTY=67 src/vn_placer.v &       # more steps needed than a line has
for ps in 300 436 671; do for m in 0 1; do slot; want=$((want+1)); one "good.t$ps.$m" timer $ps PULSE=$m src/vn_timer.v & done; done
slot; want=$((want+1)); one good.t407.0 timer 407 PULSE=0 src/vn_timer.v &       # 41 steps come out as 256/256 clock
slot; want=$((want+1)); one good.odd timer 436 ODD=1 src/vn_timer.v &
for j in 0 1 3 5 7 9; do slot; want=$((want+1)); pause "good.w$j" $j src & done
# what is broken | block | the case that has to expose it, with a step delay in front if it matters | edit
i=0; rc=0
while IFS='|' read -r name block param edit; do
  i=$((i+1)); sed "$edit" "src/vn_$block.v" > "$O/bad$i.v"; echo "$name" > "$O/bad$i.name"
  cmp -s "src/vn_$block.v" "$O/bad$i.v" && { echo "FAIL edit no longer applies: $name"; rc=1; }
  ps=220; [ "$block" = timer ] && ps=436
  case "$param" in *" "*) ps=${param% *}; param=${param#* };; esac
  slot; one "bad$i.run" "$block" $ps "$param" "$O/bad$i.v" &
done <<'LIST'
falling edge taken to be in the middle|placer|DUTY=67|s/frac >= high/frac >= 8'd128/
distance from the falling edge not used|placer|DUTY=42|s/frac - high/frac - 8'd128/
half-clock start ignored|placer|MIN=2|s/half  <= h1;/half  <= 1'b0;/
fraction scaled by two|placer|MIN=2|s/prod\[15:9\]/prod[14:8]/
first line never set|placer|MIN=2|s/if (!taken) sel0 <= tap1;/sel0 <= sel0;/
only one line used|placer|MIN=2|s/line  <= turn;/line  <= 1'b0;/
too short a line starts over|placer|150 DUTY=67|s/near\[7:6\] != 2'd0 ? 6'd63 : near/near/
too-close edges not reported|placer|MIN=1|s/close <= change \&\& taken;/close <= 1'b0;/
line retuned under an edge|placer|MIN=1|s/if (!taken) sel\([01]\)/sel\1/
time counted from the wrong end|timer|PULSE=0|s/: units\[7:0\];/: ~units[7:0];/
level compared one clock late|timer|PULSE=0|s/edge_val <= now4;/edge_val <= was4;/
top group of taps ignored|timer|PULSE=0|s/for (g = 7;/for (g = 3;/
short pulses not reported|timer|PULSE=1|s/blur     <= .*/blur <= 1'b0;/
blur without its margin|timer|PULSE=0|s/units < 11'd232/units < 11'd300/
an edge just a clock old counts as new|timer|407 PULSE=0|s/units > 11'd255/units > 11'd256/
a tap that settled the wrong way ends the run|timer|ODD=1|s/= same | (/= same; wire [63:0] unused = (/
LIST
i=$((i+1)); cp -r src "$O/passed"; sed -i 's/past\[t\] <= t_we ? 1.b0 : is_past;/past[t] <= 1'"'"'b0;/;s/t_we = on && far;/t_we = 1'"'"'b0;/' "$O/passed/vn_core.v"
echo "a T that has passed is forgotten in a long pause, and not taken along either" > "$O/bad$i.name"
cmp -s src/vn_core.v "$O/passed/vn_core.v" && { echo "FAIL edit no longer applies: the long pause"; rc=1; }
slot; pause "bad$i.run" 5 "$O/passed" &
wait
cat "$O"/good.*.txt
[ "$(cat "$O"/good.*.txt | grep -c '^PASS')" = $want ] || rc=1
for n in "$O"/bad*.name; do
  b=${n%.name}
  if grep -q '^FAIL' "$b.run.txt"; then echo "caught: $(cat "$n")"; else echo "FAIL not caught: $(cat "$n")"; rc=1; fi
done
exit $rc
