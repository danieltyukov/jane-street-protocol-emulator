# SPDX-License-Identifier: Apache-2.0
"""Run by Blender: one picture of the dive from the whole die down to the transistors of a delay line.

blender -b -P scene.py -- WORK T OUT.png SAMPLES WIDTH THREADS

WORK holds what way.py (way.json) and layout.py (masks and shapes.json) have written. T runs from 0, the whole die, to 1, the gates.
Heights and thicknesses are those of the process; everything drawn comes from the finished layout.
"""
import json
import math
import sys

import bpy
import numpy as np
from mathutils import Vector

work, T, out, samples, width, threads = sys.argv[sys.argv.index("--") + 1:]
T = float(T)
way, shapes = json.load(open(f"{work}/way.json")), json.load(open(f"{work}/shapes.json"))
DW, DH = way["die"]
X0, Y0, X1, Y1 = way["window"]
# bottom and top of each layer in um, the metals as in the process kit's technology LEF, and the order in which they come off
HEIGHT = {"Activ": (-.01, .04), "GatPoly": (.04, .2), "Cont": (.04, .93), "Metal1": (.93, 1.33), "Via1": (1.33, 1.88), "Metal2": (1.88, 2.33),
          "Via2": (2.33, 2.88), "Metal3": (2.88, 3.33), "Via3": (3.33, 3.88), "Metal4": (3.88, 4.33)}
OFF = {"Metal4": 0, "Via3": 0, "Metal3": 1, "Via2": 1, "Metal2": 2, "Via1": 2, "Metal1": 3, "Cont": 3}
# colour, metallic, roughness
LOOK = {"Activ": ((.045, .085, .11), .2, .45), "GatPoly": ((.80, .33, .13), .75, .34), "Via": ((.30, .32, .35), 1, .4), "Metal1": ((.42, .47, .54), 1, .30),
        "Metal2": ((.56, .61, .68), 1, .27), "Metal3": ((.70, .74, .80), 1, .24), "Metal4": ((.90, .86, .78), 1, .20)}


def ramp(a, b, t):
    t = max(0, min(1, (t - a) / (b - a)))
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a + (b - a) * t


near, lift = ramp(0, .46, T), max(0, (T - .55) / .38 * 4)
# Real shapes have gaps and look darker than a picture of them. So from afar the masks stand in for them too, and up close the masks are dimmed.
afar, dim = 1 - ramp(.12, .30, T), mix(1, .62, ramp(.14, .36, T))


def raised(layer):
    """How far a layer has risen, and how much of it is still seen."""
    t = max(0, min(1, lift - OFF.get(layer, 9)))
    return 26 * t * t, 1 - ramp(.45, 1, t)


# ---------------------------------------------------------------- materials
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    return m, m.node_tree, next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def look(kind, seen=1, mask=None):
    colour, metallic, rough = LOOK[kind]
    if mask and kind != "Metal4": colour = [c * dim for c in colour]       # the wide straps on top have no gaps
    m, tree, shader = material(kind)
    inputs, link = shader.inputs, tree.links.new
    inputs["Base Color"].default_value, inputs["Metallic"].default_value = (*colour, 1), metallic
    noise, place, spread = (tree.nodes.new(f"ShaderNode{n}") for n in ("TexNoise", "NewGeometry", "MapRange"))
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 1.6, 4
    spread.inputs["To Min"].default_value, spread.inputs["To Max"].default_value = rough * .75, min(1, rough * 1.5)
    link(place.outputs["Position"], noise.inputs["Vector"])
    link(noise.outputs[0], spread.inputs["Value"])
    link(spread.outputs[0], inputs["Roughness"])
    inputs["Alpha"].default_value = seen
    if mask:
        picture, fade = tree.nodes.new("ShaderNodeTexImage"), tree.nodes.new("ShaderNodeMath")
        picture.image = bpy.data.images.load(f"{work}/{mask}.png")
        picture.image.colorspace_settings.name = "Non-Color"
        fade.operation, fade.inputs[1].default_value = "MULTIPLY", seen
        link(picture.outputs["Color"], fade.inputs[0])
        link(fade.outputs[0], inputs["Alpha"])
    return m


def glow(strength, seen=1):
    m, _, shader = material("glow")
    for name, value in {"Base Color": (.01, .05, .3, 1), "Emission Color": (.012, .13, 1, 1), "Emission Strength": strength, "Alpha": seen, "Roughness": .3}.items():
        shader.inputs[name].default_value = value
    return m


