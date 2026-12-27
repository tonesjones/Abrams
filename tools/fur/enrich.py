"""Step 7: natural clumps on the back and shoulders, soft shadows and colour variation. Needs `pip install bpy`.

    python tools/fur/enrich.py            # model_work/fur -> model_work/v2
    python tools/fur/enrich.py --draft    # the same without baked shadows, to judge the shape sooner
    python tools/fur/enrich.py --dress    # only the shadows, colours and textures, on the last coat it grew
    python tools/build_skin.py --skin v2

Reads the finished fur skin and never changes it, so it can be run again after changing a setting.
Units are inches in Abrams' own space: x forward, y left, z up.

Shadows: Blender measures how open every vertex is in several poses. All tufts share 64 colour tiles, so
a tuft cannot have its own spot on a texture. Instead each tile is a ramp from dark to light, and
the tuft's texture coordinates choose which part of the ramp its root and tip use.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import build_skin as B
import numpy as np
from clips import Abrams
from finish import RAISED, cover_raised_arms
from polish import DIR, SIZE, to_linear, to_srgb
from refine import (CARD, CARD_FACES, POSES, Skin, bare_spots, body_part, carry, join, orient, saved_meshes,
                    unit)
from scipy.spatial import cKDTree

SOURCE, OUT = ROOT / "model_work/fur", ROOT / "model_work/v2"
WORK = ROOT / "model_work/fur/work/coat.npz"
# clumps
SPACING = .76                    # inches between strand roots; sets the triangle count
ARM_SPACING = 1.18               # the same for the second layer on the upper arms, which fills the gaps between clumps
LENGTH, WIDTH = (4.4, 7.2), (.95, 1.45)
CLUMP, CLUMP_SIZE = .50, 3.0     # how far tips pull together, and how wide a clump is in inches
LIFT = 1.0, 1.7                  # inches the middle of a strand stands off the skin
STEPS = 9
OVERLAP = 3.0                    # inches the new strands reach over the old coat, to hide the square root ends there
# the nape and the crown: short, narrow strands that end in a point. Wide ones look like tiles there
NAPE = dict(spacing=.48, length=(6.6, 9.4), width=(.44, .70), lift=(.70, 1.15), tip=.16)
CROWN = dict(spacing=.36, length=(4.6, 6.8), width=(.42, .66), lift=(.22, .48), tip=.14)
HORNS, COLLAR = np.array([5.0, 7.0]), (2.7, 5.5)     # where they stand (x, y), and the reach over which fur shrinks towards them
STRAY = .55                      # cosine: a tuft that points further from its neighbours than this is laid down again
# a few longer strands break up the outline
FLYAWAY = dict(spacing=3.2, length=(6.5, 9.0), width=(.35, .60), lift=(1.5, 2.3), tip=.10)
# cloth bones, how far from them fur follows (inches), and the largest share. tie_1 on down hang almost free
SWAY = ((("tie_1", "tie_2", "tie_end"), 9.0, .16), (("tail_4", "tail_5"), 14.0, .45))
# shadows
SHADE_POSES = ("primary_stand_idle", 0), ("primary_run_n", .3), ("primary_run_n", .7), ("ui_pose", 0)
REACH, SAMPLES = 16.0, 48        # inches a surface can cast its shadow
FORM, LOCAL = .50, .20           # strength of the shadow of whole limbs, and of tufts on each other
LOW, HIGH = .14, 1.45            # brightness at the two ends of a tile
ROOT_LEVEL = .62                 # brightness of a tuft's root
SKIN = .74, .34                  # brightness of the skin under the fur: the least, and what openness adds. Gaps show it
PAW = np.array([.85, .55, .58])  # colour of the bare skin on hands and feet, against the old one
# colour
PATCHY, TUFTY = .025, .05         # brightness variation over about a hand's width, and from tuft to tuft
SOFT = 2.2                       # inches over which a purple spot fades into the coat


def region(root, weight, names, over=0):
    """How much of each point lies on the upper back, shoulders and nape, where the old tufts look like shingles.
    `over` widens it by that many inches towards the belly."""
    on = [i for i, x in enumerate(names) if x.startswith(("spine", "clavicle", "scapula", "neck", "arm_upper"))]
    w = weight[:, on].sum(1)
    x, y, z = root.T
    near = np.hypot(x - HORNS[0], np.abs(y) - HORNS[1])
    behind = ((x < 2.5) & (z < 110.5) & (near > 4.2)) | ((z > 104) & (x < 6.5) & (near > COLLAR[0]))   # up to the brow
    w = w + weight[:, names.index("head")] * behind
    front = (x > 3.5 + over) & (z < 90) & (np.abs(y) < 17 - over)             # the long belly fur is good as it is
    return (w > .55) & (z > 63 - over) & ~front


class Coat:
    def __init__(self, mesh, count):
        p, n, b, w, uv, f = mesh
        self.p, self.n, self.uv = p.reshape(-1, 9, 3), n.reshape(-1, 9, 3), uv.reshape(-1, 9, 2)
        self.f = f.reshape(-1, 7, 3) - np.arange(len(self.p))[:, None, None] * 9
        self.w = np.zeros((len(self.p), count))
        np.add.at(self.w, (np.arange(len(self.p))[:, None], b.reshape(-1, 9, 4)[:, 0]), w.reshape(-1, 9, 4)[:, 0])

    root = property(lambda self: self.p[:, :2].mean(1))
    tip = property(lambda self: self.p[:, 6:].mean(1))

    def mesh(self):
        top = np.argsort(-self.w, 1, kind="stable")[:, :4]
        w = np.take_along_axis(self.w, top, 1)
        w /= w.sum(1, keepdims=True)
        f = self.f + np.arange(len(self.p))[:, None, None] * 9
        return [self.p.reshape(-1, 3), self.n.reshape(-1, 3), np.repeat(top, 9, 0), np.repeat(w, 9, 0),
                self.uv.reshape(-1, 2), f.reshape(-1, 3)]


def scatter(surface, ok, spacing, rng):
    """Evenly spread points on the skin triangles whose corners are all `ok`: position, normal, weights."""
    f = surface.faces[ok[surface.faces].all(1)]
    a, b, c = (surface.p[f[:, i]] for i in range(3))
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    k = rng.choice(len(f), int(area.sum() * 14 / spacing ** 2), p=area / area.sum())
    u, v = rng.random((2, len(k), 1))
    flip = u + v > 1
    u, v = np.where(flip, 1 - u, u), np.where(flip, 1 - v, v)
    mix = lambda x: x[f[k, 0]] * (1 - u - v) + x[f[k, 1]] * u + x[f[k, 2]] * v
    p, chosen = mix(surface.p), np.ones(len(k), bool)
    near = cKDTree(p).query_ball_point(p, spacing)
    for i in range(len(p)):
        if chosen[i]:
            chosen[near[i]] = False
            chosen[i] = True
    return p[chosen], unit(mix(surface.n))[chosen], mix(surface.w)[chosen]


class Ground:
    """The fur-bearing skin, looked up without jumping to another limb."""

    def __init__(self, surface):
        self.s, self.body = surface, np.flatnonzero(body_part(surface))
        self.tree = cKDTree(surface.p[self.body])

    def __call__(self, q, own):
        d, i = self.tree.query(q, k=24, workers=-1)
        i = self.body[i]
        w = np.exp(-(d - d.min(1, keepdims=True)) / .5) * (np.abs(self.s.w[i] - own[:, None]).sum(2) < 1.0) + 1e-9
        w /= w.sum(1, keepdims=True)
        n = unit((self.s.n[i] * w[..., None]).sum(1))
        height = ((q - (self.s.p[i] * w[..., None]).sum(1)) * n).sum(1, keepdims=True)
        return q - n * height, n, (self.s.w[i] * w[..., None]).sum(1)


def comb(curves):
    """Blender's own hair nodes: pull neighbouring strands into clumps, then loosen them a little."""
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    library = Path(bpy.utils.system_resource("DATAFILES")) / "assets/nodes/procedural_hair_node_assets.blend"
    wanted = ["Clump Hair Curves", "Hair Curves Noise"]
    with bpy.data.libraries.load(str(library)) as (_, to):
        to.node_groups = list(wanted)
    data = bpy.data.hair_curves.new("coat")
    data.add_curves([curves.shape[1]] * len(curves))
    data.attributes["position"].data.foreach_set("vector", curves.reshape(-1).astype("f4"))
    o = bpy.data.objects.new("coat", data)
    bpy.context.scene.collection.objects.link(o)
    for name, settings in zip(wanted, (
            {"Factor": CLUMP, "Shape": .35, "Tip Spread": .25, "Guide Distance": CLUMP_SIZE,
             "Existing Guide Map": False, "Preserve Length": True, "Seed": 3},
            {"Factor": 1.0, "Distance": .35, "Shape": .5, "Scale": .25, "Scale along Curve": .4,
             "Offset per Curve": .35, "Seed": 5, "Preserve Length": True})):
        group = bpy.data.node_groups[name]
        m = o.modifiers.new(name, "NODES")
        m.node_group = group
        ids = {i.name: i.identifier for i in group.interface.items_tree
               if i.item_type == "SOCKET" and i.in_out == "INPUT"}
        for key, value in settings.items():
            getattr(m.properties.inputs, ids[key]).value = value
    o.update_tag()
    done = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    out = np.zeros(curves.size, "f4")
    done.attributes["position"].data.foreach_get("vector", out)
    out = out.reshape(curves.shape).astype(float)
    print(f"  Blender's hair nodes moved the tips {np.linalg.norm(out[:, -1] - curves[:, -1], axis=1).mean():.2f} "
          f"inches on average")
    return out


