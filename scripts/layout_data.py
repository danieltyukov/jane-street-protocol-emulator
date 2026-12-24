#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What the project's page draws of the layout: scripts/layout_data.py DEF LEF... TAPS OUT

DEF is the finished layout, LEF the sizes of its cells and memories, TAPS the delay of every tap from the extracted wires. Writes OUT/chip.bin,
the cells and the wires of the sixteen delay lines, and OUT/chip.json, which says what is where in it.
"""
import array
import collections
import json
import pathlib
import re
import sys

BLOCKS = ["threads", "storage", "pin stage", "edge placers", "delay lines", "receivers", "edge timers", "host port", "memories", "clock tree"]
GRID = 30                                                # nm per unit in the file; 1724 um are 57,472 units
LAYERS = {"Metal1": 1, "Metal2": 2, "Metal3": 3, "Metal4": 4, "TopMetal1": 5}


def block(name):
    """The block a name in the netlist belongs to, or None where synthesis has made up the name."""
    for pattern, b in ((r"clkbuf|clkload|clknet|delaynet|\.u_gate|\.u_icg", 9), (r"u_[id]mem", 8), (r"u_timer", 6), (r"u_line[01]\.|u_into", 4),
                       (r"u_pl\.", 3), (r"u_out\.|u_mail|u_cal|u_entry|u_host|^h_", 7), (r"u_pins", 2),
                       (r"g_rx|u_rx", 5), (r"u_core\.u_\w+\.", 1), (r"u_core", 0)):
        if re.search(pattern, name):
            return b


def read_lef(path):
    size, name = {}, None
    for line in open(path):
        if m := re.match(r"MACRO (\S+)", line): name = m[1]
        elif (m := re.match(r"\s+SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", line)) and name: size[name] = float(m[1]), float(m[2])
    return size


def read_def(path):
    """Cells as {name: (kind, x, y)} and nets as {name: (connections, segments)}, in nm."""
    cells, nets, pins, part, text = {}, {}, {}, None, []
    for line in open(path):
        if m := re.match(r"(END )?(COMPONENTS|PINS|NETS|SPECIALNETS)\b", line):
            part = None if m[1] else m[2]
            continue
        if part not in ("COMPONENTS", "NETS", "PINS"): continue
        text.append(line)
        if not line.rstrip().endswith(";"): continue
        s, text = "".join(text).replace("\\", ""), []
        head = s.split(None, 3)
        if part == "COMPONENTS":
            if m := re.search(r"\( (-?\d+) (-?\d+) \)", s): cells[head[1]] = head[2], int(m[1]), int(m[2])
        elif part == "PINS":
            if m := re.search(r"PLACED \( (-?\d+) (-?\d+) \)", s): pins[head[1]] = int(m[1]), int(m[2])
        else:
            i = s.find("+ ROUTED")
            ends = re.findall(r"\( (\S+) (\S+) \)", s[:i] if i > 0 else s)
            wires = []
            for m in re.finditer(r"(?:ROUTED|NEW) (\w+)(?: TAPER)? \( (-?\d+) (-?\d+)(?: \d+)? \)(?: \( (\S+) (\S+)(?: \d+)? \))?", s[i:] if i > 0 else ""):
                if m[4] and m[1] in LAYERS:
                    x, y = int(m[2]), int(m[3])
                    wires.append((LAYERS[m[1]], x, y, x if m[4] == "*" else int(m[4]), y if m[5] == "*" else int(m[5])))
            nets[head[1]] = ends, wires
    return cells, nets, pins


def guess(cells, nets):
    """Blocks for the cells without a telling name: that of the signals they are connected to, nearest first."""
    of = {c: block(c) for c in cells}
    known = {n: block(n) for n in nets}
    at = collections.defaultdict(list)
    for n, (ends, _) in nets.items():
        if len(ends) <= 40:
            for c, _ in ends:
                if c in of: at[c].append((n, 1 / len(ends)))
    open_ = [c for c in cells if of[c] is None]
    for _ in range(12):
        votes = {}
        for n, (ends, _) in nets.items():
            if known[n] is None:
                v = collections.Counter(of[c] for c, _ in ends if of.get(c) is not None)
                if v: votes[n] = v.most_common(1)[0][0]
        new = {}
        for c in open_:
            v = collections.Counter()
            for n, w in at[c]:
                b = known[n] if known[n] is not None else votes.get(n)
                if b is not None and b != 9: v[b] += w
            if v: new[c] = v.most_common(1)[0][0]
        for c, b in new.items(): of[c] = 0 if b in (1, 8) else b      # logic beside a store belongs to the threads
    return of


def arrange(def_, lefs):
    """Reads a layout and gives its cells the order in which the page's data list them."""
    size = {k: v for f in lefs for k, v in read_lef(f).items()}
    cells, nets, pins = read_def(def_)
    logic = {c: v for c, v in cells.items() if not re.search(r"fill|decap|antenna", v[0]) and v[0] in size}
    of = guess(logic, nets)
    names = sorted(logic, key=lambda c: (of[c] or 0, logic[c][2], logic[c][1]))
    # which net each output drives, and which cells take it
    drives, takes = {}, collections.defaultdict(list)
    for n, (ends, _) in nets.items():
        for c, p in ends:
            if c in logic and p in ("X", "Y", "Q", "GCLK", "Z"): drives[c] = n
            else: takes[n].append((c, p))
    return cells, nets, pins, logic, size, of, names, drives, takes


