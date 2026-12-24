# SPDX-License-Identifier: Apache-2.0
"""Draws edge_*.svg (how an edge is placed) and blocks_*.svg (the block diagram), each for light and dark pages."""
import pathlib

THEMES = {
    "light": dict(ink="#0b0b0b", soft="#52514e", line="#c3c2b7", face="#f4f3ee", blue="#2a78d6", pale="#dbe8f9", orange="#c2571a"),
    "dark": dict(ink="#ffffff", soft="#c3c2b7", line="#52514e", face="#262624", blue="#5598e7", pale="#1d3350", orange="#ee8a4f"),
}
CLOCK_NS, STEP_NS = 1000 / 60, 0.228                    # 60 MHz; mean output step after routing, typical corner


class Drawing:
    def __init__(self, width, height, theme, label):
        self.w, self.h, self.c, self.label, self.out = width, height, theme, label, []

    def add(self, s):
        self.out.append(s)

    def text(self, x, y, s, size=14, color="ink", anchor="start", bold=False):
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{self.c[color]}" text-anchor="{anchor}"'
                 f'{" font-weight=" + chr(34) + "600" + chr(34) if bold else ""}>{s}</text>')

    def path(self, points, color="ink", width=2, dash="", arrow=False):
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points)
        self.add(f'<path d="{d}" fill="none" stroke="{self.c[color]}" stroke-width="{width}"'
                 f'{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}'
                 f'{f" marker-end={chr(34)}url(#{color}){chr(34)}" if arrow else ""}/>')

    def box(self, x, y, w, h, title, *lines, face="face", edge="line", size=14):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{self.c[face]}" stroke="{self.c[edge]}" stroke-width="1.5"/>')
        top = y + h / 2 - 9 * len(lines) + 5
        self.text(x + w / 2, top, title, size, anchor="middle", bold=True)
        for i, s in enumerate(lines):
            self.text(x + w / 2, top + 18 * (i + 1), s, 12, "soft", "middle")

    def save(self, path):
        heads = "".join(f'<marker id="{k}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto" '
                        f'markerUnits="userSpaceOnUse"><path d="M0 0.5 L8 4 L0 7.5 Z" fill="{self.c[k]}"/></marker>'
                        for k in ("ink", "soft", "blue", "orange"))
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" '
                        f'font-family="Arial, Helvetica, sans-serif" role="img" aria-label="{self.label}"><defs>{heads}</defs>\n'
                        + "\n".join(self.out) + "\n</svg>\n")


def edge(theme):
    """One edge at T = 2.73 clocks: launched by the falling clock edge at 2.5, the rest added by delay steps."""
    d = Drawing(800, 300, theme, "An edge asked for at 2.73 clocks leaves on the falling clock edge at 2.5 and takes "
                                 "17 delay steps more, so the pin changes at 2.73.")
    x0, unit, T = 150, 200, 2.73
    launch, steps = 2.5, round((T - 2.5) * CLOCK_NS / STEP_NS)
    x = lambda t: x0 + (t - 1) * unit                                                       # noqa: E731
    rows = dict(clock=70, launched=135, pin=235)
    for name, y in rows.items():
        d.text(20, y + 5, name, 14, "soft")
    y, wave = rows["clock"], []
    for n in range(1, 4):
        wave += [(x(n), y + 14), (x(n), y - 14), (x(n + 0.5), y - 14), (x(n + 0.5), y + 14)]
        d.text(x(n), y - 24, str(n), 13, "soft", "middle")
    d.path(wave + [(x(4), y + 14), (x(4), y - 14)], "soft")
    d.text(x(4), y - 24, "4", 13, "soft", "middle")
    y = rows["launched"]
    d.path([(x(launch), rows["clock"] + 18), (x(launch), y - 16)], "line", 1.5, "3 3")
    d.path([(x(1), y + 14), (x(launch), y + 14), (x(launch), y - 14), (x(4), y - 14)], "soft")
    width = (x(T) - x(launch)) / steps
    for i in range(steps):
        color = theme["blue"] if i % 2 else theme["pale"]
        d.add(f'<rect x="{x(launch) + i * width:.2f}" y="174" width="{width:.2f}" height="14" fill="{color}" stroke="{theme["blue"]}" stroke-width="0.6"/>')
    d.path([(x(launch), y + 18), (x(launch), 174)], "line", 1.5, "3 3")
    d.text(x(launch) - 12, 186, f"{steps} delay steps", 13, "blue", "end")
    y = rows["pin"]
    d.path([(x(T), 188), (x(T), y - 16)], "blue", 1.5, "3 3")
    d.path([(x(1), y + 14), (x(T), y + 14), (x(T), y - 14), (x(4), y - 14)], "blue", 3)
    d.text(x(T) + 10, y + 10, f"T = {T} clocks = {T * CLOCK_NS:.1f} ns", 15, "blue", bold=True)
    d.text(20, 285, f"60 MHz clock: {CLOCK_NS:.1f} ns. One step: {STEP_NS:.2f} ns, typical corner, extracted from the layout.", 12, "soft")
    return d