def restyle(coat, surface, names, rng, moves):
    """Replace the wide, flat tufts on the back and shoulders with narrower strands in clumps."""
    old = region(coat.root, coat.w, names)
    ok = body_part(surface) & region(surface.p, surface.w, names, OVERLAP)
    head = surface.w[:, names.index("head")]
    folds = surface.w[:, names.index("neck_0")] + head > .5
    crown = folds & (head > .5) & (surface.p[:, 2] > 106)
    main = strands(coat, surface, names, rng, moves, *scatter(surface, ok & ~folds, SPACING, rng))
    layers = [main]

    def layer(name, where, seed, shrink=None, **look):
        """One more set of strands, combed on its own, so that its clumps fall across the gaps of the others."""
        extra = np.random.default_rng(seed)
        q, n, w = scatter(surface, where, look.pop("spacing"), extra)
        layers.append(strands(coat, surface, names, extra, moves, q, n, w, scale=shrink(q) if shrink else 1, **look))
        print(f"  {name}: {len(q)} strands")
    arms = surface.w[:, [i for i, x in enumerate(names) if x.startswith("arm_upper")]].sum(1) > .5
    layer("upper arms", ok & arms, 47, spacing=ARM_SPACING)
    layer("nape", ok & folds & ~crown, 61, **NAPE)
    # towards the horns the strands get short and flat, or they pile up into a shelf
    layer("crown", ok & crown, 67, lambda q: np.interp(np.hypot(q[:, 0] - HORNS[0], np.abs(q[:, 1]) - HORNS[1]), COLLAR,
                                                       (.45, 1)), **CROWN)
    edge = arms | (surface.w[:, [i for i, x in enumerate(names) if x.startswith(("clavicle", "scapula", "elbow"))]].sum(1) > .5)
    layer("flyaways", ok & edge, 71, **FLYAWAY)
    p, n, w, faces = (np.concatenate(a) for a in zip(*layers))
    keep = np.flatnonzero(~old)
    source = cKDTree(coat.root[old]).query(p[:, :6].mean(1), k=1)[1]
    print(f"  replaced {old.sum()} tufts with {len(p)} combed strands; the coat goes from {len(old)} to "
          f"{len(keep) + len(p)}")
    parent = np.r_[keep, np.flatnonzero(old)[source]]
    coat.p, coat.n, coat.f = np.r_[coat.p[keep], p], np.r_[coat.n[keep], n], np.r_[coat.f[keep], faces]
    coat.w, coat.uv = np.r_[coat.w[keep], w], coat.uv[parent]


