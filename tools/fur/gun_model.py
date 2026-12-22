"""Original heavy pistol for Abrams' hand: black and polished steel with a glowing blue core.

Source axes and inches: +X muzzle, +Z up. The grip, trigger and bore sit where the stock
revolver's do, so the hand pose and muzzle effects still line up. Needs `pip install bpy`.
Writes model_work/fur/work/gun.npz and gun_*.png.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

WORK = Path(__file__).resolve().parents[2] / "model_work/fur/work"
BLACK, STEEL, GRIP, GLOW = range(4)
BORE = 10.5
SIZE = 2048

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
mats = []
for name in ("black", "steel", "grip", "glow"):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    mats.append(m)
parts = []


def link(mesh, name, mat, bone="weapon"):
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    for m in mats:
        mesh.materials.append(m)
    mesh.polygons.foreach_set("material_index", [mat] * len(mesh.polygons))
    obj["bone"] = bone
    return obj


def prism(points, lo, hi, axis, name, mat, bone="weapon"):
    """Extrude a 2D outline. axis 'y': points are (x, z). axis 'x': points are (y, z)."""
    n = len(points)
    place = (lambda p, t: (p[0], t, p[1])) if axis == "y" else (lambda p, t: (t, p[0], p[1]))
    verts = [place(p, lo) for p in points] + [place(p, hi) for p in points]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    faces += [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    obj = link(mesh, name, mat, bone)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def tube(x0, x1, radius, name, mat, y=0.0, z=BORE, sides=32):
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    return prism([(y + radius * np.cos(t), z + radius * np.sin(t)) for t in a], x0, x1, "x", name, mat)


def apply(obj):
    bpy.context.view_layer.objects.active = obj
    for m in list(obj.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)


def cut(obj, *tools):
    for tool in tools:
        m = obj.modifiers.new("cut", "BOOLEAN")
        m.operation, m.object, m.solver = "DIFFERENCE", tool, "EXACT"
        apply(obj)
        bpy.data.objects.remove(tool)
    return obj


def bevel(obj, width, segments=2):
    m = obj.modifiers.new("bevel", "BEVEL")
    m.width, m.segments, m.limit_method, m.angle_limit = width, segments, "ANGLE", np.radians(28)
    m.harden_normals = False
    apply(obj)
    parts.append(obj)
    return obj


def box(x0, x1, y0, y1, z0, z1, name="tool", mat=BLACK):
    return prism([(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1, "y", name, mat)


def arc(cx, cz, rx, rz, a0, a1, n):
    t = np.radians(np.linspace(a0, a1, n))
    return [(cx + rx * np.cos(a), cz + rz * np.sin(a)) for a in t]


# heavy fixed barrel block: polished steel, deep shoulders, flat top
block = [(-1.75, 6.6), (-2.35, 7.3), (-2.45, 9.6), (-1.75, 12.1), (-1.15, 12.9), (1.15, 12.9), (1.75, 12.1), (2.45, 9.6), (2.35, 7.3), (1.75, 6.6)]
barrel = prism(block, 17.7, 33.9, "x", "barrel block", STEEL)
cut(barrel, prism([(33.0, 14), (35, 14), (35, 5), (33.7, 5)], -4, 4, "y", "t", STEEL))
cut(barrel, tube(29.5, 36, 1.12, "t", STEEL, sides=40))
for side in (-1, 1):                                            # long lightening flute
    lo, hi = sorted((side * 2.12, side * 4))
    cut(barrel, prism(arc(20.6, 8.35, .42, .42, 90, 270, 10) + arc(30.4, 8.35, .42, .42, -90, 90, 10), lo, hi, "y", "t", STEEL))
bevel(barrel, .17, 3)
crown = tube(32.2, 34.5, 1.50, "crown", BLACK, sides=48)
cut(crown, tube(31, 36, .92, "t", BLACK, sides=40))
bevel(crown, .16, 3)
parts.append(tube(30.6, 30.7, 1.0, "bore light", GLOW, sides=32))
for side in (-1, 1):                                            # hairline light in the flute
    lo, hi = sorted((side * 2.05, side * 2.18))
    parts.append(box(20.7, 30.3, lo, hi, 8.24, 8.46, "flute light", GLOW))

# slide: polished black, softened shoulders, fine rear serrations, ejection port
section = [(-2.3, 6.35), (-2.62, 6.9), (-2.62, 10.4), (-2.25, 11.9), (-1.35, 13.0), (1.35, 13.0), (2.25, 11.9), (2.62, 10.4), (2.62, 6.9), (2.3, 6.35)]
slide = prism(section, .9, 17.55, "x", "slide", BLACK)
cut(slide, prism([(-1, 14), (1.7, 14), (1.15, 5), (-1, 5)], -4, 4, "y", "t", BLACK))
for x in np.arange(2.5, 7.3, .52):
    for side in (-1, 1):
        lo, hi = sorted((side * 2.44, side * 3.4))
        cut(slide, prism([(x, 7.1), (x + .26, 7.1), (x + .85, 11.3), (x + .59, 11.3)], lo, hi, "y", "t", BLACK))
cut(slide, prism([(10.0, 10.5), (16.6, 10.5), (17.0, 11.0), (17.0, 14), (9.6, 14), (9.6, 11.0)], -4, .7, "y", "t", BLACK))
for side in (-1, 1):                                            # scalloped flat with a hairline light
    lo, hi = sorted((side * 2.50, side * 4))
    cut(slide, prism(arc(9.4, 8.15, .36, .36, 90, 270, 10) + arc(16.2, 8.15, .36, .36, -90, 90, 10), lo, hi, "y", "t", BLACK))
bevel(slide, .17, 3)
for side in (-1, 1):
    lo, hi = sorted((side * 2.42, side * 2.54))
    parts.append(box(9.5, 16.1, lo, hi, 8.05, 8.25, "slide light", GLOW))
bevel(tube(8.8, 17.6, 1.72, "chamber", STEEL, sides=40, z=10.9), .1)

# low combat sights
bevel(prism([(29.6, 12.8), (32.2, 12.8), (32.0, 13.9), (31.5, 14.0)], -.27, .27, "y", "front sight", BLACK), .07)
rear = prism([(2.4, 12.8), (5.2, 12.8), (4.1, 14.0), (2.7, 14.0)], -1.25, 1.25, "y", "rear sight", BLACK)
cut(rear, box(0, 9, -.33, .33, 13.35, 16, "t"))
bevel(rear, .1, 3)

# frame with an upswept tang and a rounded dust cover
frame = prism([(1.2, 6.4), (-1.6, 6.5), (-3.3, 6.15), (-3.6, 5.75), (-2.6, 5.2), (-1.2, 4.2), (1.0, 2.9), (5.4, 2.95), (13.9, 2.95),
               (15.2, 3.5), (17.2, 4.15), (29.6, 4.55), (30.7, 5.1), (30.9, 6.4)], -2.12, 2.12, "y", "frame", BLACK)
bevel(frame, .26, 3)
outer = [(3.2, 3.3)] + arc(8.9, .3, 5.6, 4.15, 185, 345, 22) + [(15.0, 3.6)]
inner = [(4.6, 3.6)] + arc(8.95, .45, 4.55, 3.25, 180, 350, 22) + [(13.6, 3.6)]
guard = prism(outer, -.9, .9, "y", "guard", BLACK)
cut(guard, prism(inner, -3, 3, "y", "t", BLACK))
bevel(guard, .2, 3)
trig = [(7.7, 3.3), (9.7, 3.3), (9.55, 2.0)] + arc(11.0, .3, 1.55, 1.9, 130, 220, 9) + [(9.6, -1.75), (9.0, -1.6)] + arc(10.9, .4, 2.35, 2.2, 215, 140, 9) + [(8.0, 2.3)]
bevel(prism(trig, -.42, .42, "y", "trigger", STEEL, "trigger"), .11, 2)

# grip: palm swell and finger relief along the stock revolver's rake
back = [(-1.5, 4.6), (-2.1, 3.0), (-3.5, .6), (-5.0, -2.0), (-6.4, -4.6), (-7.3, -6.7)]
front = [(-.1, -6.7), (.2, -5.6), (1.2, -3.9), (1.7, -2.4), (2.9, -.6), (3.9, 1.2), (5.0, 3.2)]
bevel(prism(back + front, -1.95, 1.95, "y", "grip core", BLACK), .42, 4)
panel = [(-1.35, 3.6), (-2.75, 1.0), (-4.3, -1.7), (-5.9, -4.6), (-6.45, -6.0), (-.75, -6.0), (-.45, -5.2), (.5, -3.7), (1.1, -2.2), (2.2, -.5), (3.2, 1.3), (3.9, 2.7), (.8, 2.7)]
for side in (-1, 1):
    lo, hi = sorted((side * 1.7, side * 2.72))
    p = prism(panel, lo, hi, "y", "panel", GRIP)
    for slope in (1, -1):                                       # crossed checkering
        for k in np.arange(-11, 9, 1.15):
            a, b = sorted((side * 2.60, side * 4))
            cut(p, prism([(-9, k - 4.0 * slope), (-9, k - 4.0 * slope + .2), (6, k + 4.0 * slope + .2), (6, k + 4.0 * slope)], a, b, "y", "t", GRIP))
    bevel(p, .16, 2)
    lo, hi = sorted((side * 2.6, side * 2.84))
    a = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    parts.append(prism([(-1.9 + .62 * np.cos(t), -1.6 + .62 * np.sin(t)) for t in a], lo, hi, "y", "medallion rim", STEEL))
    lo, hi = sorted((side * 2.7, side * 2.88))
    parts.append(prism([(-1.9 + .42 * np.cos(t), -1.6 + .42 * np.sin(t)) for t in a], lo, hi, "y", "medallion", GLOW))
bevel(prism([(.35, -6.6), (.65, -7.1), (.4, -7.7), (-7.9, -7.7), (-8.1, -7.2), (-7.4, -6.6)], -2.1, 2.1, "y", "magazine base", STEEL), .2, 3)

# controls
for side in (-1, 1):
    lo, hi = sorted((side * 2.0, side * 2.85))
    bevel(prism(arc(1.6, 5.6, .55, .55, 90, 270, 10) + [(4.6, 5.15), (5.0, 5.4), (4.7, 5.8)], lo, hi, "y", "safety", STEEL), .1)
bevel(prism(arc(9.0, 5.5, .4, .4, 90, 270, 8) + [(13.6, 5.1), (14.3, 5.5), (13.4, 5.95)], 2.0, 2.65, "y", "slide stop", STEEL), .09)
ham = prism([(.4, 6.5), (1.5, 6.9), (1.2, 8.6)] + arc(-.2, 9.75, .85, .85, -10, 200, 12) + [(-.4, 8.2)], -.5, .5, "y", "hammer", STEEL)
cut(ham, prism(arc(-.2, 9.75, .38, .38, 0, 345, 14), -2, 2, "y", "t", STEEL))
bevel(ham, .08)

# join, unwrap, bake
bones = ["weapon", "trigger"]
for o in parts:
    g = o.vertex_groups.new(name=o["bone"])
    g.add(range(len(o.data.vertices)), 1.0, "REPLACE")
bpy.ops.object.select_all(action="DESELECT")
for o in parts:
    o.select_set(True)
bpy.context.view_layer.objects.active = parts[0]
bpy.ops.object.join()
gun = bpy.context.object
m = gun.modifiers.new("tri", "TRIANGULATE")
m.keep_custom_normals = True
apply(gun)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.remove_doubles(threshold=.004)
bpy.ops.mesh.dissolve_degenerate(threshold=.004)
bpy.ops.mesh.quads_convert_to_tris()
bpy.ops.object.mode_set(mode="OBJECT")
for p in gun.data.polygons:
    p.use_smooth = True
gun.data.set_sharp_from_angle(angle=np.radians(38))
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=np.radians(60), island_margin=.004, area_weight=0.0, correct_aspect=True)
bpy.ops.object.mode_set(mode="OBJECT")

scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.render.bake.margin = 8
image = bpy.data.images.new("bake", SIZE // 2, SIZE // 2, float_buffer=True)


def bake(kind, samples, build):
    for mat in mats:
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emit = nt.nodes.new("ShaderNodeEmission")
        nt.links.new(emit.outputs[0], out.inputs[0])
        nt.links.new(build(nt), emit.inputs[0])
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = image
        nt.nodes.active = t
    scene.cycles.samples = samples
    bpy.ops.object.bake(type="EMIT")
    px = np.empty(len(image.pixels), "f4")
    image.pixels.foreach_get(px)
    return px.reshape(SIZE // 2, SIZE // 2, 4)[::-1, :, :3].copy()


def occlusion(nt):
    n = nt.nodes.new("ShaderNodeAmbientOcclusion")
    n.inputs["Distance"].default_value = 3.0
    n.samples = 8
    return n.outputs["AO"]


def edges(nt):
    b = nt.nodes.new("ShaderNodeBevel")
    b.samples = 6
    b.inputs["Radius"].default_value = .22
    g = nt.nodes.new("ShaderNodeNewGeometry")
    d = nt.nodes.new("ShaderNodeVectorMath")
    d.operation = "DOT_PRODUCT"
    nt.links.new(b.outputs[0], d.inputs[0])
    nt.links.new(g.outputs["Normal"], d.inputs[1])
    return d.outputs["Value"]


def material_id(nt):
    n = nt.nodes.new("ShaderNodeRGB")
    k = [x.node_tree for x in mats].index(nt)
    n.outputs[0].default_value = (k / 4, 0, 0, 1)
    return n.outputs[0]


np.savez(WORK / "gun_bake.npz", ao=bake("ao", 12, occlusion)[..., 0], edge=bake("edge", 12, edges)[..., 0],
         ident=bake("id", 1, material_id)[..., 0])


def export(path):
    mesh = gun.data
    loops = len(mesh.loops)
    vi = np.empty(loops, "i4"); mesh.loops.foreach_get("vertex_index", vi)
    uv = np.empty(loops * 2, "f4"); mesh.uv_layers.active.data.foreach_get("uv", uv); uv = uv.reshape(-1, 2)
    nrm = np.empty(loops * 3, "f4"); mesh.corner_normals.foreach_get("vector", nrm); nrm = nrm.reshape(-1, 3)
    pos = np.empty(len(mesh.vertices) * 3, "f4"); mesh.vertices.foreach_get("co", pos); pos = pos.reshape(-1, 3)
    names = [g.name for g in gun.vertex_groups]
    bone = np.array([bones.index(names[max(v.groups, key=lambda g: g.weight).group]) for v in mesh.vertices])
    # drop slivers and faces the decimator turned over, and repair any missing normal
    f = np.arange(loops).reshape(-1, 3)
    c = np.cross(pos[vi[f[:, 1]]] - pos[vi[f[:, 0]]], pos[vi[f[:, 2]]] - pos[vi[f[:, 0]]])
    size = np.linalg.norm(c, axis=1)
    face = c / np.maximum(size, 1e-12)[:, None]
    weak = (nrm * face.repeat(3, 0)).sum(1) < .15
    nrm[weak] = face.repeat(3, 0)[weak]
    keep = (size > 1e-6).repeat(3)
    vi, uv, nrm = vi[keep], uv[keep], nrm[keep]
    key = np.c_[vi, uv.round(5), nrm.round(3)]
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.reshape(-1, 3)
    np.savez(path, P=pos[vi[first]], N=nrm[first], U=np.c_[uv[first, 0], 1 - uv[first, 1]],
             B=bone[vi[first]], F=inverse, bones=np.array(bones))
    print("GUN", path.name, "verts", len(first), "tris", len(inverse), pos.min(0).round(1), pos.max(0).round(1))


export(WORK / "gun.npz")
m = gun.modifiers.new("far", "DECIMATE")
m.ratio, m.use_collapse_triangulate = .22, True
apply(gun)
export(WORK / "gun_far.npz")
