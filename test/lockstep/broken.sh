#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Small mistakes put into the design on purpose. The random programs have to notice every one of them.
set -uo pipefail
cd "$(dirname "$0")/../.."
O=$(mktemp -d); trap 'rm -rf "${O:?}"' EXIT
rc=0
while IFS='|' read -r name file edit; do
  rm -rf "${O:?}/src"; cp -r src "$O/src"; sed -i "$edit" "$O/src/$file"
  cmp -s "src/$file" "$O/src/$file" && { echo "FAIL edit no longer applies: $name"; rc=1; continue; }
  if out=$(python3 test/lockstep/run.py --src "$O/src" --seeds "${SEEDS:-40}" --detailed 0 --jobs "${JOBS:-5}" 2>&1); then
    echo "FAIL not caught: $name"; rc=1
  elif [[ $out =~ ([0-9]+)\ of\ ([0-9]+)\ programs\ agree ]]; then echo "caught by $((BASH_REMATCH[2] - BASH_REMATCH[1])) programs: $name"
  else echo "FAIL the run itself failed: $name"; rc=1; fi
done <<'LIST'
signed comparison ignores the signs|vn_core.v|s/lt = differ\[31\] ? x_a\[31\] : ltu/lt = ltu/
sar fills with zeros|vn_core.v|s/(fn == 3'd7) & x_a\[31\]/1'b0/
sync moves T back|vn_core.v|s/(is_past || behind_lead)/1'b1/
edge accepts the wrong kind|vn_core.v|s/edge_level ? imm\[10\] : imm\[11\]/|imm[11:10]/
old edges are not dropped|vn_core.v|s/wire        stale   = .*/wire        stale   = 1'b0;/
late limit one clock too short|vn_core.v|s/ahead\[30:8\] < LEAD\[22:0\]/ahead[30:8] < LEAD[22:0] - 23'd1/
stuffing counts ones instead of equal bits|vn_core.v|s/run_n = stuff\[4\] ?/run_n = 1'b0 ?/
a mail word is not marked as taken|project.v|s/if (mail_take) mail_v\[x_t\] <= 1'b0;//
push does not wait for room|project.v|s/.push_full(out_n\[2\])/.push_full(1'b0)/
skew without its sign|vn_pins.v|s/{{2{skew\[11\*p+10\]}}, skew/{2'b00, skew/
the later thread wins a shared pin|vn_pins.v|s/for (m = 0; m < n; m = m + 1)/for (m = n + 1; m < 4; m = m + 1)/
clock recovery corrects by half as much|vn_rx.v|s/err >>> (follow - 3'd1)/err >>> follow/
an edge that comes while the thread reads its queue is seen a turn late|vn_rx.v|s/next_edge_v = used != 3'd0 || take;/next_edge_v = used != 3'd0;/
a setting that is used at once is said to settle|vn_core.v|s/vn_store #(.W(7))  u_timed/vn_store #(.W(7), .SETTLE(1)) u_timed/
T is read a clock too early|vn_core.v|s/T_t <= 2'd1;/T_t <= 2'd2;/
sample taken on the clock before|project.v|s/pins5 = seen\[47:40\]/pins5 = seen[39:32]/
a word whose last bits fall just short of a stuffed one never ends|vn_core.v|s/bit_end = park || (\(.*\) \&\& !parks);/bit_end = \1 \&\& (park || !parks);/
an action that waited too long looks punctual again with a skew|vn_pins.v|s/{~soon\[4\], soon\[3:0\]}/now[4:0]/
a T long gone is left behind|vn_core.v|s/t_we = on \&\& far;/t_we = 1'b0;/
a T that counts as passed is forgotten after one turn|vn_core.v|s/past\[t\] <= t_we ? 1'b0 : is_past;/past[t] <= 1'b0;/
an action before the first sync is taken for an early one|vn_core.v|s/act_v \&\& (past_was || ahead/act_v \&\& (ahead/
the bit after a stuffed one is lost|vn_core.v|s/assign rx_gone   = .*/assign rx_gone   = tx;/
the clock's return hides that a stuffed bit was sent|vn_core.v|s/else if (on \&\& tx \&\& rx \&\& bit_ok \&\& owed \&\& over) sent_on\[t\] <= 1'b1;/else if (on \&\& rx \&\& bit_ok) sent_on[t] <= tx \&\& owed \&\& over;/
a stuffed 1 toggles the line|vn_rx.v|s/code == 3'd1 \&\& last);/code == 3'd1);/
clock recovery moves the sample of a pulse width|vn_rx.v|s/code != 3'd3 \&\& d/d/
LIST
exit $rc