def strands(coat, surface, names, rng, moves, q, n, w, length=LENGTH, width=WIDTH, lift=LIFT, combed=True, back=0, foot=.15, tip=.45, scale=1):
    """Strands rooted at `q`: position, normal, weights, faces. `coat` gives the direction to comb in.
    `back` moves the roots against the fur by that share of their length, so that the strands cover `q`.
    `tip` is the width of the end against the middle, `scale` a factor on each strand's length and height."""
    ground = Ground(surface)
    root, along = coat.root, unit(coat.tip - coat.root)
    # combing direction: the old fur's, averaged over enough neighbours to lose the stray boards
    d, i = cKDTree(root).query(q, k=60, workers=-1)
    same = np.exp(-d / 3) * (np.abs(coat.w[i] - w[:, None]).sum(2) < 1.2) + 1e-6
    flow = (along[i] * same[..., None]).sum(1) / same.sum(1, keepdims=True)
    chest = np.clip((q[:, 0] - 2) / 5, 0, 1) * (np.abs(q[:, 1]) < 20)
    neck = np.clip(w[:, [names.index("neck_0"), names.index("head")]].sum(1), 0, 1)
    limb = w[:, [i for i, x in enumerate(names) if x.startswith(("hand_", "finger", "ankle", "ball", "jaw"))]].sum(1) > .5
    limb |= (w[:, names.index("head")] > .3) & (q[:, 0] > 2)                     # fur on the face does not hang
    flow = unit(flow + np.array([0, 0, -1.0]) * ((.35 + 1.4 * chest + .9 * neck) * ~limb)[:, None])
    d, i = cKDTree(q).query(q, k=min(20, len(q)))
    same = np.abs(w[i] - w[:, None]).sum(2) < 1.0
    for _ in range(4):
        flow = unit((flow[i] * same[..., None]).sum(1))
    flow = unit(flow - n * (flow * n).sum(1, keepdims=True))
    flow = unit(flow + np.cross(flow, n) * (rng.normal(0, .16, len(q)) * (1 - .6 * neck))[:, None])
    # the nape is short, the shoulder blades long
    size = rng.uniform(*length, len(q)) * (1 - .48 * neck * combed) * scale
    if back:
        q, n, w = ground(q - flow * (back * size)[:, None], w)
        flow = unit(flow - n * (flow * n).sum(1, keepdims=True))
    spine, normals, own, at, total = [q], [n], w, q, w.copy()
    for _ in range(STEPS - 1):
        at, up, own = ground(at + flow * (size / (STEPS - 1))[:, None], own)
        flow = unit(flow - up * (flow * up).sum(1, keepdims=True))
        spine.append(at)
        total += own
        normals.append(up)
    spine, normals = np.stack(spine, 1), np.stack(normals, 1)
    moved = comb(spine) if combed else spine
    # combing is only allowed sideways: a strand keeps its height over the skin
    shift = moved - spine
    shift -= normals * (shift * normals).sum(2, keepdims=True)
    spine = spine + shift
    v, t = CARD[:, 1], np.linspace(0, 1, STEPS)
    place = np.clip(v, 0, 1) * (STEPS - 1)
    lo = np.minimum(place.astype(int), STEPS - 2)
    mix = (place - lo)[None, :, None]
    centre = spine[:, lo] * (1 - mix) + spine[:, lo + 1] * mix
    up = unit(normals[:, lo] * (1 - mix) + normals[:, lo + 1] * mix)
    ahead = unit(spine[:, lo + 1] - spine[:, lo])
    across = unit(np.cross(ahead, up))
    wide = rng.uniform(*width, len(q))[:, None] * np.interp(v, [0, .42, 1], [.55, 1, tip])
    high = foot + (rng.uniform(*lift, len(q)) * (1 - .4 * neck * combed))[:, None] * np.sin(np.pi * .62 * v) * np.broadcast_to(scale, len(q))[:, None]
    p = centre + across * ((CARD[:, 0] - .5) * wide)[..., None] + up * high[..., None]
    n = unit(up + .15 * ahead)
    # one set of weights per strand, so it cannot fold: its root's, or on the folding nape its average
    bend = np.clip(neck, 0, 1)[:, None]
    w = w * (1 - bend) + total / total.sum(1, keepdims=True) * bend
    p, held = keep_out(p, up, w, surface, moves, .12 + .65 * bend if combed else .08 + .3 * bend)
    print(f"  raised {held} strands that sank into the skin when a joint bends")
    return p, n, w, orient(p, np.tile(CARD_FACES, (len(p), 1, 1)), n)


