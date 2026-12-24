#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Edge placer: random edges at four step delays and two spacings, then the same bench on broken copies of the
# design, each of which has to fail. At most JOBS (5) run at a time.
set -uo pipefail
cd "$(dirname "$0")/../.."
O=$(mktemp -d); trap 'rm -rf "$O"' EXIT
R=src/vn_placer.v
slot() { while [ "$(jobs -rp | wc -l)" -ge "${JOBS:-5}" ]; do wait -n; done; }
one() { iverilog -g2012 -P tb_placer.PS="$2" -P tb_placer.MIN="$3" -o "$O/$1" src/vn_line.v "$4" test/unit/tb_placer.v &&
        timeout 60 vvp -n "$O/$1" | grep -v finish > "$O/$1.txt"; }
for ps in 135 150 220 350; do for m in 1 2; do slot; one "good.$ps.$m" $ps $m $R & done; done
# name | edit | the spacing that has to expose it
i=0
while IFS='|' read -r name edit m; do
  i=$((i+1)); sed "$edit" $R > "$O/bad$i.v"
  cmp -s $R "$O/bad$i.v" && { echo "FAIL edit no longer applies: $name"; touch "$O/broken"; }
  echo "$name" > "$O/bad$i.name"; slot; one "bad$i.run" 220 "$m" "$O/bad$i.v" &
done <<'LIST'
half-clock start ignored|s/half  <= h1;/half  <= 1'b0;/|2
fraction scaled by two|s/prod\[14:9\]/prod[13:8]/|2
first line never set|s/if (!taken) sel0 <= tap1;/sel0 <= sel0;/|2
only one line used|s/line  <= turn;/line  <= 1'b0;/|2
too-close edges not reported|s/close <= change \&\& taken;/close <= 1'b0;/|1
line retuned under an edge|s/if (!taken) sel\([01]\)/sel\1/|1
LIST
wait
cat "$O"/good.*.txt
rc=0; [ -e "$O/broken" ] && rc=1
[ "$(grep -l '^PASS' "$O"/good.*.txt | wc -l)" = 8 ] || rc=1
for n in "$O"/bad*.name; do
  b=${n%.name}
  if grep -q '^FAIL' "$b.run.txt"; then echo "caught: $(cat "$n")"; else echo "FAIL not caught: $(cat "$n")"; rc=1; fi
done
exit $rc
