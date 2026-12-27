"""Review a finished VPK the same way every time: a contact sheet to look at and a scorecard of numbers.

    python tools/fur/review.py sheet out.png [--vpk A.vpk] [--compare B.vpk]
    python tools/fur/review.py score out.json [--vpk A.vpk] [--compare B.vpk]

With --compare, B's tiles sit under A's, and the table shows B minus A. Lighting is preview.py's `game`, a fit
and not a copy of Deadlock's. Seeds are fixed, so the same package always gives the same numbers.
Units are inches in Abrams' own space.
"""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import numpy as np
sys.path[:] = [x for x in sys.path if "bpy" not in x]   # in studio.seen's helper processes these hide the real module
import bpy  # noqa: F401  (brings mathutils)
from mathutils.bvhtree import BVHTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

import build_skin as B
import preview
import studio
from clips import Abrams
from refine import Skin, body_part, carry, join, unit

CLIPS = {"idle": ("primary_stand_idle", .3), "run": ("primary_run_n", .3), "charge": ("ability_charge", .5),
         "leap": ("ability_leap_smash", .5), "reload": ("reload_round", .5), "melee": ("melee_quick_1", .4)}
# name: bones aimed at, degrees (0 his front, 90 his left), distance, height above the bones, camera elevation,
# then for close-ups: the bone the camera turns with, so every clip shows the same side, and how far in front of
# the aim point things are cut away
VIEWS = {"player's view": (("neck_0",), 205, 170, 0, 17), "back of head": (("head",), 180, 90, 4, 10, "head", 30),
         "front": (("pelvis",), 0, 260, 12, 4), "face": (("head",), 12, 100, 0, -3, "head", 30),
         "right hand": (("hand_R", "finger_middle_1_R"), 265, 80, 0, 18, "hand_R", 14),
         "left hand": (("hand_L", "finger_middle_1_L"), 55, 80, 0, 10, "hand_L", 14),
         "feet": (("ankle_L", "ankle_R", "ball_L", "ball_R"), 25, 125, 0, 24, "pelvis", 40),
         "tail": (("tail_2", "tail_6"), 145, 190, 0, 8, "pelvis", 90),
         "25 m, lod2": (("pelvis",), 25, 984, 12, 10)}
TILE = 400
FOCAL = 960                       # pixels; a 1080p screen 90 degrees wide, so the far tile is true to size
LEVELS = "", "lod1", "lod2", "lod3"
DENSITY = 1.0                     # skin samples per square inch
STRETCH = 1.5
SUNK = .25                        # inches under the skin before a fur point counts
OVERLAP_TIMES = 0, .25, .5, .75, 1
# a bone belongs to the region of itself or its nearest ancestor that starts like this
REGIONS = {"head": "head", "neck": "neck", "hand": "hand_", "arm": "arm_", "foot": "ankle", "leg": "leg_",
           "tail": "tail_", "torso": ("spine", "pelvis", "clavicle")}


# ---- sheet ----

def sheet(out, paths):
    from PIL import Image, ImageDraw, ImageFont
    body, fill = Abrams(), preview.raster_passes()
    canvas = Image.new("RGB", (TILE * len(VIEWS), TILE * len(CLIPS) * len(paths)))
    draw, font = ImageDraw.Draw(canvas), ImageFont.load_default(18)
    for k, (letter, path) in enumerate(zip("AB", paths)):
        files = B.read_vpk(path)
        close, far = preview.scene(files), preview.scene(files, "lod2")
        for row, (name, (clip, time)) in enumerate(CLIPS.items()):
            world = body.pose(clip, time)
            move = world @ np.linalg.inv(body.bind)
            top = TILE * (row * len(paths) + k)
            for column, (view, (bones, degrees, distance, raise_, elevation, *close_up)) in enumerate(VIEWS.items()):
                aim = [body.names.index(b) for b in bones]
                shown, near = move, 2.0
                if close_up:                       # undo the bone's own motion, so the camera rides on it
                    shown = np.linalg.inv(move[body.names.index(close_up[0])]) @ move
                    near = distance - close_up[1]
                target = np.mean([(shown[i] @ body.bind[i])[:3, 3] for i in aim], 0) + [0, 0, raise_]
                parts, materials = far if "lod2" in view else close
                tile = preview.render(parts, materials, shown, target, degrees, distance, TILE, TILE,
                                      FOCAL if "lod2" in view else FOCAL * 1.15, elevation, fill, near)
                canvas.paste(tile, (TILE * column, top))
                label = f"{letter}  {name}: {view}" if len(paths) > 1 else f"{name}: {view}"
                draw.text((TILE * column + 8, top + 6), label, fill="white", font=font, stroke_width=2,
                          stroke_fill="black")
    canvas.save(out)
    for letter, path in zip("AB", paths):
        print(letter, path)