# ---------------------------------------------------------------- shapes
def add(data, m, z=0):
    data.materials.append(m)
    thing = bpy.data.objects.new(data.name, data)
    thing.location.z = z
    scene.collection.objects.link(thing)


def boxes(rects, z0, z1, m):
    points, faces = [], []
    for x0, y0, x1, y1 in rects:
        k = len(points)
        points += [(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        faces += [(k, k + 3, k + 2, k + 1), (k + 4, k + 5, k + 6, k + 7)] + [(k + i, k + (i + 1) % 4, k + 4 + (i + 1) % 4, k + 4 + i) for i in range(4)]
    if points:
        mesh = bpy.data.meshes.new("boxes")
        mesh.from_pydata(points, [], faces)
        add(mesh, m)


def solid(polygons, z0, z1, m, bevel):
    curve = bpy.data.curves.new("shapes", "CURVE")
    curve.dimensions, curve.fill_mode, curve.extrude, curve.bevel_depth, curve.bevel_resolution, curve.offset = "2D", "BOTH", (z1 - z0) / 2 - bevel, bevel, 0, -bevel
    for polygon in polygons:
        for ring in polygon:
            line = curve.splines.new("POLY")
            line.points.add(len(ring) - 1)
            line.use_cyclic_u = True
            for point, (x, y) in zip(line.points, ring): point.co = (x, y, 0, 1)
    add(curve, m, (z0 + z1) / 2)


def sheet(z, m, parts=((0, 0, DW, Y0), (0, Y1, DW, DH), (0, Y0, X0, Y1), (X1, Y0, DW, Y1))):
    """A layer of the whole die as a masked plane, open where the real shapes are."""
    points, faces = [], []
    for a, b, c, d in parts:
        k = len(points)
        points += [(a, b, z), (c, b, z), (c, d, z), (a, d, z)]
        faces.append((k, k + 1, k + 2, k + 3))
    mesh = bpy.data.meshes.new("sheet")
    mesh.from_pydata(points, [], faces)
    at = mesh.uv_layers.new()
    for i, corner in enumerate(mesh.loops): at.data[i].uv = (points[corner.vertex_index][0] / DW, points[corner.vertex_index][1] / DH)
    add(mesh, m)


def in_line(polygon):
    """Whether a gate belongs to one of the delay line's own cells."""
    x, y = (sum(p[k] for p in polygon[0]) / len(polygon[0]) for k in (0, 1))
    return any(a <= x <= c and b <= y <= d for a, b, c, d in way["cells"])


boxes([(-6, -6, DW + 6, DH + 6)], -34, -.02, look("Activ"))
for layer, polygons in shapes.items():
    up, seen = raised(layer)
    if seen <= .01: continue
    z0, z1 = HEIGHT[layer][0] + up, HEIGHT[layer][1] + up
    if layer in LOOK and layer != "Activ":
        sheet(z1, look(layer, seen, layer))
        if afar > 0: sheet(z1 + .06, look(layer, seen * afar, layer), [way["window"]])
    if layer.startswith(("Via", "Cont")):
        boxes([(min(p[0] for p in q[0]), min(p[1] for p in q[0]), max(p[0] for p in q[0]), max(p[1] for p in q[0])) for q in polygons], z0, z1, look("Via", seen))
        continue
    if layer == "GatPoly" and T > .8:                       # at the end the gates the edge went through light up
        solid([q for q in polygons if in_line(q)], z0, z1 + .01, glow(1.5 * ramp(.86, .98, T) + .02), .01)
        polygons = [q for q in polygons if not in_line(q)]
    if polygons: solid(polygons, z0, z1, look(layer, seen), .01 if layer == "GatPoly" else .03)

# ---------------------------------------------------------------- the camera: equal zoom in equal time, then a slow turn low over the wires
FAR, CLOSE = 2500, 96
distance = math.exp(mix(math.log(FAR), math.log(CLOSE), near)) * mix(1, .60, ramp(.42, 1, T))
height = math.radians(mix(mix(74, 33, ramp(.02, .5, T)), 47, ramp(.80, 1, T)))
turn = math.radians(mix(mix(-90, -66, near), -46, ramp(.36, 1, T)))
target = Vector((DW / 2, DH / 2, 0)).lerp(Vector((*way["focus"], 0)), min(1, 1 - (distance - 90) / (FAR - 90)))
target.z = mix(2, 1, ramp(.5, 1, T))
lens = bpy.data.cameras.new("camera")
lens.lens, lens.clip_start, lens.clip_end = 46, .1, 20000
lens.dof.use_dof, lens.dof.focus_distance, lens.dof.aperture_fstop = True, distance, mix(60, 9, near) / distance
camera = scene.camera = bpy.data.objects.new("camera", lens)
scene.collection.objects.link(camera)
camera.location = target + distance * Vector((math.cos(height) * math.cos(turn), math.cos(height) * math.sin(turn), math.sin(height)))
camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()

# ---------------------------------------------------------------- the edge: the wires it has run through glow, brightest at its head
wide = max(.30, distance * .0011)                           # seen from far away the wires are drawn wider than they are
head = mix(-6, len(way["steps"]) + 3, max(0, min(1, (T - .12) / .80)))


def light(segments, strength):
    layers = {}
    for layer, a, b, c, d in segments: layers.setdefault(f"Metal{layer}", []).append((min(a, c) - wide / 2, min(b, d) - wide / 2, max(a, c) + wide / 2, max(b, d) + wide / 2))
    for layer, rects in layers.items():
        up, seen = raised(layer)
        up += 4.5 * afar                                    # above all layers as long as those are only pictures
        if seen > .02: boxes(rects, HEIGHT[layer][0] + up - .03, HEIGHT[layer][1] + up + .04, glow(strength, seen))


for k, segments in enumerate(way["steps"]): light(segments, .18 if head < k else 1.25 + 7 * math.exp((k - head) / 1.8))
light(way["tail"], 1.1)

# ---------------------------------------------------------------- light from all around: a dark room with soft lamps
rows, columns = np.mgrid[0:256, 0:512]
up, around = (rows / 256 - .5) * 180, (columns / 512 - .5) * 360
room = np.zeros((256, 512, 4), np.float32)
room[..., 3] = 1
for i, c in enumerate((.018, .026, .036)): room[..., i] = c * (1 + np.clip(up / 60, 0, 1) * 2)


def lamp(at, above, half_width, half_height, colour, power, soft):
    away = np.maximum(np.abs((around - at + 180) % 360 - 180) - half_width, 0) ** 2 + np.maximum(np.abs(up - above) - half_height, 0) ** 2
    for i in range(3): room[..., i] += np.exp(-away / (2 * soft ** 2)) * power * colour[i]


lamp(100, 40, 30, 5, (.86, .94, 1), 1.9, 7)
lamp(-120, 24, 50, 2, (.40, .62, 1), 1.5, 4)
lamp(20, 30, 8, 8, (1, .78, .55), mix(.12, 2.0, ramp(.42, .62, T)), 6)
lamp(175, 12, 26, 2, (.8, .9, 1), 1.3, 3)
lamp(60, 82, 180, 0, (.62, .80, 1), mix(1.15, .2, ramp(.05, .5, T)), 9)
lamp(118, 66, 16, 2, (1, .90, .78), mix(3.2, .3, ramp(0, .35, T)), 5)
picture = bpy.data.images.new("room", 512, 256, float_buffer=True)
picture.pixels.foreach_set(room.ravel())
scene.world = bpy.data.worlds.new("room")
scene.world.use_nodes = True
tree = scene.world.node_tree
dome = tree.nodes.new("ShaderNodeTexEnvironment")
dome.image = picture
tree.links.new(dome.outputs[0], next(n for n in tree.nodes if n.type == "BACKGROUND").inputs[0])

render, cycles = scene.render, scene.cycles
render.engine = "CYCLES"
cycles.samples, cycles.use_denoising, cycles.transparent_max_bounces, cycles.max_bounces, cycles.sample_clamp_indirect = int(samples), True, 24, 6, 6
render.film_transparent, render.threads_mode, render.threads = True, "FIXED", int(threads)
render.resolution_x, render.resolution_y = int(width), round(int(width) * 9 / 16)
render.image_settings.file_format, render.image_settings.color_mode, render.filepath = "PNG", "RGBA", out
scene.view_settings.view_transform, scene.view_settings.exposure = "Khronos PBR Neutral", .15
bpy.ops.render.render(write_still=True)
