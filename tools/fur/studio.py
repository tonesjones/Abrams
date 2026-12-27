"""Fixes from the studio review of the rich fur. enrich.py calls these; nothing here runs on its own.

Distance models, fur on fingers and feet, strands wherever skin still shows, stiff back spikes, room for the
wrist cuff, and the textures. Units are inches in Abrams' own space: x forward, y left, z up.
"""
import ctypes
import struct
import sys

import budget
import build_skin as B
import numpy as np
import preview
from polish import DIR, SIZE, to_linear, to_srgb
from refine import Skin, body_part, carry, unit
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.spatial import cKDTree

BUDGET = 160_000                 # triangles of the close model, with pistol and book. Stock Abrams has 120,628
TUFTS = 30_000                   # tufts to grow before budget.py picks the ones worth keeping
SINK = .6                        # inches the back spikes move into the fur
CLOSE_SKIN = 11_000              # triangles of the skin up close, nearly all of it hidden by fur
CLOSE_GLOW = .6                  # share of the smooth glow layers' triangles kept up close
# distance models: share of the tufts, how much wider they are, then triangles of skin, face, each glow layer, pistol
FAR = ((.80, 1.45, 11_000, 4_500, .50, 3_154), (.36, 1.9, 6_500, 2_200, .25, 3_154), (.19, 2.3, 3_300, 900, .10, 1_900))
KITE = np.array([0, 1, 2, 5, 7])                       # the corners of refine.CARD that a far tuft keeps: it ends in a point
KITE_FACES = np.array([[0, 1, 3], [0, 3, 2], [2, 3, 4]])
OLD_TUFTS = 24_865               # the coat that the shares in FAR were chosen for
BLADE = 1.18                     # how much wider a tuft gets up close when it becomes a single blade, to cover the same skin
WIDEST = 4.0                     # inches; the widest a far tuft gets
VIEW_POSES = ("primary_stand_idle", 0), ("primary_run_n", .3), ("primary_run_n", .7), ("ui_pose", 0)


def group(w, names, *starts):
    """Share of every point that belongs to bones whose names start like this."""
    return w[:, [i for i, n in enumerate(names) if n.startswith(starts)]].sum(1)


# ---- shape ----

def pieces(skin):
    """Number the connected pieces of the skin mesh: the body, every claw, horn and spike."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, weld = np.unique(skin[0].round(3), axis=0, return_inverse=True)
    f = weld.reshape(-1)[skin[5]]
    n = weld.max() + 1
    return connected_components(coo_matrix((np.ones(len(f) * 2), (np.r_[f[:, 0], f[:, 1]], np.r_[f[:, 1], f[:, 2]])),
                                           (n, n)))[1][weld.reshape(-1)]


def stiffen_spikes(skin, surface):
    """Give every back spike one set of weights, the skin's under it, so it cannot bend, and set it deeper."""
    skin, label, body = [a.copy() for a in skin], pieces(skin), body_part(surface)
    tree, on, count = cKDTree(surface.p[body]), np.flatnonzero(body), 0
    for k in np.unique(label[~body]):
        m = np.flatnonzero(label == k)
        if abs(skin[0][m, 1].mean()) > 1 or skin[0][m, 0].mean() > -5:
            continue
        d, i = tree.query(skin[0][m])
        base = on[np.unique(i[d <= np.percentile(d, 40)])]
        w = surface.w[base].mean(0)
        top = np.argsort(-w)[:4]
        skin[2][m], skin[3][m] = top, w[top] / w[top].sum()
        skin[0][m] -= SINK * unit(surface.n[base].mean(0))
        count += 1
    print(f"  made {count} back spikes stiff")
    return skin


