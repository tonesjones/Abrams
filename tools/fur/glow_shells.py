"""Closed shells that hug the pistol and the horns, for the layered blue glow (needs bpy).

Writes model_work/fur/work/shells.npz. Run after fit.py and gun_model.py.
"""
from pathlib import Path

import bpy
import numpy as np

WORK = Path(__file__).resolve().parents[2] / "model_work/fur/work"
IN = 0.0254
LAYERS = {"rim": .28, "arcs": .40, "smoke": 1.5}       # inches off the surface


def shell(points, faces, voxel, offset, target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("m")
    mesh.from_pydata(points.tolist(), [], faces.tolist())
    obj = bpy.data.objects.new("m", mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj

    def step(kind, **settings):
        m = obj.modifiers.new(kind, kind)
        for k, v in settings.items():
            setattr(m, k, v)
        bpy.ops.object.modifier_apply(modifier=m.name)

    step("REMESH", mode="VOXEL", voxel_size=voxel)
    step("DISPLACE", strength=offset, mid_level=0.0)
    step("REMESH", mode="VOXEL", voxel_size=max(voxel, offset * .55))
    step("SMOOTH", factor=.5, iterations=4 if offset < 1 else 14)
    step("TRIANGULATE")
    count = len(obj.data.polygons)
    if count > target:
        step("DECIMATE", ratio=target / count)
    me = obj.data
    p = np.array([v.co[:] for v in me.vertices])
    f = np.array([q.vertices[:] for q in me.polygons])
    n = np.array([v.normal[:] for v in me.vertices])
    return p, f, n


def grow(points, faces, offset):
    """Offset an open surface along its own smooth normals (the horns have no base)."""
    _, first, weld = np.unique(points.round(3), axis=0, return_index=True, return_inverse=True)
    p, f = points[first], weld.reshape(-1)[faces]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]

    def normals():
        n = np.zeros_like(p)
        c = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
        for k in range(3):
            np.add.at(n, f[:, k], c)
        return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)

    for _ in range(4):
        p = p + normals() * offset / 4
    return p, f, normals()


def wrap(p, f, n, origin, axis, side, tile, turns):
    """Cylinder mapping that tiles; triangles across the seam get their own corners."""
    axis = axis / np.linalg.norm(axis)
    a = side - axis * (side @ axis)
    a /= np.linalg.norm(a)
    b = np.cross(axis, a)
    q = p - origin
    u, v = q @ axis / tile, np.arctan2(q @ b, q @ a) / (2 * np.pi)
    corner = v[f]
    high = (corner.max(1) - corner.min(1)) > .5
    corner[high] += (corner[high] < 0)
    keys = np.c_[f.reshape(-1), (corner.reshape(-1) - v[f.reshape(-1)] > .5)]
    keys, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    vert = keys[:, 0].astype(int)
    uv = np.c_[u[vert], corner.reshape(-1)[first] * turns]
    uv -= np.floor(uv.min(0))
    return p[vert], n[vert], uv, inverse.reshape(-1, 3)


out = {}
gun = np.load(WORK / "gun.npz")
for name, offset in LAYERS.items():
    p, f, n = shell(gun["P"], gun["F"], .34, offset, 5200 if name != "smoke" else 2200)
    p, n, uv, f = wrap(p, f, n, np.array([0, 0, 8.0]), np.array([1.0, 0, 0]), np.array([0, 0, 1.0]), 44.0, 1)
    out |= {f"gun_{name}_{k}": v for k, v in zip("PNUF", (p, n, uv, f))}

fit, raw = np.load(WORK / "fit.npz"), np.load(WORK / "k.npz")
horn_part = [str(x) for x in fit["parts"]].index("24_body horns_0.4_0_0")
source, fitted, faces = raw[f"m{horn_part}P"], fit[f"m{horn_part}P"], fit[f"m{horn_part}F"]
for name, offset in LAYERS.items():
    parts = []
    for sign in (1, -1):
        keep = (source[:, 2] > 2.1) & (source[:, 0] * sign > .08)
        f = faces[keep[faces].all(1)]
        used, f = np.unique(f, return_inverse=True)
        p = fitted[used] / IN                          # work in inches like the gun
        p, f, n = grow(p, f.reshape(-1, 3), offset * .72)
        axis = np.array([.55 * sign, 0, 1.0])
        parts.append(wrap(p, f, n, p.mean(0), axis, np.array([0, -1.0, 0]), 10.0, 1))
    shift = len(parts[0][0])
    out[f"horn_{name}_P"] = np.r_[parts[0][0], parts[1][0]] * IN
    out[f"horn_{name}_N"] = np.r_[parts[0][1], parts[1][1]]
    out[f"horn_{name}_U"] = np.r_[parts[0][2], parts[1][2]]
    out[f"horn_{name}_F"] = np.r_[parts[0][3], parts[1][3] + shift]
np.savez(WORK / "shells.npz", **out)
for k in out:
    if k.endswith("_F"):
        q = out[k[:-1] + "P"]
        print("SHELL", k[:-2], "tris", len(out[k]), "uv", out[k[:-1] + "U"].max(0).round(2), q.min(0).round(2), q.max(0).round(2))
