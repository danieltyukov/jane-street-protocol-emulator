#!/usr/bin/env bash
# Map the design to CMOS5L cells with Yosys and report its area against the tile.
# This is an early estimate. Clock tree, hold buffers and routing come on top.
set -euo pipefail
cd "$(dirname "$0")/.."

PDK_ROOT="${CMOS5L_PDK_ROOT:-$HOME/.local/share/pdk/tt-cmos5l}"
REF="$PDK_ROOT/ihp-sg13cmos5l/libs.ref"
LIB="$REF/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib"
RAMS=("$REF"/sg13cmos5l_sram/lib/RM_IHPSG13_1P_{512x32,256x32}_c2_bm_bist_typ_1p20V_25C.lib)
PY=.venv/bin/python
read -r TOP TILES SOURCES < <($PY - <<'PY'
import yaml
p = yaml.safe_load(open("info.yaml"))["project"]
print(p["top_module"], p["tiles"], *("src/" + f for f in p["source_files"]))
PY
)
mkdir -p build
yosys -q -l build/synth.log -p "
  read_liberty -lib $LIB
  read_verilog -sv -DVN_CMOS5L $SOURCES
  synth -flatten -top $TOP
  dfflibmap -liberty $LIB
  abc -liberty $LIB
  hilomap -hicell sg13cmos5l_tiehi L_HI -locell sg13cmos5l_tielo L_LO
  opt_clean -purge
  check -assert
  tee -q -o build/area.txt stat -liberty $LIB -liberty ${RAMS[0]} -liberty ${RAMS[1]}
  write_verilog -noattr -noexpr build/synth_netlist.v"

$PY - "$TILES" <<'PY'
import re, sys, yaml
tiles = sys.argv[1]
x0, y0, x1, y1 = map(float, yaml.safe_load(open("tt/tech/ihp-sg13cmos5l/tile_sizes.yaml"))[tiles].split())
die = (x1 - x0) * (y1 - y0)
text = open("build/area.txt").read()
area = float(re.search(r"Chip area for (?:top )?module.*?:\s*([\d.]+)", text).group(1))
open("build/area_summary.txt", "w").write(f"cell area {area:.0f} um2, {100 * area / die:.2f} % of the {tiles} die ({die / 1e6:.3f} mm2)\n")
PY
