#!/usr/bin/env bash
# Proofs, and broken versions of the design for which a counterexample must turn up.
set -uo pipefail
if [ $# = 2 ]; then       # run.sh SRC BLOCK: only the proof of one block, on the design in that folder
  src=$(realpath "$1"); cd "$(dirname "$0")"; d=$(mktemp -d); trap 'rm -rf "${d:?}"' EXIT; cp "$src"/*.v ./*.v "$d/"
  sed "s#../../src/#$d/#; s#line_stub.v\$#$d/line_stub.v#; s#^store_check.v\$#$d/store_check.v#" "$2.sby" > "$d/run.sby"
  cd "$d" && sby -f run.sby prove | tail -1; exit "${PIPESTATUS[0]}"
fi
cd "$(dirname "$0")"; rm -rf work; mkdir -p work; bad=0
prove() { # name expected(pass|fail) [sed expression on the source]
  local dir="work/$1"; mkdir -p "$dir/src"; cp ../../src/*.v ./*.v "$dir/src/"
  [ -n "${4:-}" ] && { sed -i "$4" "$dir/src/$3"; cmp -s "$dir/src/$3" "../../src/$3" && { echo "BROKEN VERSION DID NOT APPLY: $1"; exit 1; }; }
  sed "s#../../src/#$PWD/$dir/src/#; s#line_stub.v\$#$PWD/$dir/src/line_stub.v#; s#^store_check.v\$#$PWD/$dir/src/store_check.v#" "${3%.v}.sby" > "$dir/run.sby"
  (cd "$dir" && sby -f run.sby $([ "$2" = pass ] && echo prove || echo broken) > log.txt 2>&1); local got=fail; grep -q "DONE (PASS" "$dir/log.txt" && got=pass
  grep -q "DONE (ERROR\|DONE (UNKNOWN" "$dir/log.txt" && got=error
  if [ "$got" = "$2" ]; then
    if [ "$2" = pass ]; then echo "proved: $1"
    else echo "caught: $1 ($(grep -ohE "Assert failed in [a-z_]+: [a-z_0-9]+" "$dir/log.txt" | sed 's/.*: //' | sort -u | tr '\n' ' ' | sed 's/ $//'))"; fi
  else echo "WRONG ($got): $1"; tail -5 "$dir/log.txt"; return 1; fi
}
prove placer pass vn_placer.v || bad=1
prove line-reused-too-soon fail vn_placer.v 's/GAP\[2:0\] - 3.d1; if (!taken) sel0/3'"'"'d1; if (!taken) sel0/' || bad=1
prove retuned-while-busy fail vn_placer.v 's/if (!taken) sel1/sel1/' || bad=1
prove late-edge-not-flagged fail vn_placer.v 's/close <= change \&\& taken;/close <= 1'"'"'b0;/' || bad=1
prove both-edges-on-one-line fail vn_placer.v 's/turn  <= ~turn;/turn  <= turn;/' || bad=1
prove store pass vn_store.v || bad=1
prove data-not-held fail vn_store.v 's/[.]D(held\[b\])/.D(d[b])/' || bad=1
prove open-while-clock-is-low fail vn_store.v 's/[.]CLK(clk)/.CLK(~clk)/' || bad=1
exit $bad
