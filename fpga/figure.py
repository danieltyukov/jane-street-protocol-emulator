#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draws docs/img/codec_spi_{light,dark}.svg from fpga/results/codec_spi_shmoo.csv. Needs matplotlib."""
import csv
import pathlib

import matplotlib
matplotlib.use("svg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPAN = 9.0
THEMES = {
    "light": dict(surface="#ffffff", ink="#191919", soft="#666666", line="#d9d9d9", good="#cce3fd", some="#519ced", bad="#0e3d7e"),
    "dark": dict(surface="#0d1117", ink="#efefef", soft="#9c9c9c", line="#3a3a3a", good="#16324f", some="#338ced", bad="#cce3fd"),
}


def cells():
    """(clock rate, moment of the data change after the codec's sampling edge in ns, passed of 4)

    With no skew the data changes on the falling edge, half a period from the edges that sample it. Moved later, it
    comes close to the next edge, which should still read the new value (setup). Moved earlier, it comes close to the
    edge before, which should still read the old value (hold). Each side of the figure is one of the two.
    The way out through the FPGA is longer for one pin than for the other. The file says by how much, and that is taken out.
    """
    behind = next(float(l.split(":")[1]) for l in open(ROOT / "fpga/results/codec_spi_shmoo.csv") if l.startswith("# data pin behind"))
    for row in csv.reader(l for l in open(ROOT / "fpga/results/codec_spi_shmoo.csv") if l[0].isdigit()):
        mhz, skew, passed = float(row[0]), float(row[1]), int(row[2])
        half = 500 / mhz
        at = skew + half if skew < 0 else skew - half
        if 0 <= at * (-1 if skew > 0 else 1) <= SPAN + abs(behind):
            yield mhz, at + behind, passed


def draw(name, c):
    plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Inter", "Helvetica", "Arial", "DejaVu Sans"],
                         "font.size": 10, "svg.fonttype": "path", "svg.hashsalt": "vernier"})
    fig, ax = plt.subplots(figsize=(8.2, 4.7), facecolor=c["surface"])
    ax.set_facecolor(c["surface"])
    step = 8 / 256 * 25
    for mhz, at, passed in cells():
        color = c["good"] if passed == 4 else c["bad"] if passed == 0 else c["some"]
        ax.add_patch(Rectangle((at - step / 2 + 0.05, mhz - 0.085), step - 0.1, 0.17, color=color, linewidth=0))
    for x in (-5, 5):
        ax.plot([x, x], [4.85, 10.15], color=c["ink"], linewidth=1.2, linestyle=(0, (4, 3)))
    ax.annotate("", (-5, 10.32), (5, 10.32), arrowprops=dict(arrowstyle="<->", color=c["ink"], linewidth=1, shrinkA=0, shrinkB=0))
    ax.text(0, 10.42, "data sheet: hold the data still here", ha="center", va="bottom", color=c["ink"])
    for x, color, text in ((-8.9, c["good"], "4 of 4 transfers right"), (-4.7, c["some"], "1 to 3 right"), (-1.9, c["bad"], "none right")):
        ax.add_patch(Rectangle((x, 11.13), 0.4, 0.2, color=color, linewidth=0, clip_on=False))
        ax.text(x + 0.6, 11.23, text, va="center", color=c["soft"])
    ax.set_xlim(-SPAN, SPAN)
    ax.set_ylim(4.8, 11.45)
    ax.set_yticks(range(5, 11))
    ax.set_xticks([-7.5, -5, -2.5, 0, 2.5, 5, 7.5], ["7.5 before", "5", "2.5", "clock edge", "2.5", "5", "7.5 after"])
    ax.set_xlabel("when the data line changes, in ns from the clock edge at which the codec reads it", color=c["soft"])
    ax.set_ylabel("SPI clock, MHz", color=c["soft"])
    ax.tick_params(length=0, colors=c["soft"])
    for side in ax.spines.values():
        side.set_visible(False)
    fig.tight_layout()
    out = ROOT / f"docs/img/codec_spi_{name}.svg"
    fig.savefig(out, metadata={"Date": None, "Creator": None})
    plt.close(fig)
    return out


if __name__ == "__main__":
    for name, colors in THEMES.items():
        print(draw(name, colors))