def lay_down_strays(coat, surface, names, moves):
    """Turn tufts that lie across their neighbours back into the coat, about the skin they stand on."""
    root, along = coat.root, unit(coat.tip - coat.root)
    d, i = cKDTree(root).query(root, k=36, workers=-1)
    near = np.exp(-d / 3) * (apart(coat.w, i) < 1.0)
    near[:, 0] = 0
    flow = (along[i] * near[..., None]).sum(1)
    agree = np.linalg.norm(flow, axis=1) / (near.sum(1) + 1e-9)                # low where the fur parts, as on a joint
    up = surface.n[surface.tree.query(root)[1]]
    flat = lambda a: unit(a - up * (a * up).sum(1, keepdims=True))
    a, b = flat(along), flat(flow)
    turn = np.flatnonzero(((a * b).sum(1) < STRAY) & (agree > .55) & (coat.w[:, names.index("head")] < .5))
    c, s = (a * b).sum(1)[turn, None, None], (np.cross(a, b) * up).sum(1)[turn, None, None]
    axis = up[turn, None]

    def spin(q):
        return q * c + np.cross(np.broadcast_to(axis, q.shape), q) * s + axis * (q * axis).sum(2, keepdims=True) * (1 - c)
    p = spin(coat.p[turn] - root[turn, None]) + root[turn, None]
    coat.p[turn] = keep_out(p, np.broadcast_to(axis, p.shape), coat.w[turn], surface, moves, 1.0)[0]
    coat.n[turn] = unit(spin(coat.n[turn]))
    print(f"  laid down {len(turn)} tufts that crossed their neighbours")


