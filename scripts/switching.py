#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Which cells of the finished layout switch when: scripts/switching.py DEF LEF... RECORDS OUT

RECORDS holds fast.fst, typ.fst and slow.fst, recorded in the simulation with the layout's delays while four protocols run at once:

    PLUSARGS=+record=2021900 test/routed/run.sh FINAL CORNER OUT 1 four_at_once

Every net is driven by one cell, so a change of the net is that cell switching. OUT/switching_CORNER.bin has for every half clock the cells
that switch in it: their numbers in chip.bin as steps from one to the next, then for each the time of its first change in 1/255 of the half
clock. OUT/switching.json says where each half begins and how many cells it has.
"""
import collections
import json
import pathlib
import re
import subprocess
import sys

import layout_data

CLOCKS = 24
HALF = 1e6 / 60 / 2                                      # ps


def changes(path, cell_of):
    """(time in ps, cell) of every change, and the times at which the clock at the chip's pin changes."""
    vcd = subprocess.run(["fst2vcd", path], capture_output=True, text=True, check=True).stdout
    head, body = vcd.split("$enddefinitions", 1)
    unit = {"s": 1e12, "ms": 1e9, "us": 1e6, "ns": 1e3, "ps": 1, "fs": 1e-3}
    m = re.search(r"\$timescale\s+(\d+)\s*(\w+)", head)
    scale, cell, clock = int(m[1]) * unit[m[2]], {}, None
    for m in re.finditer(r"\$var \w+ 1 (\S+) (.+?) \$end", head):
        name = re.sub(r"\\| ", "", m[2])
        if name == "clk": clock = m[1]
        if name in cell_of: cell[m[1]] = cell_of[name]
    out, edges, level, now, first = [], [], {}, 0, None
    for line in body.splitlines():
        if line.startswith("#"):
            now = int(line[1:]) * scale
            first = now if first is None else first
        elif line and line[0] in "01":
            code, new = line[1:], line[0]
            if level.get(code) not in (None, new) and now > first:
                if code in cell: out.append((now, cell[code]))
                if code == clock: edges.append((now, new))
            level[code] = new
        elif line and line[0] in "xz":
            level.pop(line[1:], None)
    return out, edges, len(cell)


def main():
    def_, *lefs, records, out = sys.argv[1:]
    out = pathlib.Path(out)
    _, _, _, _, _, of, names, drives, _ = layout_data.arrange(def_, lefs)
    number = {c: i for i, c in enumerate(names)}
    cell_of = {n: number[c] for c, n in drives.items()}
    at, counts, total = {}, {}, 0
    for corner in ("fast", "typ", "slow"):
        found, edges, known = changes(pathlib.Path(records) / f"{corner}.fst", cell_of)
        begin = next(t for t, new in edges if new == "1")
        halves = [{} for _ in range(2 * CLOCKS)]
        for t, c in sorted(found):
            h = int((t - begin) // HALF)
            if 0 <= h < len(halves): halves[h].setdefault(c, (t - begin - h * HALF) / HALF)
        data, at[corner] = bytearray(), []
        for h in halves:
            at[corner].append([len(data), len(h)])
            steps, last = bytearray(), 0
            for c in sorted(h):
                step, last = c - last, c
                while step >= 255: steps.append(255); step -= 255
                steps.append(step)
            data += steps + bytes(int(h[c] * 255) for c in sorted(h))
        counts[corner] = [len(a | b) for a, b in zip((set(h) for h in halves[::2]), (set(h) for h in halves[1::2]))]
        (out / f"switching_{corner}.bin").write_bytes(data)
        total += len(data)
        busy = collections.Counter(layout_data.BLOCKS[of[names[c]] or 0] for h in halves for c in h)
        print(corner, f"{known} nets known, a clock switches {min(counts[corner])} to {max(counts[corner])} cells, {len(set().union(*halves))} of {len(names)} in all")
        when = collections.defaultdict(list)
        for h in halves[::2]:
            for c, t in h.items(): when[layout_data.BLOCKS[of[names[c]] or 0]].append(t * HALF / 1000)
        print("   cells per clock, and the middle time after the rising edge:",
              {b: (round(n / CLOCKS), f"{sorted(when[b])[len(when[b]) // 2]:.2f} ns") for b, n in busy.most_common() if when[b]})
    json.dump(dict(clocks=CLOCKS, halves=at, cells=counts), open(out / "switching.json", "w"), separators=(",", ":"))
    print(total, "bytes")


if __name__ == "__main__":
    main()