def make_room_for_cuff(skin, coat, surface, names):
    """Narrow the left wrist under the stock handcuff, which was made for a thinner arm."""
    book = next(m for m in preview.meshes({B.MODEL: B.STOCK.read_bytes}) if m[0] == "book_model")
    on = np.isin(book[5], [names.index("cuff_attach"), names.index("cuff_open_0")])
    ring = book[2][(on * book[6]).sum(1) > .5]
    centre = (ring.min(0) + ring.max(0)) / 2
    axis = np.linalg.svd(ring - ring.mean(0), full_matrices=False)[2][2]
    inner = np.percentile(np.linalg.norm((ring - centre) - ((ring - centre) @ axis)[:, None] * axis, axis=1), 25)

    def squeeze(p, share, most):
        rel = p - centre
        t = rel @ axis
        out = rel - t[:, None] * axis
        r = np.linalg.norm(out, axis=1)
        most = most + 1.0 * np.maximum(np.abs(t) - .9, 0)               # widens again away from the ring
        near = np.clip((7 - np.abs(t)) / 2.5, 0, 1) * (share > .5)
        r2 = np.where(r > most, most + .15 * (r - most), r)
        return p + out * ((r2 / np.maximum(r, 1e-6) - 1) * near)[:, None], (near > .5) & (r > most)
    arm = [i for i, n in enumerate(names) if n.startswith(("arm_lower_L", "hand_L"))]
    skin[0], a = squeeze(skin[0], surface.w[:, arm].sum(1), inner - .7)
    surface.p = skin[0]
    surface.tree = cKDTree(surface.p)
    # fur that no longer fits goes; fill() grows short fur there, in the same colours
    b = squeeze(coat.p.reshape(-1, 3), np.repeat(coat.w[:, arm].sum(1), 9), inner - .1)[1].reshape(-1, 9).any(1)
    colours = coat.root, coat.uv
    coat.p, coat.n, coat.f, coat.w, coat.uv = (x[~b] for x in (coat.p, coat.n, coat.f, coat.w, coat.uv))
    from_ring = np.abs((surface.p - centre) @ axis)
    wrist = (surface.w[:, arm].sum(1) > .5) & (from_ring < 6.5) & (np.linalg.norm(surface.p - centre, axis=1) < 11)
    print(f"  wrist cuff, {inner:.1f} inches inside: narrowed {a.sum()} skin points and removed {b.sum()} tufts")
    return skin, (wrist, colours)


# ---- fur where skin shows ----

def seen(at, up, w, coat, surface, moves):
    """Which skin points can be seen from outside in any pose, one process per pose."""
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context
    faces = np.r_[surface.faces, (coat.f + np.arange(len(coat.p))[:, None, None] * 9).reshape(-1, 3) + len(surface.p)]
    jobs = [(np.r_[carry(surface.p, surface.w, m), carry(coat.p.reshape(-1, 3), np.repeat(coat.w, 9, 0), m)], faces,
             carry(at, w, m), unit(carry(up, w, m * [1, 1, 1, 0])), 8 + k) for k, m in enumerate(moves)]
    with ProcessPoolExecutor(min(4, len(jobs)), get_context("spawn")) as pool:
        return np.any(list(pool.map(seen_posed, jobs)), 0)


def seen_posed(job):
    """seen() for one pose. The game does not draw the backs of tufts."""
    sys.path[:] = [x for x in sys.path if "bpy" not in x]   # paths Blender added in the parent hide the real module
    import bpy                                             # mathutils comes with it
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    p, faces, q, n, seed = job
    rng, out = np.random.default_rng(seed), np.zeros(len(q), bool)
    tree = BVHTree.FromPolygons(p.tolist(), faces.tolist(), all_triangles=True)
    for tilt in 0, .8, .8, 1.2:
        way = unit(n + tilt * unit(np.cross(n, rng.normal(size=n.shape))))
        for i in np.flatnonzero(~out):
            d, start = Vector(way[i]), Vector(q[i] + n[i] * .06)
            for _ in range(6):
                hit, normal, _, _ = tree.ray_cast(start, d, 70)
                if hit is None:
                    out[i] = True
                    break
                if normal.dot(d) > 0:                      # its front faces the viewer, so it hides the skin
                    break
                start = hit + d * .01
    return out


def points(surface, ok, density, rng):
    f = surface.faces[ok[surface.faces].all(1)]
    a, b, c = (surface.p[f[:, i]] for i in range(3))
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    k = rng.choice(len(f), int(area.sum() * density), p=area / area.sum())
    m = rng.dirichlet([1, 1, 1], len(k))
    mix = lambda x: np.einsum("ij,ij...->i...", m, x[f[k]])
    return mix(surface.p), unit(mix(surface.n)), mix(surface.w)


def thin_out(p, spacing):
    keep, near = np.ones(len(p), bool), cKDTree(p).query_ball_point(p, spacing)
    for i in range(len(p)):
        if keep[i]:
            keep[near[i]] = False
            keep[i] = True
    return np.flatnonzero(keep)