def keep_out(p, up, w, surface, moves, most):
    """Raise strands that dip under the skin in any pose. The nape does when he lifts his head."""
    wanted, body = np.interp(CARD[:, 1], [0, .4, 1], [.05, .7, .5]), np.flatnonzero(body_part(surface))
    raised = np.zeros(p.shape[:2])
    for _ in range(3):
        lack = np.zeros(p.shape[:2])
        for move in moves:
            skin = carry(surface.p[body], surface.w[body], move)
            normal = unit(carry(surface.n[body], surface.w[body], move * [1, 1, 1, 0]))
            q = carry(p.reshape(-1, 3), np.repeat(w, 9, 0), move)
            d, i = cKDTree(skin).query(q, k=6, workers=-1)
            near = (((q[:, None] - skin[i]) * normal[i]).sum(2) / (d + .1)).sum(1) / (1 / (d + .1)).sum(1)
            lack = np.maximum(lack, wanted - near.reshape(-1, 9))
        lack = np.minimum(lack, most * np.interp(CARD[:, 1], [0, .4], [.3, 1]) - raised)
        raised += lack
        p = p + up * lack[..., None]
    return p, (raised.max(1) > .1).sum()


def openness(parts, moves):
    """Ambient occlusion at every vertex, baked by Cycles and averaged over the poses. 1 is fully open."""
    import bpy
    sizes = [len(m[0]) for m, _ in parts]
    faces = np.concatenate([m[5] + s for (m, _), s in zip(parts, np.cumsum([0] + sizes))])
    total = np.zeros(sum(sizes))
    for move in moves:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.device, scene.cycles.samples = "CPU", SAMPLES
        scene.world = bpy.data.worlds.new("w")
        scene.world.light_settings.distance = REACH
        p = np.concatenate([carry(m[0], w, move) for m, w in parts])
        n = np.concatenate([unit(carry(m[1], w, move * [1, 1, 1, 0])) for m, w in parts])
        me = bpy.data.meshes.new("m")
        me.from_pydata((p + n * .03).tolist(), [], faces.tolist())
        me.normals_split_custom_set_from_vertices(n.tolist())
        layer = me.color_attributes.new("ao", "FLOAT_COLOR", "POINT")
        me.color_attributes.active_color = layer
        o = bpy.data.objects.new("m", me)
        o.data.materials.append(bpy.data.materials.new("m"))
        scene.collection.objects.link(o)
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        bpy.ops.object.bake(type="AO", target="VERTEX_COLORS")
        a = np.zeros(len(p) * 4, "f4")
        o.data.color_attributes["ao"].data.foreach_get("color", a)
        total += a.reshape(-1, 4)[:, 0]
    out = np.split(total / len(moves), np.cumsum(sizes)[:-1])
    for name, a in zip(("skin", "detail", "fur"), out):
        print(f"  openness of the {name}: 10% {np.percentile(a, 10):.2f}, half {np.median(a):.2f}, "
              f"90% {np.percentile(a, 90):.2f}")
    return out


def apart(w, i):
    """How differently each tuft and its neighbours `i` move: 0 is alike, 2 is another limb. In parts, to save memory."""
    w = w.astype("f4")
    return np.concatenate([np.abs(w[i[a:a + 1000]] - w[a:a + 1000, None]).sum(2) for a in range(0, len(i), 1000)])


def noise(p, scale, rng):
    """Smooth random values around 0, spread about 1, that change over `scale` inches."""
    wave = rng.normal(size=(24, 3)) / scale
    return np.sin(p @ wave.T * 2 + rng.uniform(0, 2 * np.pi, 24)).sum(1) / np.sqrt(12)


def old_colours(assets):
    """Average linear colour of each of the 64 tiles."""
    import preview
    a = to_linear(preview.decode({k: (lambda v=v: v) for k, v in assets.items()},
                                 DIR + "sully_fur_fur.vtex")[..., :3] / 255.0)
    t = SIZE // 8
    return a.reshape(8, t, 8, t, 3).mean((1, 3)).reshape(64, 3)


