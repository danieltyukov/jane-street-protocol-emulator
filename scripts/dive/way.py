# SPDX-License-Identifier: Apache-2.0
"""way.py DATA OUT: the way of an edge through one delay line, for scene.py, in um of the die.

DATA is what layout_data.py has written. Takes the line that makes the best picture, compact and away from the edges
of the die. Prints the window around it whose shapes are worth drawing, as x0,y0,x1,y1; the pin is in OUT.
"""
import array
import json
import sys

data, out = sys.argv[1:3]
info = json.load(open(f"{data}/chip.json"))
raw = open(f"{data}/chip.bin", "rb").read()
cells, wires, grid = info["cells"], info["wires"], info["grid"]
die = [round(v * grid, 2) for v in info["size"]]
left, low = array.array("H", raw[:2 * cells]), array.array("H", raw[2 * cells:4 * cells])
wire, width = array.array("H", raw[4 * cells:4 * cells + 10 * wires]), raw[4 * cells + 10 * wires:]


def segments(first, count):
    return [[wire[5 * i], *[round(v * grid, 3) for v in wire[5 * i + 1:5 * i + 5]]] for i in range(first, first + count)]


def wiring(line):
    return [segments(s[2], s[3]) + segments(s[4], s[5]) for s in line["steps"]]


def focus(line):
    middles = [((a + c) / 2, (b + d) / 2) for step in wiring(line) for _, a, b, c, d in step]
    return middles, [sorted(m[k] for m in middles)[len(middles) // 2] for k in (0, 1)]


def beauty(line):
    middles, (x, y) = focus(line)
    seen = sum(abs(a - x) < 50 and abs(b - y) < 28 for a, b in middles) / len(middles)
    return seen + min(x, y, die[0] - x, die[1] - y, 120) / 120


line = max(info["lines"], key=beauty)
way = dict(pin=line["pin"], line=line["line"], die=die, focus=focus(line)[1], steps=wiring(line),
           tail=[s for t in line["taps"][40] + line["tail"] for s in segments(t[1], t[2])],
           cells=[[round(v, 2) for v in (left[i] * grid, low[i] * grid, left[i] * grid + width[i] * .48, low[i] * grid + 3.78)]
                  for s in line["steps"] for i in s[:2]])
corner = [min(max(round(way["focus"][k] - half), 0), int(way["die"][k]) - 2 * half) for k, half in enumerate((70, 40))]
way["window"] = [*corner, corner[0] + 140, corner[1] + 80]
json.dump(way, open(out, "w"))
print(",".join(map(str, way["window"])))