def fill(coat, surface, names, moves, strands, rng, room, wrist):
    """Strands wherever skin still shows: short fur on fingers, feet and the wrist, thin ones elsewhere.
    Not at the lips: in game such short strands look like stubble."""
    w, body = surface.w, body_part(surface)
    digit = body & (group(w, names, "hand_", "finger", "ankle", "ball") > .5)
    foot, head = group(w, names, "ankle", "ball") > .5, w[:, names.index("head")]
    sole = foot & ((surface.n[:, 2] < -.45) | (surface.p[:, 2] < .35))
    face = head + group(w, names, "jaw", "lid", "brow", "eye") > .5
    throat = (head + w[:, names.index("neck_0")] > .3) & (surface.p[:, 0] > 2)              # strands stand on end in its folds
    crown = face & (surface.p[:, 2] > 104) & (surface.p[:, 0] < 6.5)
    rest = body & ~digit & ~throat & ~(face & (surface.p[:, 0] > 1) & ~crown)
    start = len(coat.p)

    def add(name, ok, density, spacing, most, colours=None, **shape):
        at, up, own = points(surface, ok, density, rng)
        show = seen(at, up, own, coat, surface, moves)
        share = show.mean()
        at, up, own = at[show], up[show], own[show]
        k = thin_out(at, spacing)
        if len(k) > most:
            print(f"  {name}: only {most} of {len(k)} strands fit")
            k = k[:most]
        if not len(k):
            return
        roots, uv = colours or (coat.root, coat.uv)
        colour = uv[cKDTree(roots).query(at[k])[1]]
        p, n, weight, f = strands(coat, surface, names, rng, moves, at[k], up[k], own[k], combed=False, **shape)
        coat.p, coat.n, coat.f = np.r_[coat.p, p], np.r_[coat.n, n], np.r_[coat.f, f]
        coat.w, coat.uv = np.r_[coat.w, weight], np.r_[coat.uv, colour]
        print(f"  {name}: {share:.1%} of its skin showed; {len(k)} strands")

    left = lambda: room - (len(coat.p) - start)
    for turn in range(2):
        add("wrist", body & wrist[0], 10, (.62, .5)[turn], min(left(), (450, 150)[turn]), colours=wrist[1], length=(2.0, 3.2),
            width=(.60, 1.0), lift=(.18, .42), back=.4, foot=.06)
        add("feet", digit & foot & ~sole, 12, (.62, .5)[turn], min(left(), (900, 350)[turn]), length=(1.3, 2.1),
            width=(.60, .95), lift=(.12, .30), back=.4, foot=.05)
        add("fingers", digit & ~foot, 14, (.46, .40)[turn], min(left(), (1300, 350)[turn]), length=(1.0, 1.6),
            width=(.50, .78), lift=(.08, .22), back=.45, foot=.05)
    for turn in range(2):
        add("crown", body & crown, 14, (.42, .36)[turn], min(left(), 500), length=(1.6, 2.6), width=(.45, .70),
            lift=(.12, .30), back=.5, foot=.06)
    for turn in range(3):
        add("body", rest, 2.2, (.80, .65, .5)[turn], left(), length=(3.0, 4.6), width=(.50, .95), lift=(.5, 1.1),
            back=.5, foot=.12)
    at, up, own = points(surface, rest, 1.5, rng)
    print(f"  skin still showing on the body: {seen(at, up, own, coat, surface, moves).mean():.2%}")


# ---- distance models ----

def simplify(m, target, lock=None):
    """A lighter copy of a mesh, made with meshoptimizer. Corners keep their weights and texture coordinates."""
    import meshoptimizer as M
    p, f = m[0].astype("f4"), m[5].astype("u4").reshape(-1)
    if len(f) // 3 <= target:
        return m
    attributes = np.ascontiguousarray(np.c_[m[1], m[4] * 4].astype("f4"))
    out = np.zeros(len(f), "u4")
    # its wrapper passes plain numbers as 32 bits where the library reads 64, which can crash: give exact types
    size = ctypes.c_size_t
    n = M.simplify_with_attributes(out, f, np.ascontiguousarray(p), attributes, np.full(5, .4, "f4"),
                                   index_count=size(len(f)), vertex_count=size(len(p)), vertex_positions_stride=size(12),
                                   vertex_attributes_stride=size(20), attribute_count=size(5),
                                   vertex_lock=np.zeros(len(p), "u1") if lock is None else lock.astype("u1"),
                                   target_index_count=size(int(target) * 3), target_error=ctypes.c_float(.2))
    used, f = np.unique(out[:n], return_inverse=True)
    return [a[used] for a in m[:5]] + [f.reshape(-1, 3).astype(np.int64)]