# ---- score ----

def packed(parts, wanted):
    """The meshes that pass, joined into [position, normal, bones, weights, uv, faces]."""
    return join([[p, n, b, w, uv, f] for name, material, p, n, uv, b, w, f in parts
                 if wanted(name, material.rpartition("/")[2])])


def regions(body):
    """The region of every bone."""
    out = []
    for i in range(len(body.names)):
        while i >= 0:
            found = next((r for r, start in REGIONS.items() if body.names[i].startswith(start)), None)
            if found:
                break
            i = body.parents[i]
        out.append(found or "torso")
    return np.array(out)


def visible(skin, coat, body, moves):
    """Share of the body's skin that studio.seen can see, per region and pose."""
    on = body_part(skin)
    at, up, own = studio.points(skin, on, DENSITY, np.random.default_rng(7))
    where = regions(body)
    region = where[np.argmax(np.stack([own[:, where == r].sum(1) for r in where], 1), 1)]
    front = (region == "head") & (at[:, 0] > 3)
    region = np.where(front, "face", region)
    region = np.where((region == "foot") & ((up[:, 2] < -.45) | (at[:, 2] < .35)), "sole", region)     # as studio.fill
    # studio.seen wants tufts of nine points; give it the fur as part of the surface instead
    both = SimpleNamespace(p=np.r_[skin.p, coat.p], w=np.r_[skin.w, coat.w],
                           faces=np.r_[skin.faces, coat.faces + len(skin.p)])
    none = SimpleNamespace(p=np.zeros((0, 9, 3)), f=np.zeros((0, 1, 3), int), w=np.zeros((0, len(body.names))))
    out = {}
    for pose, move in moves.items():
        show = studio.seen(at, up, own, none, both, [move])
        for r in ["all", "face", *REGIONS, "sole"]:
            on = np.ones(len(at), bool) if r == "all" else region == r
            if on.any():
                out[f"skin showing %  {r:6} {pose}"] = round(100 * float(show[on].mean()), 2)
    return out


def tufts(coat, moves):
    """Tufts that stretch or fold when posed. A tuft is a connected piece of the fur meshes."""
    f, count = coat.faces, len(coat.p)
    label = connected_components(coo_matrix((np.ones(len(f) * 2), (np.r_[f[:, 0], f[:, 1]], np.r_[f[:, 1], f[:, 2]])),
                                            (count, count)))[1]
    tuft = label[f[:, 0]]

    def shape(p, n):
        edges = np.linalg.norm(p[f] - p[f[:, [1, 2, 0]]], axis=2)
        face = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
        return edges, (face * n[f].mean(1)).sum(1)
    rest, facing = shape(coat.p, coat.n)
    out = {"tufts": int(len(np.unique(tuft)))}
    for pose, move in moves.items():
        m = np.einsum("vk,kij->vij", coat.w, move)
        edges, now = shape(carry(coat.p, coat.w, move), np.einsum("vij,vj->vi", m[:, :3, :3], coat.n))
        stretched = ((edges > STRETCH * rest) & (rest > .05)).any(1)
        out[f"tufts stretched over {STRETCH}x  {pose}"] = int(len(np.unique(tuft[stretched])))
        out[f"tufts folded  {pose}"] = int(len(np.unique(tuft[(facing > 1e-6) & (now < -1e-6)])))
    return out


def sunk(skin, coat, moves):
    """Fur points that end up under the skin of the body."""
    on = body_part(skin)
    faces = skin.faces[on[skin.faces].all(1)]
    face = np.cross(skin.p[faces[:, 1]] - skin.p[faces[:, 0]], skin.p[faces[:, 2]] - skin.p[faces[:, 0]])
    inward = (face * skin.n[faces].sum(1)).sum(1) < 0
    faces = np.where(inward[:, None], faces[:, ::-1], faces)
    out = {}
    for pose, move in {"bind": np.tile(np.eye(4), (skin.w.shape[1], 1, 1)), **moves}.items():
        tree = BVHTree.FromPolygons(carry(skin.p, skin.w, move).tolist(), faces.tolist(), all_triangles=True)
        count = 0
        for q in carry(coat.p, coat.w, move).tolist():
            at, normal, _, distance = tree.find_nearest(q, 3.0)
            if at is not None and distance > SUNK:
                count += (q[0] - at[0]) * normal[0] + (q[1] - at[1]) * normal[1] + (q[2] - at[2]) * normal[2] < 0
        out[f"fur points sunk  {pose}"] = int(count)
    return out