def blocks(theme):
    d = Drawing(900, 430, theme, "Block diagram. Programs in instruction memory run on four threads. Their timed actions go through the pin stage "
                                 "to eight edge placers and the pins. Four edge timers send the times of input edges back to the threads.")
    d.box(20, 40, 140, 70, "Host port", "SPI, any host")
    d.box(20, 150, 140, 70, "Instructions", "512 words, SRAM")
    d.box(20, 260, 140, 70, "Data", "256 words, SRAM")
    d.add(f'<rect x="215" y="40" width="215" height="290" rx="4" fill="{theme["face"]}" stroke="{theme["line"]}" stroke-width="1.5"/>')
    d.text(322, 62, "Four threads", 14, anchor="middle", bold=True)
    d.text(322, 80, "one pipeline, taken in turn", 12, "soft", "middle")
    for i in range(4):
        d.box(230, 94 + i * 57, 185, 47, f"Thread {i}", "registers, time T, bit engine", face="pale", edge="blue", size=13)
    d.box(490, 60, 130, 90, "Pin stage", "queues of actions", "adds each pin's skew")
    d.box(680, 60, 120, 90, "Edge placers", "8, output edges", "between clocks", face="pale", edge="blue")
    d.box(680, 230, 120, 90, "Edge timers", "4, input edges", "to a fraction", face="pale", edge="blue")
    d.box(490, 230, 130, 90, "Bit receivers", "sampling, queues", "of edge times")
    d.text(868, 178, "8 pins", 14, anchor="middle", bold=True)
    for y in range(2, 10):
        d.add(f'<rect x="850" y="{170 + y * 8}" width="36" height="5" fill="{theme["soft"]}"/>')
    for a, b in (((160, 75), (213, 75)), ((160, 185), (213, 185)), ((160, 295), (213, 295))):
        d.path([a, b], "soft", 1.5, arrow=True)
    d.path([(430, 105), (488, 105)], "blue", 2.5, arrow=True)
    d.path([(620, 105), (678, 105)], "blue", 2.5, arrow=True)
    d.path([(800, 105), (868, 105), (868, 158)], "blue", 2.5, arrow=True)
    d.path([(868, 256), (868, 275), (802, 275)], "orange", 2.5, arrow=True)
    d.path([(680, 275), (622, 275)], "orange", 2.5, arrow=True)
    d.path([(490, 275), (432, 275)], "orange", 2.5, arrow=True)
    d.path([(740, 150), (740, 228)], "soft", 1.5, "4 3", arrow=True)
    d.text(730, 194, "calibration", 12, "soft", "end")
    d.path([(490, 370), (530, 370)], "blue", 2.5, arrow=True)
    d.text(540, 375, "&quot;this pin, at time T&quot;", 13)
    d.path([(490, 398), (530, 398)], "orange", 2.5, arrow=True)
    d.text(540, 403, "&quot;it changed at time T&quot;", 13)
    return d


if __name__ == "__main__":
    here = pathlib.Path(__file__).parent
    for name, theme in THEMES.items():
        edge(theme).save(here / f"edge_{name}.svg")
        blocks(theme).save(here / f"blocks_{name}.svg")
