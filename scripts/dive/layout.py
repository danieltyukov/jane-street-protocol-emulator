# SPDX-License-Identifier: Apache-2.0
"""Run by KLayout: what scene.py draws of a finished layout, the whole die as one mask per layer and a window of it as real shapes.

klayout -z -nc -rx -r layout.py -rd gds=FILE -rd out=DIR -rd window=x0,y0,x1,y1 (um)
"""
import json

import klayout.db as db
import klayout.lay as lay

SHAPES = {"Activ": 1, "GatPoly": 5, "Cont": 6, "Metal1": 8, "Via1": 19, "Metal2": 10, "Via2": 29, "Metal3": 30, "Via3": 49, "Metal4": 50}
MASKS = ("GatPoly", "Metal1", "Metal2", "Metal3", "Metal4")

view = lay.LayoutView()
view.load_layout(gds, True)                                 # noqa: F821, gds, out and window come from the command line
view.max_hier()
layout = view.active_cellview().layout()
top, dbu = layout.top_cell(), layout.dbu
die = db.DBox(0, 0, *[round(v, 2) for v in (top.dbbox().right, top.dbbox().top)])

for option, value in {"background-color": "#000000", "grid-visible": "false", "text-visible": "false", "cell-box-visible": "false"}.items():
    view.set_config(option, value)
for name in MASKS:
    view.clear_layers()
    paint = lay.LayerPropertiesNode()
    paint.source, paint.fill_color, paint.frame_color, paint.dither_pattern, paint.width = f"{SHAPES[name]}/0@1", 0xffffff, 0xffffff, 0, 0
    view.insert_layer(view.end_layers(), paint)
    view.save_image_with_options(f"{out}/{name}.png", 6000, round(6000 * die.height() / die.width()), 1, 2, 0, die, False)  # noqa: F821

x0, y0, x1, y1 = [round(float(v) / dbu) for v in window.split(",")]  # noqa: F821
area, shapes = db.Box(x0, y0, x1, y1), {}
for name, number in SHAPES.items():
    region = db.Region(top.begin_shapes_rec_touching(layout.layer(number, 0), area)) & db.Region(area)
    region.merge()
    ring = lambda points: [[p.x * dbu, p.y * dbu] for p in points]
    shapes[name] = [[ring(p.each_point_hull())] + [ring(p.each_point_hole(h)) for h in range(p.holes())] for p in region.each()]
with open(f"{out}/shapes.json", "w") as f:                  # noqa: F821
    json.dump(shapes, f)
print("die", die, "shapes", {k: len(v) for k, v in shapes.items()})