def paint(coat, form, local, tiles, rng):
    """Choose each tuft's colour and brightness, and return the new tile colours."""
    k = np.floor(coat.uv.mean(1) * 8).astype(int)
    colour = tiles[k[:, 1] * 8 + k[:, 0]]
    root, middle = coat.root, coat.p[:, 2:6].mean(1)
    # spots: tufts near an edge take a random part of what surrounds them
    d, i = cKDTree(middle).query(middle, k=24, workers=-1)
    w = np.exp(-(d / SOFT) ** 2) * (apart(coat.w, i) < 1.2) + 1e-9
    w /= w.sum(1, keepdims=True)
    around = (colour[i] * w[..., None]).sum(1)
    purple = colour[:, 0] > colour[:, 1] * .9
    edge = 4 * (w * purple[i]).sum(1) * (1 - (w * purple[i]).sum(1))
    blend = np.clip(edge * rng.uniform(.1, .75, len(k)) + .15, 0, .8)[:, None]
    colour = colour * (1 - blend) + around * blend
    warm = noise(root, 9, rng)[:, None] * np.array([-.02, .025, -.02]) + rng.normal(0, .015, (len(k), 3))
    colour = colour * (1 + warm)
    bright = (1 + PATCHY * noise(root, 6, rng)) * np.exp(rng.normal(0, TUFTY, len(k)))
    print(f"  {purple.sum()} purple tufts; {(edge > .3).sum()} tufts soften the edges of the spots")

    # 64 tiles, spent mostly on hue, because brightness no longer needs its own tiles
    light = colour @ [.2126, .7152, .0722]
    feature = np.c_[colour / light[:, None], .35 * np.log(light)]
    centre = feature[rng.choice(len(k), 64, False)]
    for _ in range(25):
        pick = cKDTree(centre).query(feature)[1]
        centre = np.array([feature[pick == j].mean(0) if (pick == j).any() else centre[j] for j in range(64)])
    order = np.lexsort((centre[:, 3], centre[:, 0]))                   # like colours side by side: they blur together far away
    rank = np.empty(64, int)
    rank[order] = range(64)
    pick, palette = rank[pick], np.zeros((64, 3))
    for j in range(64):
        palette[j] = colour[pick == j].mean(0) if (pick == j).any() else colour.mean(0)
    bright = bright * light / (palette @ [.2126, .7152, .0722])[pick]

    bright = bright * form
    low = ROOT_LEVEL * bright * local[:, 0]
    high = 1.15 * bright * local[:, 1]
    high = np.clip(high, LOW + .2, HIGH - .02)
    low = np.clip(low, LOW + .01, high - .15)                           # the strand relief needs a slope along the tuft
    along = np.clip(coat.uv * 8 - np.floor(coat.uv.mean(1) * 8)[:, None], .03, .97)
    v = (1 - along[..., 1] - .03) / .94                                 # 0 at the root, 1 at the tip
    level = low[:, None] + (high - low)[:, None] * np.clip(v, 0, 1) ** .8
    row = 1 - (level - LOW) / (HIGH - LOW)
    coat.uv = np.stack([(pick % 8)[:, None] + along[..., 0], (pick // 8)[:, None] + .03 + .94 * row], 2) / 8
    return palette


def ramp_tiles(palette):
    """The fur texture: every tile runs from dark at its bottom to light at its top, with the old strands across it."""
    t = SIZE // 8
    u, r = np.linspace(0, 1, t), np.random.default_rng(1)
    strands = sum(w * np.sin(2 * np.pi * (f * u + r.random())) for f, w in ((7, .35), (13, .3), (23, .2), (41, .15)))
    row = np.clip(((np.arange(t) + .5) / t - .03) / .94, 0, 1)
    level = (HIGH - (HIGH - LOW) * row)[:, None, None]
    out = np.zeros((SIZE, SIZE, 3))
    for k, c in enumerate(palette):
        grey = c @ [.2126, .7152, .0722]
        rich = grey + (c - grey) * (1 + .22 * np.clip(.75 - level, 0, 1))   # shaded fur is a little more saturated
        y, x = k // 8 * t, k % 8 * t
        out[y:y + t, x:x + t] = np.clip(rich * level * (1 + .13 * strands)[None, :, None], 0, 1)
    return out


def shade_skin(assets, skin, factor):
    """Multiply the skin texture by a brightness, or a colour, given at each vertex."""
    import preview
    from studio import raster
    colour = to_linear(preview.decode({k: (lambda v=v: v) for k, v in assets.items()},
                                      DIR + "sully_fur_skin.vtex")[..., :3] / 255.0)
    return colour * raster(skin, factor)


def sway(coat, abrams):
    """Let the game's cloth simulation stir some fur. Abrams' tie hangs over this chest, and his coat tails start
    at this rump. A tuft gives a small share of its weight to the nearest one or two of their bones."""
    names, middle = abrams.names, coat.p[:, 2:6].mean(1)
    body = coat.w[:, [i for i, n in enumerate(names) if n.startswith(("spine", "pelvis"))]].sum(1)
    for bones, reach, most in SWAY:
        index = [names.index(b) for b in bones]
        at = abrams.bind[index][:, :3, 3]
        d = np.linalg.norm(middle[:, None] - at, axis=2)
        share = most * np.exp(-(d.min(1) / reach) ** 2) * body
        near = np.exp(-(d - d.min(1, keepdims=True)) / 3)
        near /= near.sum(1, keepdims=True)
        coat.w *= 1 - share[:, None]
        coat.w[:, index] += near * share[:, None]
        print(f"  sway: {(share > .02).sum()} tufts follow {bones[0]} to {bones[-1]}, by {share.max():.0%} at most")


def load():
    """The saved fur skin: its meshes and its textures."""
    saved = {name: (hosts, parts) for name, hosts, parts in saved_meshes(SOURCE / "donor.vmdl_c", True)}
    return saved, {name: load() for name, load in B.read_vpk(SOURCE / "assets.vpk").items()}


def grow(draft=False):
    """Everything about the shape. Keeps the result in WORK, so that the textures can be redone on their own."""
    import budget
    import studio
    saved, _ = load()
    body, face = saved["body0"][1], saved["face"][1]
    skin, detail, horns = body[0][1], face[0][1], face[1:]
    abrams, rng = Abrams(), np.random.default_rng(31)
    names, count = abrams.names, len(abrams.names)
    coat = Coat(join([m for _, m in body[1:]]), count)
    skin = studio.stiffen_spikes(skin, Skin(*skin[:4], skin[5], count))
    surface = Skin(*skin[:4], skin[5], count)
    skin, wrist = studio.make_room_for_cuff(skin, coat, surface, names)
    surface = Skin(*skin[:4], skin[5], count)
    move = lambda poses: [abrams.pose(*q) @ np.linalg.inv(abrams.bind) for q in poses]

    def bare():
        cover = np.concatenate([coat.p, coat.p[np.arange(len(coat.p))[:, None, None], coat.f].mean(2)], 1)
        at = bare_spots(surface, cover.reshape(-1, 3), np.repeat(coat.w, 16, 0), names, np.random.default_rng(2),
                        move(POSES))
        return at, region(at[0], at[2], names).sum()

    before = 0 if draft else bare()[1]
    restyle(coat, surface, names, rng, move(POSES))
    for _ in range(1 if draft else 2):
        coat.p, coat.n, coat.uv, coat.f, coat.w = cover_raised_arms(coat.p, coat.n, coat.uv, coat.f, coat.w, surface,
                                                                    names, rng, move(POSES + RAISED))
    lay_down_strays(coat, surface, names, move(POSES))
    studio.fill(coat, surface, names, move(studio.VIEW_POSES), strands, np.random.default_rng(53),
                studio.TUFTS - len(coat.p), wrist)
    if not draft:
        print(f"  bare spots on the restyled area, in five poses: {before} before, {bare()[1]} after")

    full = lambda m: Skin(*m[:4], m[5], count).w
    seen = budget.visible(coat, [(m[0], full(m), m[5]) for m in (skin, detail, saved["gun"][1][0][1])], abrams)
    WORK.parent.mkdir(parents=True, exist_ok=True)
    np.savez(WORK, p=coat.p, n=coat.n, f=coat.f, w=coat.w, uv=coat.uv, seen=seen,
             **{f"skin{i}": a for i, a in enumerate(skin)})


def dress(draft=False):
    """Shadows, colours and textures for the coat that grow() saved, and the finished files."""
    import budget
    import compile as C
    import studio
    saved, assets = load()
    face, z = saved["face"][1], np.load(WORK)
    detail, horns, skin = face[0][1], face[1:], [z[f"skin{i}"] for i in range(6)]
    abrams, rng = Abrams(), np.random.default_rng(31)
    names, count = abrams.names, len(abrams.names)
    coat = Coat.__new__(Coat)
    w, seen = z["w"], z["seen"]
    face_fur = (w[:, names.index("head")] + studio.group(w, names, "jaw", "lid", "aboveeye", "forehead", "brow") > .5) \
        & (z["p"][:, :2].mean(1)[:, 0] > 3)
    root = z["p"][:, :2].mean(1)
    # the forearm he raises beside his face on the hero screens; from behind, budget.py's views hardly see it
    face_fur |= studio.group(w, names, "arm_lower_R", "elbow_helper_R") > .5
    glow = sum(len(m[5]) for _, m in horns + saved["gun"][1][1:]) * studio.CLOSE_GLOW
    others = len(detail[5]) + len(saved["gun"][1][0][1][5]) + 22_404 + int(glow) + studio.CLOSE_SKIN + 100   # 22,404: stock book
    keep, whole = budget.share_out(seen, studio.BUDGET - others, face_fur,
                                    face_fur & (root[:, 0] > 6.5) & (root[:, 2] > 111) & (root[:, 2] < 119))
    print(f"  {len(seen)} tufts, {(seen == 0).sum()} never seen; kept {len(keep)}, {whole.sum()} of them with 7 triangles, "
          f"{(whole & face_fur[keep]).sum()} of those on the face")
    coat.p, coat.n, coat.f, coat.w, coat.uv = (z[k][keep] for k in ("p", "n", "f", "w", "uv"))
    surface, tiles = Skin(*skin[:4], skin[5], count), old_colours(assets)
    move = lambda poses: [abrams.pose(*q) @ np.linalg.inv(abrams.bind) for q in poses]
    full = lambda m: Skin(*m[:4], m[5], count).w
    a_skin, a_detail, a_fur = [np.full(len(m), .5) for m in (skin[0], detail[0], coat.p.reshape(-1, 3))] if draft else \
        openness([(skin, surface.w), (detail, full(detail)), (coat.mesh(), np.repeat(coat.w, 9, 0))],
                 move(SHADE_POSES))
    a = a_fur.reshape(-1, 9)
    ends = np.stack([a[:, :2].mean(1), a[:, 6:].mean(1)], 1)
    # the shadow of whole limbs: what the tips around a tuft have in common
    d, i = cKDTree(coat.tip).query(coat.tip, k=90, workers=-1)
    w = np.exp(-(d / 3.6) ** 2) * (apart(coat.w, i) < 1.7) + 1e-9
    wide = (ends[i, 1] * w).sum(1) / w.sum(1)
    form = 1 - FORM + FORM * wide / np.percentile(wide, 62)
    near = np.exp(-(d / 2.5) ** 2)                                      # once more, or the throat gets hard-edged patches
    form = np.clip((form[i] * near).sum(1) / near.sum(1), .55, 1.10)
    own = ends / np.maximum(wide, .05)[:, None]
    local = np.clip(1 - LOCAL + LOCAL * own / np.median(own, 0), .6, 1.25)
    print(f"  limb shadows: darkest tenth {np.percentile(form, 10):.2f}, middle {np.median(form):.2f}")
    palette = paint(coat, form, local, tiles, rng)

    C.assets.clear()
    C.assets.update(assets)
    Path(C.S).mkdir(parents=True, exist_ok=True)
    pack = lambda q: np.dstack([(to_srgb(q) * 255).round(), np.zeros(q.shape[:2])]).astype("u1")
    write = lambda name, image: C.vtex(name, C.tpl(C.A, "donor_body_png_8bbbaa17.vtex_c"), C.pyramid(image, pack))
    write("sully_fur_fur", ramp_tiles(palette))
    # the bare skin of hands and feet was brighter and stronger in colour than the fur beside it
    paw = studio.bare(skin, names)[:, None]
    light = np.clip(SKIN[0] + SKIN[1] * a_skin / np.percentile(a_skin, 90), 0, 1)[:, None]
    sole = studio.soles(skin, names)[:, None]
    tint = (1 - paw + paw * PAW) * (1 - sole + sole * studio.PAD)
    skin_colour, _ = studio.keratin(shade_skin(assets, skin, light * tint), skin)
    write("sully_fur_skin", skin_colour)
    studio.textures(assets, skin, detail, a_detail, names)
    studio.materials(assets)
    OUT.mkdir(parents=True, exist_ok=True)
    C.OUT = OUT
    guns = [(name, hosts, parts) for name, (hosts, parts) in saved.items() if name.startswith("gun")]
    # twice: as it is, for build_skin.py --without motion, and with fur that borrows Abrams' cloth bones
    for name in "donor_still.vmdl_c", "donor.vmdl_c":
        C.write_donor(guns, skin, detail, coat.mesh(), horns, studio.models(guns, skin, detail, coat.mesh(), horns, whole, seen[keep]))
        if name != "donor.vmdl_c":
            (OUT / "donor.vmdl_c").replace(OUT / name)
            sway(coat, abrams)
    # only what differs; build_skin.py takes the rest from the fur skin
    B.write_vpk(OUT / "assets.vpk", {k: v for k, v in C.assets.items() if assets.get(k) != v})


if __name__ == "__main__":
    if "--dress" not in sys.argv:
        grow("--draft" in sys.argv)
    dress("--draft" in sys.argv)