def main():
    def_, *lefs, taps, out = sys.argv[1:]
    out = pathlib.Path(out)
    cells, nets, pins, logic, size, of, names, drives, takes = arrange(def_, lefs)
    number = {c: i for i, c in enumerate(names)}
    x, y, w = array.array("H"), array.array("H"), array.array("B")
    for c in names:
        kind, a, b = logic[c]
        x.append(a // GRID); y.append(b // GRID); w.append(min(255, round(size[kind][0] / 0.48)))
    starts = [next((i for i, c in enumerate(names) if (of[c] or 0) >= b), len(names)) for b in range(len(BLOCKS))] + [len(names)]

    # the way of an edge
    wires, index = array.array("H"), []

    def add(net):
        first = len(wires) // 5
        for layer, x0, y0, x1, y1 in nets[net][1]:
            wires.extend((layer, x0 // GRID, y0 // GRID, x1 // GRID, y1 // GRID))
        return [first, len(wires) // 5 - first]

    def way(cell, goal):
        """The shortest way through the logic from a cell to a pin of the chip, as a list of cells."""
        seen, todo = {cell: None}, collections.deque([cell])
        while todo:
            c = todo.popleft()
            for d, _ in takes[drives[c]] if c in drives else ():
                if d == "PIN":
                    if goal in (e[1] for e in nets[drives[c]][0] if e[0] == "PIN"):
                        path = []
                        while c is not None: path.append(c); c = seen[c]
                        return path[::-1]
                elif d not in seen and d in logic and not re.search(r"df|dl[hl]", logic[d][0]):
                    seen[d] = c; todo.append(d)
        raise SystemExit(f"no way from {cell} to {goal}")

    lines = []
    for p in range(8):
        for l in (0, 1):
            pre = f"u_pins.g_pin[{p}].u_pl.u_line{l}."
            into = [c for c in logic if c.startswith(f"u_pins.g_pin[{p}].u_pl.") and "u_into" in c and (f"into{l}" in c or pre in c)]
            step = lambda k, c: next(q for q in logic_at[pre] if f"g_step[{k}].u_step." in q and q.endswith(c))
            logic_at = {pre: [c for c in logic if c.startswith(pre)]}
            steps = []
            for k in range(63):
                a, b = step(k, "u_dly"), step(k, "u_inv")
                steps.append([number[a], number[b], *add(drives[a]), *add(drives[b])])
            tap = []
            last = next(c for c in logic_at[pre] if c.endswith("u_out.u_mux"))
            for k in range(64):
                c = next(q for q in logic_at[pre] if f"g_tap[{k}]." in q)
                chain = [c]
                while chain[-1] != last:                 # through the selector, whose cells keep their names as well
                    chain.append(next(d for d, _ in takes[drives[chain[-1]]] if d.startswith(pre)))
                tap.append([[number[c], *add(drives[c])] for c in chain[:-1]])
            tail = [[number[c], *add(drives[c])] for c in way(last, f"uio_out[{p}]")]
            lines.append(dict(pin=p, line=l, into=[[number[c], *add(drives[c])] for c in into], steps=steps, taps=tap, tail=tail))
    macros = [dict(name=c, x=v[1] // GRID, y=v[2] // GRID, box=[round(1000 * d) // GRID for d in size[v[0]]]) for c, v in cells.items() if v[0].startswith("RM_")]
    delays = collections.defaultdict(dict)
    if pathlib.Path(taps).exists():
        for row in open(taps):
            _, corner, p, l, edge, *v = row.split()
            delays[f"{p}{l}"].setdefault(corner.split("_")[0], {})[edge] = [round(1000 * (float(t) - float(v[0]))) for t in v]
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "chip.bin", "wb") as f:
        for part in (x, y, wires, w): part.tofile(f)
    json.dump(dict(grid=GRID / 1000, cells=len(names), wires=len(wires) // 5, blocks=BLOCKS, starts=starts, macros=macros, lines=lines, delays=delays,
                   pins={n: [a // GRID, b // GRID] for n, (a, b) in pins.items() if re.match(r"ui|uo|clk|rst", n)},
                   size=[1724160 // GRID, 710640 // GRID]), open(out / "chip.json", "w"), separators=(",", ":"))
    print({b: starts[i + 1] - starts[i] for i, b in enumerate(BLOCKS)}, len(wires) // 5, "wires")


if __name__ == "__main__":
    main()