def pick(fur, on):
    p, n, b, w, uv = (a.reshape(-1, 9, a.shape[-1])[on].reshape(-1, a.shape[-1]) for a in fur[:5])
    f = fur[5].reshape(-1, 7, 3) - np.arange(len(on))[:, None, None] * 9
    return [p, n, b, w, uv, (f[on] + np.arange(on.sum())[:, None, None] * 9).reshape(-1, 3)]


def far_fur(fur, order, share, wide):
    p, n, b, w, uv = (a.reshape(-1, 9, a.shape[-1]) for a in fur[:5])
    c = np.sort(order[:int(len(order) * share)])
    p = p[c]
    root, axis = p[:, :2].mean(1), p[:, 1] - p[:, 0]
    size = np.linalg.norm(p[:, 5] - p[:, 2], axis=1, keepdims=True) + 1e-9
    axis = unit(axis)
    more = np.clip(WIDEST / size, 1, wide) - 1
    p = p + ((p - root[:, None]) * axis[:, None]).sum(2, keepdims=True) * axis[:, None] * more[:, None]
    flip = np.sign(np.einsum("ij,ij->i", np.cross(p[:, 1] - p[:, 0], p[:, 5] - p[:, 0]), n[c].mean(1))) < 0
    f = np.tile(KITE_FACES, (len(c), 1, 1))
    f[flip] = f[flip][:, :, ::-1]
    f += np.arange(len(c))[:, None, None] * 5
    return [a[:, KITE].reshape(-1, a.shape[-1]) for a in (p, n[c], b[c], w[c], uv[c])] + [f.reshape(-1, 3)]


def in_parts(m, corners, triangles, most=7000):
    count = len(m[0]) // corners
    for a in range(0, count, most):
        z = min(count, a + most)
        yield [x[a * corners:z * corners] for x in m[:5]] + [m[5][a * triangles:z * triangles] - a * corners]


def models(guns, skin, detail, fur, horns, whole, seen):
    """Every mesh of the donor as (name, stock meshes it replaces, parts), with real distance models.
    `whole` marks the tufts that keep all their triangles up close, `seen` says how visible each one is."""
    shells = lambda parts, keep: [(n, simplify(m, len(m[5]) * keep)) for n, m in parts]
    near = next(p for n, _, p in guns if n == "gun")
    from finish import EYES
    lids = np.min([np.linalg.norm(skin[0] - eye, axis=1) for eye in EYES], 0) < 4.6     # or the eyeballs poke through
    far = next(p for n, _, p in guns if n == "gun_far")
    out = [("gun0", ["gun_model"], near[:1] + shells(near[1:], CLOSE_GLOW)),
           ("face0", ["abrams_face_model"], [("sully_fur_detail", detail)] + shells(horns, CLOSE_GLOW))]
    out.append(("body0", ["abrams_model"], [("sully_fur_skin", simplify(skin, CLOSE_SKIN, lids))]
                + [("sully_fur_fur", m) for m in in_parts(pick(fur, whole), 9, 7)]
                + [("sully_fur_fur", m) for m in in_parts(far_fur(fur, np.flatnonzero(~whole), 1, BLADE), 5, 3)]))
    order = budget.order(seen)
    for i, (share, wide, body, face, glow, pistol) in enumerate(FAR, 1):
        out.append((f"gun{i}", [f"gun_model_lod{i}"], [("sully_gun", simplify(far[0][1], pistol))] + shells(near[1:], glow)))
        out.append((f"face{i}", [f"abrams_face_model_lod{i}"], [("sully_fur_detail", simplify(detail, face))] + shells(horns, glow)))
        out.append((f"body{i}", [f"abrams_model_lod{i}"], [("sully_fur_skin", simplify(skin, body, lids))]
                    + [("sully_fur_fur", m) for m in in_parts(far_fur(fur, order, min(1, share * OLD_TUFTS / len(order)), wide), 5, 3)]))
    return out


# ---- materials ----

