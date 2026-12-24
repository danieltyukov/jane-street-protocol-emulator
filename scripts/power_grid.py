#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Is every shape of both supply nets connected, and how far does the supply drop?

    power_grid.py DEF CORNER PDK_ROOT OUT [NETLIST SDC SPEF]

DEF is the finished layout. PDK_ROOT holds ihp-sg13cmos5l. OUT gets the files made on the way and the report. The last
three add the voltage drop, worked out from the power the design uses at that corner. Needs openroad and the klayout
module, which the LibreLane image has.

LibreLane has this step too, but it cannot be used as it is: the abstract of the memories (their LEF file) says there is
Metal4 between the two supply pins of a column, the stripe that joins those pins crosses that spot, and OpenROAD calls it
a short. The memory's layout has no metal there. So this check removes an obstruction from its own copy of the abstract,
but only after looking into the layout, and only if nothing is there. The layout itself is made with the original files.
"""
import pathlib
import re
import subprocess
import sys

import klayout.db as kdb

METAL4 = 50                                     # GDS layer number


def without_empty(lef, gds):
    """The LEF text without those Metal4 obstructions under which the layout has no metal. Also how many went and stayed."""
    text = lef.read_text()
    layout = kdb.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    metal = kdb.Region()
    for info in layout.layer_infos():
        if info.layer == METAL4 and info.datatype in (0, 2):              # drawing and pin
            metal += kdb.Region(top.begin_shapes_rec(layout.layer(info)))
    metal.merge()
    size = re.search(r"SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", text)
    box = top.bbox()
    if abs(box.width() * layout.dbu - float(size[1])) > 1 or abs(box.height() * layout.dbu - float(size[2])) > 1:
        sys.exit(f"{gds.name}: {box.to_dtype(layout.dbu)} is not the size in the LEF, {size[0]}")
    out, inside, layer, pin, gone, kept, pins = [], False, None, False, 0, 0, 0
    for line in text.split("\n"):
        words = line.split()
        if words[:1] == ["OBS"]:
            inside = True
        elif words[:1] == ["PIN"]:
            pin = True
        elif words[:1] == ["END"]:
            inside, pin = False, pin and words[1:] == []
        elif words[:1] == ["LAYER"]:
            layer = words[1]
        elif inside and layer == "Metal4" and words[:1] == ["RECT"]:
            rect = kdb.DBox(*(float(x) for x in words[1:5])).to_itype(layout.dbu)
            if (metal & kdb.Region(rect)).is_empty():
                gone += 1
                continue
            kept += 1
        elif pin and layer == "Metal4" and words[:1] == ["RECT"]:         # proof that this is the right layer and place
            rect = kdb.DBox(*(float(x) for x in words[1:5])).to_itype(layout.dbu)
            if not (kdb.Region(rect) - metal).is_empty():
                sys.exit(f"{gds.name}: no metal under the pin at {line.strip()}")
            pins += 1
        out.append(line)
    if not pins:
        sys.exit(f"{lef.name}: no pins on Metal4")
    return "\n".join(out), gone, kept


def main():
    layout, corner, pdk, out = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3]) / "ihp-sg13cmos5l/libs.ref", pathlib.Path(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    cells, rams = pdk / "sg13cmos5l_stdcell", pdk / "sg13cmos5l_sram"
    used = sorted(set(re.findall(r"RM_IHPSG13_\w+", pathlib.Path(layout).read_text())))
    kind, volt, temp = re.fullmatch(r"\w+?_(\w+?)_(\d+p\d+)V_(m?\d+C)", corner).groups()
    tcl = [f"read_lef {f}" for f in sorted((cells / "lef").glob("*tech*.lef")) + sorted(
        f for f in (cells / "lef").glob("*.lef") if "tech" not in f.name)]
    for ram in used:
        text, gone, kept = without_empty(rams / f"lef/{ram}.lef", rams / f"gds/{ram}.gds")
        (out / f"{ram}.lef").write_text(text)
        print(f"{ram}: {gone} Metal4 obstructions with nothing under them, {kept} real ones")
        tcl.append(f"read_lef {out / ram}.lef")
    libs = [*(cells / "lib").glob(f"*{kind}_{volt}V_{temp}.lib"), *(next((rams / "lib").glob(f"{ram}_{kind}_*.lib")) for ram in used)]
    tcl += [f"read_liberty {f}" for f in libs] + [f"read_def {layout}"]
    if len(sys.argv) > 5:
        tcl += ["set ::env(CLOCK_PERIOD) 16.667", f"read_sdc {sys.argv[6]}", f"read_spef {sys.argv[7]}"]
    for net in ("VPWR", "VGND"):
        tcl.append(f"check_power_grid -net {net}")
        if len(sys.argv) > 5:
            tcl += [f"set_pdnsim_net_voltage -net {net} -voltage {volt.replace('p', '.') if net == 'VPWR' else 0}",
                    f"analyze_power_grid -net {net}"]
    (out / "check.tcl").write_text("\n".join(tcl) + "\nexit\n")
    r = subprocess.run(["openroad", "-exit", str(out / "check.tcl")], capture_output=True, text=True)
    (out / "check.log").write_text(r.stdout + r.stderr)
    said = r.stdout + r.stderr
    print("\n".join(x for x in said.split("\n") if re.search(r"PSM-|ERROR|IR drop|drop|voltage", x))[:3000])
    good = all(f"All shapes on net {net} are connected" in said for net in ("VPWR", "VGND"))
    print("power grid:", "connected" if good and not r.returncode else "NOT CONNECTED")
    return not good or r.returncode


if __name__ == "__main__":
    sys.exit(main())