def overlaps(parts, skin, body):
    """Triangles of the book crossing the head, and of the pistol crossing the body (hands left out)."""
    where = regions(body)
    close = [x for x in parts if "glow_" not in x[1]]
    book = packed(close, lambda name, m: name.startswith("book"))
    gun = packed(close, lambda name, m: name.startswith("gun"))
    face = packed(close, lambda name, m: m.startswith("sully_fur_detail"))

    def solid(mesh, keep):
        """[points, weights, faces] of the triangles whose first corner's strongest bone passes."""
        p, bones, weights, faces = mesh[0], mesh[2], mesh[3], mesh[5]
        w = np.zeros((len(p), len(body.names)))
        np.add.at(w, (np.arange(len(p))[:, None], bones), weights)
        return p, w, faces[keep(where[w.argmax(1)])[faces[:, 0]]]
    every_bone = np.tile(np.arange(len(body.names)), (len(skin.p), 1))
    hide = [skin.p, None, every_bone, skin.w, None, skin.faces]                  # the skin, weights already per bone
    head = [solid(hide, lambda r: r == "head"), solid(face, lambda r: r == "head")]
    trunk = [solid(hide, lambda r: r != "hand")]
    every = lambda r: np.ones(len(r), bool)

    def crossing(thing, others, move):
        p, w, f = thing
        tree = BVHTree.FromPolygons(carry(p, w, move).tolist(), f.tolist(), all_triangles=True)
        hit = set()
        for q, v, g in others:
            hit.update(i for i, _ in tree.overlap(BVHTree.FromPolygons(carry(q, v, move).tolist(), g.tolist(),
                                                                       all_triangles=True)))
        return len(hit)
    book, gun = solid(book, every), solid(gun, every)
    out = {}
    for pose, (clip, _) in CLIPS.items():
        moves = [body.pose(clip, t) @ np.linalg.inv(body.bind) for t in OVERLAP_TIMES]
        out[f"book into head, triangles  {pose}"] = max(crossing(book, head, m) for m in moves)
        out[f"pistol into body, triangles  {pose}"] = max(crossing(gun, trunk, m) for m in moves)
    return out


def scores(path):
    files, body = B.read_vpk(path), Abrams()
    parts = list(preview.meshes(files))
    out = {}
    for level in LEVELS:
        name = level or "lod0"
        mine = [x for x in parts if (x[0].endswith("_" + level) if level else "lod" not in x[0])]
        out[f"triangles {name}  total"] = int(sum(len(x[7]) for x in mine))
        for material in sorted({x[1] for x in mine}):
            short = material.rpartition("/")[2].removesuffix(".vmat")
            out[f"triangles {name}  {short}"] = int(sum(len(x[7]) for x in mine if x[1] == material))

    close = [x for x in parts if "lod" not in x[0]]
    mesh = packed(close, lambda name, m: m.startswith("sully_fur_skin"))
    skin = Skin(*mesh[:4], mesh[5], len(body.names))
    mesh = packed(close, lambda name, m: m.startswith("sully_fur_fur"))
    coat = Skin(*mesh[:4], mesh[5], len(body.names))
    moves = {pose: body.pose(*clip) @ np.linalg.inv(body.bind) for pose, clip in CLIPS.items()}
    out.update(visible(skin, coat, body, moves))
    out.update(tufts(coat, moves))
    out.update(sunk(skin, coat, moves))
    out.update(overlaps(close, skin, body))
    sizes = {n: len(load()) for n, load in files.items() if n.endswith(".vtex_c")}
    out["texture bytes  model"] = sum(v for n, v in sizes.items() if n.startswith("models/"))
    out["texture bytes  total"] = sum(sizes.values())
    return out


def score(out, paths):
    results = [scores(path) for path in paths]
    keys = list(dict.fromkeys(k for r in results for k in r))
    keys.sort(key=lambda k: list(results[0]).index(k) if k in results[0] else len(results[0]))
    wide = max(map(len, keys))
    print(f"{'':{wide}}  " + "".join(f"{x:>12}" for x in ("A", "B", "B - A")[:3 if len(paths) > 1 else 1]))
    for k in keys:
        values = [r.get(k) for r in results]
        if len(values) > 1:
            values.append(None if None in values else round(values[1] - values[0], 2))
        print(f"{k:{wide}}  " + "".join(f"{'-' if v is None else v:>12}" for v in values))
    for letter, path in zip("AB", paths):
        print(letter, path)
    report = {letter: {"vpk": str(path), "scores": r} for letter, path, r in zip("AB", paths, results)}
    if len(paths) > 1:
        a, b = results
        report["B minus A"] = {k: round(b[k] - a[k], 2) for k in keys if k in a and k in b}
    Path(out).write_text(json.dumps(report, indent=1) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("sheet", "score"))
    parser.add_argument("out")
    parser.add_argument("--vpk", type=Path, default=preview.VPK)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    paths = [args.vpk] + ([args.compare] if args.compare else [])
    {"sheet": sheet, "score": score}[args.command](args.out, paths)


if __name__ == "__main__":
    main()
