#!/usr/bin/env bash
# Bitstream for the PYNQ-Z2 with the open 7-series tools. Usage: fpga/build.sh [MHZ_DIVIDER], 15.000 for 60 MHz.
# XDC=fpga/pynq_z2/pins_hdmi.xdc puts three pins on the HDMI input instead of the codec.
# DEFS=-DVN_ZYNQ XDC=fpga/pynq_z2/pins_zynq.xdc connects them to controllers of the Zynq's processor side instead (zynq.v).
# RUN is what starts a command in the openXC7 container; CHIPDB is nextpnr's database for the part, made once with
#   pypy3 /nextpnr-xilinx/xilinx/python/bbaexport.py --device xc7z020clg400-1 --bba x.bba && bbasm -l x.bba xc7z020.bin
set -euo pipefail
cd "$(dirname "$0")/.."
DIV="${1:-15.000}"; MHZ=$(python3 -c "print(900/$DIV)"); OUT="build/fpga-$DIV${XDC:+-$(basename "$XDC" .xdc)}"; PART=xc7z020clg400-1
RUN="${RUN:-docker run --rm -v $PWD:$PWD -v $PWD/build:$PWD/build -w $PWD regymm/openxc7@sha256:35c910739e3a4b40850b85de31ebc8954985a66e982009f09123b70dbb0e75da}"
CHIPDB="${CHIPDB:-build/xc7z020.bin}"; DB=/nextpnr-xilinx/xilinx/external/prjxray-db/zynq7
mkdir -p "$OUT"
SRC=$(sed -n 's/^    - "\(.*\)"/src\/\1/p' info.yaml)
# Every 4-way selector of the delay lines stays one LUT, which has no spikes when it is set to another input of the same level.
# Merged with its neighbours, as the tool would have it, a new setting shows as a pulse of a few ns on the pin.
$RUN yosys -q -l "$OUT/synth.log" -p "
  read_verilog -sv -DVN_XC7 -DOUT_DIV=$DIV ${DEFS:-} $(echo $SRC) fpga/pynq_z2/cut.v fpga/pynq_z2/zynq.v fpga/pynq_z2/top.v
  setattr -mod -set keep_hierarchy 1 vn_mux4
  synth_xilinx -flatten -abc9 -arch xc7 -top top
  tee -o $OUT/selector.txt stat vn_mux4
  setattr -mod -unset keep_hierarchy vn_mux4
  flatten
  opt_clean -purge
  setparam -set INIT 1'1 t:FDPE r:INIT=1'x %i
  setparam -set INIT 1'0 t:FDCE r:INIT=1'x %i
  tee -o $OUT/usage.txt stat
  write_json $OUT/top.json"
$RUN nextpnr-xilinx --chipdb "$CHIPDB" --xdc "${XDC:-fpga/pynq_z2/pins.xdc}" --json "$OUT/top.json" --fasm "$OUT/top.fasm" \
  --freq "$MHZ" --seed "${SEED:-1}" --timing-allow-fail > "$OUT/pnr.log" 2>&1 || { tail -30 "$OUT/pnr.log"; exit 1; }
grep -E "Max frequency" "$OUT/pnr.log" | tail -4
$RUN sh -c "python3 /prjxray/utils/fasm2frames.py --part $PART --db-root $DB $OUT/top.fasm > $OUT/top.frames && xc7frames2bit --part_file $DB/$PART/part.yaml --part_name $PART --frm_file $OUT/top.frames --output_file $OUT/vernier.bit"
ls -l "$OUT/vernier.bit"