# How much of the game's rim light each part takes. Until v2 it was all of it, which drew a pale line round
# every tuft; Valve gives Abrams' coat .345 and his head .327. The fur gets more, because its edge is what looks soft.
RIM = {"sully_fur_fur": .50, "sully_fur_skin": .35, "sully_fur_detail": .33}
# Light that comes through the tips when the sun is behind him, in sRGB. As strong as on Valve's coat, but teal
THROUGH = {"sully_fur_fur": (.14, .40, .42)}
PAD = np.array([.52, .30, .36])  # the soles against the teal skin: slate, like the claws


def flat_texture(raw, colour):
    """One of Valve's 4x4 textures with another colour: two channels (BC5) or red, green, blue (BC7)."""
    import etcpak
    size, value = struct.unpack_from("<I", raw)[0], np.array(colour)
    if len(value) == 2:
        block = b"".join(bytes([int(round(v * 255))] * 2) + bytes(6) for v in value)
    else:
        block = etcpak.compress_bc7(np.tile(np.r_[(value * 255).round(), 255].astype("u1"), (4, 4, 1)).tobytes(), 4, 4)
        value = to_linear(value)
    if len(raw) - size != 16:
        raise SystemExit("this is not a 4x4 texture")
    data = next(b.data for b in preview.resource(raw[:size]) if b.typ == b"DATA")
    head, at = bytearray(raw[:size]), raw[:size].index(data)
    struct.pack_into(f"<{len(value)}f", head, at + 4, *value)
    return bytes(head) + block


def materials(assets):
    """Rim light, light through the fur, and no gloss where a surface is fully rough, as Valve sets it for Abrams."""
    import compile as C
    from resource_io import Block, kv3_read_block, kv3_write_block
    flat = {name: load() for name, load in B.read_vpk(B.ROOT / "model_work/v2/flat.vpk").items()}
    for name, rim in RIM.items():
        new = {"g_tTintMaskRimLightMask": (f"{name}_rim", flat[DIR + "sully_rim.vtex_c"], (1.0, rim))}
        if name in THROUGH:
            new["g_tNprTransmissiveColor"] = (f"{name}_through", flat[DIR + "sully_through.vtex_c"], THROUGH[name])
        version, blocks = C.res(assets[f"{DIR}{name}.vmat_c"])[1:]
        data = kv3_read_block(next(b.data for b in blocks if b.typ == b"DATA")).value
        data["m_intParams"] = sorted(data["m_intParams"] + [{"m_name": "F_NO_SPECULAR_AT_FULL_ROUGHNESS", "m_nValue": 1}],
                                     key=lambda q: q["m_name"].lower())
        for param in data["m_textureParams"]:
            if param["m_name"] in new:
                file, raw, colour = new[param["m_name"]]
                param["m_pValue"].value = f"{DIR}{file}.vtex"
                C.assets[f"{DIR}{file}.vtex_c"] = flat_texture(raw, colour)
        names = dict.fromkeys(str(t["m_pValue"].value) for t in data["m_textureParams"])
        made = {b"DATA": kv3_write_block(data), b"RERL": B.pack_references([(B.resource_id(n), n) for n in names])}
        C.assets[f"{DIR}{name}.vmat_c"] = C.raw_of(version, [Block(b.typ, made.get(b.typ, b.data)) for b in blocks])


def soles(skin, names):
    """1 on the bare undersides of his feet."""
    full = Skin(*skin[:4], skin[5], len(names))
    under = np.clip((-skin[1][:, 2] - .25) / .35, 0, 1) * np.clip((1.6 - skin[0][:, 2]) / .8, 0, 1)
    return body_part(full) * (group(full.w, names, "ankle", "ball") > .5) * under


def horns_and_claws(skin):
    """Which skin points are horn, and which are claw or back spike: loose pieces, told apart by height and place."""
    label = pieces(skin)
    body = np.bincount(label).argmax()
    horn, claw = np.zeros(len(label), bool), np.zeros(len(label), bool)
    for k in np.unique(label[label != body]):
        m = label == k
        (horn if skin[0][m, 2].mean() > 108 and abs(skin[0][m, 1].mean()) > 3 else claw)[m] = True
    return horn, claw


