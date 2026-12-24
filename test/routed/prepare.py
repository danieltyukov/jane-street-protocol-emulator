#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Makes a finished layout ready for simulation with the delays extracted from it.

    prepare.py FINAL CORNER PDK_VERILOG_DIR OUT

FINAL is the folder "final" of a LibreLane run. OUT receives netlist.v, cells.v and delays.sdf for one corner.

Icarus Verilog takes one delay per pair of cell pins and no wire delays. So the delay of the wire in front of an input is added
to the cell's delays from that input, and where a delay depends on the levels of the other inputs, which changes it by a few
picoseconds, the mean is used. Setup and hold times are not checked here: static timing analysis does that for every path.
"""
import collections
import pathlib
import re
import sys


def safe(name):
    return re.sub(r"\W", "_", name.replace("\\", ""))


def netlist(text):
    text = re.sub(r"(?ms)^ sg13cmos5l_(fill|decap)\w* .*?;\n", "", text)
    return re.sub(r"(?m)^( \w+ )\\(\S+) +\(", lambda m: f"{m[1]}{safe(m[2])} (", text)


def cells(text):
    def module(m):
        body = m[0]
        for names in re.findall(r"wire (delayed_[^;]*);", body):              # the timing checks used to drive these
            follow = "".join(f" assign {n} = {n[8:]};" for n in re.split(r"[,\s]+", names))
            body = body.replace(f"wire {names};", f"wire {names};{follow}")

        def specify(s):
            pairs = dict.fromkeys(tuple(re.findall(r"\w+", re.sub(r"posedge|negedge", "", path))[:2]) for path in
                                  re.findall(r"\((?:(?:posedge|negedge) )?\w+ *[-+]?=> *(?:\([^()]*\)|\w+)\)", s[0]))
            return "specify\n" + "".join(f"    ({a} => {b}) = 0;\n" for a, b in pairs) + "  endspecify"
        return re.sub(r"(?s)\bspecify\b.*?\bendspecify\b", specify, body)
    return re.sub(r"(?ms)^module .*?^endmodule", module, text)


def values(text):
    """The middle of every (min:typ:max) triple, None for an empty one."""
    def middle(triple):
        low, typical, high = triple.split(":")
        return float(typical) if typical else (float(low) + float(high)) / 2
    return [middle(x) if x else None for x in re.findall(r"\(([^()]*)\)", text)]


def delays(text):
    """Returns the delay file and the slowest access of a memory."""
    wires = {m[1]: values(m[2]) for m in re.finditer(r"\(INTERCONNECT \S+ (\S+) (.*)\)", text)}
    out, access = ['(DELAYFILE\n (SDFVERSION "3.0")\n (DIVIDER .)\n (TIMESCALE 1ns)\n'], 0.0
    for cell in re.split(r"\n \(CELL\n", text)[1:]:
        kind, inst = re.search(r'CELLTYPE "(\S+)"', cell)[1], re.search(r"\(INSTANCE ?(\S*)\)", cell)[1]
        paths = collections.defaultdict(list)
        for m in re.finditer(r"\(IOPATH (?:\(\w+ (\S+?)\)|(\S+)) (\S+) ((?:\([^()]*\) ?)+)\)", cell):
            v = values(m[4])
            paths[m[1] or m[2], m[3]].append(v if len(v) > 1 else v * 2)
        if kind.startswith("RM_"):
            access = max([access] + [x for (a, b), p in paths.items() if a == "A_CLK" for v in p for x in v if x])
        if not inst or not paths or not kind.startswith("sg13"):
            continue
        out.append(f' (CELL (CELLTYPE "{kind}") (INSTANCE {safe(inst)}) (DELAY (ABSOLUTE\n')
        for (a, b), found in paths.items():
            wire = wires.get(f"{inst}.{a}", [0.0])
            both = [[v[edge] for v in found if v[edge] is not None] for edge in (0, 1)]
            both = [sum(x) / len(x) if x else None for x in both]
            rise, fall = (x if x is not None else next((y for y in both if y is not None), 0.0) for x in both)
            extra = sum(wire) / len(wire)
            out.append(f"  (IOPATH {a} {b} ({rise + extra:.3f}) ({fall + extra:.3f}))\n")
        out.append(" )))\n")
    return "".join(out) + ")\n", access


def main():
    final, corner, pdk, out = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3]), pathlib.Path(sys.argv[4])
    out.mkdir(parents=True, exist_ok=True)
    (sdf,), (nl,) = (final / "sdf" / corner).glob("*.sdf"), (final / "nl").glob("*.v")
    text, access = delays(sdf.read_text())
    (out / "delays.sdf").write_text(text)
    logic = netlist(nl.read_text())
    (out / "netlist.v").write_text(logic)
    timed, there = (set(re.findall(r, t, re.M)) for r, t in ((r"\(INSTANCE (\w+)\)", text), (r"^ sg13cmos5l_\w+ (\w+) +\(", logic)))
    assert timed <= there, f"{len(timed - there)} cells with delays are not in the netlist: {sorted(timed - there)[:3]}"
    (out / "cells.v").write_text(cells((pdk / "sg13cmos5l_stdcell/verilog/sg13cmos5l_stdcell.v").read_text()))
    memory = (pdk / "sg13cmos5l_sram/verilog/RM_IHPSG13_1P_core_behavioral_bm_bist.v").read_text()
    memory, n = re.subn(r"assign\s+A_DOUT\s*=", f"assign #{access:.3f} A_DOUT =", memory)
    assert n == 1, "the memory model has changed"
    (out / "memory.v").write_text(memory)
    print(f"{corner}: {text.count('(CELL ')} cells with delays, memory access {access:.2f} ns")


if __name__ == "__main__":
    main()