def keratin(colour, skin):
    """Horns with deeper ridges, dark roots and pale worn tips; claws and spikes with less of the blotchy shine."""
    horn, claw = horns_and_claws(skin)
    masks = raster(skin, np.c_[horn, claw].astype(float))
    grey = colour @ [.2126, .7152, .0722]
    fine, broad = gaussian_filter(grey, 2), gaussian_filter(grey, 26)
    ridge = np.clip(fine / np.maximum(broad, .02), .5, 1.6)[..., None]
    tone = np.clip(broad / np.quantile(broad[masks[..., 0] > .9], .9), 0, 1.2)[..., None]     # pale at the tip
    better = colour * ridge ** .9 * (.62 + .48 * tone)
    out = colour + (better - colour) * masks[..., :1]
    calm = gaussian_filter(colour, (5, 5, 0)) * ridge ** .45 * .82
    return np.clip(out + (calm - out) * masks[..., 1:], 0, 1), masks


# ---- textures ----

def raster(skin, value, size=1024):
    """Spread one or more values per vertex over the texture, and past the edges of its islands."""
    value = value.reshape(len(value), -1)
    total, hits = np.zeros((size, size, value.shape[1])), np.zeros((size, size))
    uv = skin[4] % 1.0 * size
    for f in skin[5]:
        (ax, ay), (bx, by), (cx, cy) = uv[f]
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        x0, x1, y0, y1 = (int(q) for q in (min(ax, bx, cx), max(ax, bx, cx) + 1, min(ay, by, cy), max(ay, by, cy) + 1))
        if abs(area) < 1e-9 or x1 - x0 > size / 2 or y1 - y0 > size / 2:
            continue
        x, y = np.meshgrid(np.arange(x0, min(x1, size - 1) + 1) + .5, np.arange(y0, min(y1, size - 1) + 1) + .5)
        u = ((bx - x) * (cy - y) - (by - y) * (cx - x)) / area
        v = ((cx - x) * (ay - y) - (cy - y) * (ax - x)) / area
        ok = (u >= -.01) & (v >= -.01) & (u + v <= 1.01)
        yy, xx = y[ok].astype(int), x[ok].astype(int)
        total[yy, xx] += np.stack([u, v, 1 - u - v], -1)[ok] @ value[f]
        hits[yy, xx] += 1
    a = total / np.maximum(hits, 1)[..., None]
    a = a[tuple(distance_transform_edt(hits == 0, return_distances=False, return_indices=True))]
    a = gaussian_filter(a, (1.5, 1.5, 0))
    return np.repeat(np.repeat(a, SIZE // size, 0), SIZE // size, 1)


def grain(seed, *sigma):
    a = gaussian_filter(np.random.default_rng(seed).normal(size=(SIZE, SIZE)), sigma, mode="wrap")
    return a / a.std()


def bare(skin, names):
    """1 on the skin of hands and feet, but not on the claws."""
    full = Skin(*skin[:4], skin[5], len(names))
    return body_part(full) * np.clip(group(full.w, names, "hand_", "finger", "ankle", "ball") * 2 - .5, 0, 1)


def textures(assets, skin, detail, openness, names):
    """Gloss, bumps, mouth and smaller glow layers. Returns only the changed files."""
    import compile as C
    load = {k: (lambda v=v: v) for k, v in assets.items()}
    colour = lambda name: to_linear(preview.decode(load, DIR + name + ".vtex")[..., :3] / 255.0)
    bumps = lambda name: preview.unpack_normal(preview.decode(load, DIR + name + ".vtex"))

    def normal(name, a, x, y, rough):
        n = np.dstack([a[..., 0] + x, a[..., 1] + y, np.maximum(a[..., 2], .2)])

        def pack(q):
            m = q[..., :3] / np.abs(q[..., :3]).sum(2, keepdims=True)
            return (np.dstack([(m[..., 0] + m[..., 1] + 1.00392) / 2, (m[..., 0] - m[..., 1] + 1.00392) / 2,
                               q[..., 3], np.ones(q.shape[:2])]) * 255).round().clip(0, 255).astype("u1")
        C.vtex(name, C.tpl(C.A, "donor_body_normal_png_138a7f39.vtex_c"),
               C.pyramid(np.dstack([unit(n), np.clip(rough, .05, .95)]), pack))

    # fur: matte at the dark roots, silkier at the light tips
    t, a = SIZE // 8, bumps("sully_fur_strands")
    tip = 1 - (np.arange(SIZE) % t + .5)[:, None] / t
    normal("sully_fur_strands", a, 0, 0, .88 - .18 * tip + .025 * grain(3, 5, 1.2))
    # bare skin: pores and creases on hands and feet only
    a, on = bumps("sully_fur_skin_n"), raster(skin, bare(skin, names))[..., 0]
    height = .7 * grain(4, 2.2, 2.2) + 1.0 * grain(5, 7, 7)
    normal("sully_fur_skin_n", a, .9 * on * np.gradient(height, axis=1), .9 * on * np.gradient(height, axis=0),
           a[..., 3] * (1 - on) + on * (.70 + .05 * grain(6, 5, 5)))
    # pistol: hairline brushing and smudges
    a = bumps("sully_gun_n")
    line = grain(7, .7, 16)
    normal("sully_gun_n", a, 0, .025 * line, a[..., 3] + .035 * grain(8, 26, 26) + .015 * line)

    # The painted highlights in the eyes stay: in game the gloss alone left the pupils flat black.
    half, c = SIZE // 2, eyes(colour("sully_fur_detail"))
    # a slit between lower lid and cheek shows the underside of the eyeball: paint that in the lid's colour
    from finish import EYES
    ball = (detail[4][:, 0] > .5) & (detail[4][:, 1] < .5)
    rel = detail[0] - EYES[(detail[0][:, 1] < 0).astype(int)]
    drop = np.degrees(np.arctan2(-rel[:, 2], np.hypot(rel[:, 0], rel[:, 1])))
    under = np.clip((drop - 30.5) / 3, 0, 1) * ball
    lid = raster([*detail[:5], detail[5][ball[detail[5]].all(1)]], under)[:half, half:]
    c[:half, half:] = c[:half, half:] * (1 - lid) + np.array([.004, .105, .105]) * lid
    inside = (detail[4][:, 0] < .5) & (detail[4][:, 1] < .5)       # teeth, gums and tongue
    shade = np.ones(len(detail[0]))
    shade[inside] = .62 + .38 * np.clip(openness[inside] / max(np.percentile(openness[inside], 92), .02), 0, 1)
    mouth = raster([*detail[:5], detail[5][inside[detail[5]].all(1)]], shade)
    c[:half, :half] *= mouth[:half, :half]
    C.vtex("sully_fur_detail", C.tpl(C.A, "donor_body_png_8bbbaa17.vtex_c"),
           C.pyramid(c, lambda q: np.dstack([(to_srgb(q) * 255).round(), np.zeros(q.shape[:2])]).astype("u1")))
    for name, levels in ("rim", 2), ("smoke", 2), ("arcs", 1):
        C.assets[f"{DIR}sully_glow_{name}.vtex_c"] = smaller(assets[f"{DIR}sully_glow_{name}.vtex_c"], levels)


def eyes(c):
    """A dark ring round the iris, a second colour inside it, and eyeballs that darken towards their edge."""
    c, half = c.copy(), SIZE // 2
    y, x = (np.mgrid[:half, :half] + .5) / half * 2 - 1
    iris = c[half:, :half]
    far = np.hypot(x, y)
    keep = np.clip((iris.max(2) - .82) / .1, 0, 1)[..., None]            # the painted highlights stay as they are
    ring = np.exp(-((far - .95) / .10) ** 2)[..., None]
    inner = np.exp(-((far - .60) / .09) ** 2)[..., None]                  # just outside the pupil
    new = iris * (1 - .75 * ring) * (1 + .15 * inner) + np.array([.02, .11, .10]) * inner * np.clip(gaussian_filter(iris.sum(2), 6)[..., None] / .30, 0, 1)
    c[half:, :half] = new * (1 - keep) + iris * keep
    c[:half, half:] *= (1 - .42 * np.clip((far - .45) / .55, 0, 1) ** 2)[..., None] * [1, .985, .97]
    return np.clip(c, 0, 1)


def smaller(raw, levels):
    """Drop the largest levels of a packed BC7 texture. They are stored last."""
    size = struct.unpack_from("<I", raw)[0]
    data = next(b.data for b in preview.resource(raw[:size]) if b.typ == b"DATA")
    head, at = bytearray(raw[:size]), raw[:size].index(data)
    w, h = struct.unpack_from("<HH", data, 20)
    cut = sum((w >> i) * (h >> i) for i in range(levels))
    struct.pack_into("<HH", head, at + 20, w >> levels, h >> levels)
    head[at + 27] = data[27] - levels
    return bytes(head) + raw[size:len(raw) - cut]
