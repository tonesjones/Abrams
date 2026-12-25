"""Step 5: tidy the fur for close-ups, rebalance the head and arms, and shorten the tail.

    python tools/fur/refine.py            # refine the saved donor in place, no source model needed

compile.py applies the same step, so a full rebuild from the source model gives the same result.
All work here is in inches in Abrams' own space: x forward, y left, z up.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

import build_skin as B
import repair_mesh as R
from clips import Abrams
from finish import finish
from resource_io import read_resource

HEAD, HEAD_PIVOT = .90, np.array([-2.0, 0, 97.0])
ARM = 1.16                       # girth only; the joints and the hand on the gun stay put
CRUMPLED = .17                   # misfit from a flat tuft, as a share of its length
GAP, SPACING = .65, .60          # skin with no fur over it within GAP gets tufts this far apart
TUCK = .7                        # inches
# The tail's centre line (back, up) as fit.py bends it: CURL in inches, its start recovered from the saved mesh.
# Leave CURL alone when changing the length here, or a full rebuild shortens the tail twice.
TAIL = np.array([[18.80, 49.42], [25.50, 38.79], [32.68, 29.53], [40.16, 22.05], [49.61, 18.90], [58.66, 22.05],
                 [62.60, 29.92], [59.06, 36.61], [53.54, 36.61]])
TAIL_LENGTH = .78                # share of the old length; thickness and curl angles do not change
TAIL_REACH = 4.0                 # bones below tail_4 that carry the tail; the lowest ones hang limp in game
STRAND, STRAND_WIDTH = 7.0, 1.35  # inches, for the tufts that replace a crumpled one
LOOSE = .5                       # inches such a tuft may lift off the skin in a pose before it is shortened
POSES = ("ui_pose", 0), ("primary_run_n", .3), ("primary_run_n", .7), ("melee_quick_1", .4), ("primary_stand_idle", 0)
# tuft outline (across, along), the same card geometry.py cuts
CARD = np.array([[.05, 0], [.95, 0], [0, .42], [.34, .46], [.67, .40], [1, .44], [.10, .84], [.52, 1.0], [.90, .88]])
CARD_FACES = np.array([[0, 3, 2], [0, 1, 4], [0, 4, 3], [1, 5, 4], [2, 3, 6], [3, 4, 7], [4, 5, 8]])


def unit(v):
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-9)


def share(bones, weights, wanted):
    return (weights * np.isin(bones, wanted)).sum(1)


def rebalance(p, bones, weights, body):
    """Smaller head, thicker arms. Follows the skin weights, so there are no seams."""
    names, bind = body.names, body.bind
    p = p + share(bones, weights, [names.index("head")])[:, None] * (HEAD - 1) * (p - HEAD_PIVOT)
    for side in "LR":
        arm = [i for i, n in enumerate(names) if n.startswith((f"arm_upper_{side}", f"arm_lower_{side}"))]
        joints = [bind[names.index(f"{n}_{side}")][:3, 3] for n in ("arm_upper", "arm_lower", "hand")]
        near, best = p.copy(), np.full(len(p), 1e9)
        for a, b in zip(joints, joints[1:]):
            t = np.clip((p - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
            q = a + t[:, None] * (b - a)
            d = np.linalg.norm(p - q, axis=1)
            near[d < best], best = q[d < best], np.minimum(d, best)
        p = p + share(bones, weights, arm)[:, None] * (ARM - 1) * (p - near)
    return p


def shorten_tail(p, bones, weights, names):
    """Shorten the tail along its own curve and hang it from the upper, steadier tail bones."""
    chain = np.array([names.index(f"tail_{i}") for i in range(4, 14)] + [names.index("tail_end")])
    place = np.full(len(names), -1)
    place[chain] = range(len(chain))
    on = place[bones] >= 0
    tail = (weights * on).sum(1)
    along = (weights * on * place[bones]).sum(1) / np.maximum(tail, 1e-9)      # 0 at the hips, 10 at the tip
    knots = np.r_[0, np.cumsum(np.linalg.norm(np.diff(TAIL, axis=0), axis=1))]
    u = np.linspace(0, 1, 1001)
    curve = CubicSpline(knots / knots[-1], TAIL)(u)
    shrink = np.interp(u, [.08, .35], [0, 1])              # nothing moves where the tail joins the hips
    shrink = shrink * shrink * (3 - 2 * shrink)
    step = np.diff(curve, axis=0)
    size = np.linalg.norm(step, axis=1)
    shrink = shrink[1:] * (1 - TAIL_LENGTH) * size.sum() / (shrink[1:] * size).sum()
    shift = np.r_[np.zeros((1, 2)), -np.cumsum(step * shrink[:, None], 0)]
    move = np.stack([np.interp(along / 10, u, shift[:, k]) for k in (0, 1)], 1) * tail[:, None]
    p = p + np.stack([-move[:, 0], np.zeros(len(p)), move[:, 1]], 1)
    # weights: unchanged at the hips, then levelling off at TAIL_REACH
    share = np.zeros((len(p), len(names)))
    np.add.at(share, (np.arange(len(p))[:, None], bones), weights * ~on)
    level = TAIL_REACH * np.tanh(along / TAIL_REACH)
    low = np.floor(level).astype(int)
    share[np.arange(len(p)), chain[low]] += tail * (1 - level + low)
    share[np.arange(len(p)), chain[low + 1]] += tail * (level - low)
    top = np.argsort(-share, 1, kind="stable")[:, :4]
    w = np.take_along_axis(share, top, 1)
    return p, top, w / w.sum(1, keepdims=True)


class Skin:
    """The bare body surface under the fur."""

    def __init__(self, p, n, bones, weights, faces, count):
        self.p, self.n, self.faces, self.tree = p, n, faces, cKDTree(p)
        self.w = np.zeros((len(p), count), "f4")
        np.add.at(self.w, (np.arange(len(p))[:, None], bones), weights)

    def at(self, points, k=4):
        d, i = self.tree.query(points, k=k)
        w = 1 / (d + .05)
        w /= w.sum(1, keepdims=True)
        return unit((self.n[i] * w[..., None]).sum(1)), (self.w[i] * w[..., None]).sum(1), i


def flat_tufts(root, along, normal, length, width):
    """Clean tufts that leave the skin at a low angle and curl slightly back towards it."""
    along = unit(along - normal * (along * normal).sum(1, keepdims=True))
    across = np.cross(along, normal)
    u, v = CARD[:, 0] - .5, CARD[:, 1]
    lift = .05 + .26 * v - .12 * v * v
    p = (root[:, None] + across[:, None] * (u[None] * width[:, None])[..., None]
         + along[:, None] * (v[None] * length[:, None])[..., None]
         + normal[:, None] * (lift[None] * length[:, None] * (v > 0) + .04)[..., None])
    return p, unit(np.repeat(normal[:, None], 9, 1) + .15 * along[:, None])


def body_part(skin):
    """Skin vertices that carry fur: leaves out horns, claws and back spikes."""
    f, count = skin.faces, len(skin.p)
    label = connected_components(coo_matrix((np.ones(len(f) * 2), (np.r_[f[:, 0], f[:, 1]], np.r_[f[:, 1], f[:, 2]])),
                                            (count,) * 2))[1]
    _, weld = np.unique(skin.p.round(3), axis=0, return_inverse=True)
    pairs = np.c_[label, weld.reshape(-1) + label.max() + 1]
    size = pairs.max() + 1
    label = connected_components(coo_matrix((np.ones(len(pairs)), pairs.T), (size, size)))[1][label]
    return label == np.bincount(label).argmax()


def strands(skin, root, along, weight, length, width, rng):
    """Fill the footprint of each given tuft with staggered, tapered ones that follow the skin.

    A single flat tuft over 10 inches long leaves the curved back like a board, and its whole outline shows.
    Returns position, normal, weights and the number of the tuft each strand stands in for.
    """
    body = np.flatnonzero(body_part(skin))
    tree, out = cKDTree(skin.p[body]), []

    def ground(q, own):
        """Nearest skin that moves with this tuft, so it cannot jump to another limb."""
        d, i = tree.query(q, k=24)
        i = body[i]
        w = np.exp(-(d - d.min()) / .5) * (np.abs(skin.w[i] - own).sum(1) < 1.0) + 1e-9
        w /= w.sum()
        n = unit(w @ skin.n[i])
        return q - n * ((q - w @ skin.p[i]) @ n), n, w @ skin.w[i]

    for k in range(len(root)):
        rows, columns = max(1, round(length[k] / 4)), max(1, round(width[k] / .7))
        for row in range(rows):
            for column in range(columns):
                size = min(STRAND, length[k]) * rng.uniform(.75, 1.25)
                start = (row + rng.uniform(-.35, .35)) * max(length[k] - .8 * STRAND, 0) / max(rows - 1, 1)
                aside = ((column + .5 + rng.uniform(-.3, .3)) / columns - .5) * width[k]
                q, n, own = ground(root[k], weight[k])
                d = unit(along[k] - n * (along[k] @ n))
                q, n, own = ground(q + np.cross(d, n) * aside, own)
                steps = max(int(np.ceil(start)), 1)
                for _ in range(steps):
                    d = unit(d - n * (d @ n))
                    q, n, own = ground(q + d * max(start, 0) / steps, own)
                first = own
                d = unit(unit(d - n * (d @ n)) + np.cross(d, n) * rng.normal(0, .16))
                spine, normals = [q], [n]
                for _ in range(8):
                    d = unit(d - n * (d @ n))
                    q, n, own = ground(q + d * size / 8, own)
                    spine.append(q)
                    normals.append(n)
                spine, normals = np.array(spine), np.array(normals)
                v, at = CARD[:, 1], np.linspace(0, 1, 9)
                centre = np.stack([np.interp(v, at, spine[:, c]) for c in range(3)], 1)
                up = unit(np.stack([np.interp(v, at, normals[:, c]) for c in range(3)], 1))
                across = np.cross(d, up)
                wide = STRAND_WIDTH * rng.uniform(.75, 1.25) * np.interp(v, [0, .42, 1], [.4, 1, .5])
                lift = .3 + rng.uniform(1.8, 2.6) * np.sin(np.pi * .64 * v)       # the top of the coat around it
                out.append((centre + across * ((CARD[:, 0] - .5) * wide)[:, None] + up * lift[:, None],
                            unit(up + .15 * d), first, k))
    p, n, w, parent = (np.array(x) for x in zip(*out))
    return p, n, w, parent


def blunt_roots(p, n, weight, names, move):
    """Wide tufts on the shoulder blades whose square root end shows, with no fur lying over it in this pose."""
    root, count = p[:, :2].mean(1), len(p)
    wide = np.linalg.norm(p[:, 1] - p[:, 0], axis=1) > 1.3
    trunk = weight[:, [i for i, x in enumerate(names) if x.startswith(("spine", "clavicle", "arm_upper"))]].sum(1)
    blade = wide & (trunk > .6) & (root[:, 0] < -4) & (root[:, 2] > 66) & (root[:, 2] < 101)
    body = carry(p.reshape(-1, 3), np.repeat(weight, 9, 0), move).reshape(-1, 9, 3)
    f = body[:, CARD_FACES]
    mix = np.array([[1, 1, 1], [4, 1, 1], [1, 4, 1], [1, 1, 4]]) / np.array([[3], [6], [6], [6]])
    cover = np.einsum("sk,tfkc->tfsc", mix, f).reshape(-1, 3)
    owner = np.repeat(np.arange(count), 28)
    tree, found = cKDTree(cover), []
    for k in np.flatnonzero(blade):
        out = unit(np.einsum("ij,j->i", np.einsum("k,kij->ij", weight[k], move)[:3, :3], n[k].mean(0)))
        ends = body[k, 0] + (body[k, 1] - body[k, 0]) * np.array([[.2], [.5], [.8]])
        open_ = 0
        for q in ends:
            near = np.array(tree.query_ball_point(q, 3.0))
            near = near[owner[near] != k]
            away = cover[near] - q
            above = away @ out
            aside = np.sqrt(np.maximum((away ** 2).sum(1) - above ** 2, 0))
            open_ += not ((above > .1) & (aside < .55)).any()
        if open_:
            found.append(k)
    return np.array(found, int)


def orient(p, faces, normals):
    """Wind each tuft so that its front is the side its normals are on."""
    c = np.cross(p[np.arange(len(p))[:, None], faces[..., 1]] - p[np.arange(len(p))[:, None], faces[..., 0]],
                 p[np.arange(len(p))[:, None], faces[..., 2]] - p[np.arange(len(p))[:, None], faces[..., 0]]).sum(1)
    away = (c * normals.mean(1)).sum(1) < 0
    faces[away] = faces[away][:, :, ::-1]
    return faces


def card_uv(uv):
    """Texture coordinates for CARD on the same colour tiles as the given tufts."""
    return (np.floor(uv.mean(1) * 8)[:, None] + .03 + .94 * np.stack([CARD[:, 0], 1 - CARD[:, 1]], 1)) / 8


def misfit(p):
    """How far each tuft is from any flat, evenly stretched tuft, relative to its length."""
    basis = np.c_[CARD, CARD[:, 1] ** 2, np.ones(9)]
    keep = np.eye(9) - basis @ np.linalg.pinv(basis)
    mirrored = np.c_[1 - CARD[:, 0], basis[:, 1:]]
    other = np.eye(9) - mirrored @ np.linalg.pinv(mirrored)
    r = np.minimum(*(np.linalg.norm(np.einsum("ij,njk->nik", m, p), axis=2).max(1) for m in (keep, other)))
    return r / (np.linalg.norm(p[:, 6:].mean(1) - p[:, :2].mean(1), axis=1) + .3)


def carry(points, weight, move):
    """Points moved by the blended bone matrices."""
    m = np.einsum("vk,kij->vij", weight, move)
    return np.einsum("vij,vj->vi", m[:, :3, :3], points) + m[:, :3, 3]


def mouth_lining(detail, head):
    """Add a dark wall behind the teeth. Without it, shoulder fur shows through the smile."""
    across, up = np.meshgrid(np.linspace(-1, 1, 17), np.linspace(-1, 1, 9))
    y, z = across.ravel() * 9.2, 98.4 + up.ravel() * 6.6
    x = 7.0 + 9.3 * (1 - np.abs(across.ravel() * .98) ** 5) ** .5 - 1.0 * up.ravel() ** 2
    p, i = np.stack([x, y, z], 1), np.arange(9 * 17).reshape(9, 17)
    a, b, c, d = (q.ravel() for q in (i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]))
    f = np.r_[np.c_[a, b, c], np.c_[a, c, d]]
    n = np.zeros_like(p)
    face = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    if face[:, 0].mean() < 0:
        f, face = f[:, ::-1], -face
    for k in range(3):
        np.add.at(n, f[:, k], face)
    # the empty quarter of the detail texture, painted by polish.py
    uv = np.stack([.75 + .22 * across.ravel(), .75 - .22 * up.ravel()], 1)
    bones, weights = np.full((len(p), 4), head), np.tile([1.0, 0, 0, 0], (len(p), 1))
    new = [p, unit(n), bones, weights, uv, f + len(detail[0])]
    return [np.concatenate([old, add]) for old, add in zip(detail, new)]


def bare_spots(skin, fur, fur_weight, names, rng, moves):
    """Evenly spread points on neck, shoulder and torso skin that shows bare in any of the poses.

    Returns position, normal and weights, taken from the triangle each point is on: at rest the
    neck skin is folded and the chin presses against it, so nearest-vertex lookups mix the layers.
    """
    f = skin.faces
    main = body_part(skin)
    head = skin.w[:, names.index("head")]
    trunk = skin.w[:, [i for i, n in enumerate(names)
                       if n.startswith(("spine", "neck", "clavicle", "arm_upper", "pelvis"))]].sum(1)
    ok = main & (trunk > .1) & (head < .9) & (skin.p[:, 2] > 45)
    f = f[ok[f].all(1)]
    a, b, c = skin.p[f[:, 0]], skin.p[f[:, 1]], skin.p[f[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    k = rng.choice(len(f), int(area.sum() * 12), p=area / area.sum())
    u, v = rng.random((2, len(k), 1))
    flip = u + v > 1
    u, v = np.where(flip, 1 - u, u), np.where(flip, 1 - v, v)
    mix = lambda x: x[f[k, 0]] * (1 - u - v) + x[f[k, 1]] * u + x[f[k, 2]] * v
    points, normal, weight = mix(skin.p), unit(mix(skin.n)), mix(skin.w)
    bare = np.zeros(len(points), bool)
    for move in moves:
        posed, out = carry(points, weight, move), unit(carry(normal, weight, move * [1, 1, 1, 0]))
        cover = carry(fur, fur_weight, move)
        away = cover[cKDTree(cover).query(posed, k=48, workers=-1)[1]] - posed[:, None]
        above = np.einsum("vkj,vj->vk", away, out)
        aside = np.sqrt(np.maximum((away ** 2).sum(2) - above ** 2, 0))
        bare |= ~((above > .1) & (above < 3) & (aside < GAP)).any(1)
    points, normal, weight = points[bare], normal[bare], weight[bare]
    chosen, tree = np.ones(len(points), bool), cKDTree(points)
    for i in range(len(points)):
        if chosen[i]:
            near = tree.query_ball_point(points[i], SPACING)
            chosen[near] = False
            chosen[i] = True
    return points[chosen], normal[chosen], weight[chosen]


def refine(skin, detail, fur, horns):
    """Each mesh is [position, normal, bones, weights, uv, faces]. Returns the same, refined."""
    body, rng = Abrams(), np.random.default_rng(11)
    names, count = body.names, len(body.names)
    skin, fur = list(skin), list(fur)
    for m in skin, fur:
        m[0], m[2], m[3] = shorten_tail(m[0], m[2], m[3], names)
    # look the skin up on the shape before it changes: the thicker arms come close to the flanks
    before, old = Skin(skin[0], skin[1], skin[2], skin[3], skin[5], count), fur[0].reshape(-1, 9, 3)
    detail = mouth_lining(detail, names.index("head"))
    moved = [[rebalance(m[0], m[2], m[3], body), *m[1:]] for m in (skin, detail, fur, *horns)]
    skin, detail, fur, horns = moved[0], moved[1], moved[2], moved[3:]
    surface = Skin(skin[0], skin[1], skin[2], skin[3], skin[5], count)

    p, n, uv = (fur[i].reshape(-1, 9, k).copy() for i, k in ((0, 3), (1, 3), (4, 2)))
    faces = fur[5].reshape(-1, 7, 3) - np.arange(len(p))[:, None, None] * 9
    root, tip = p[:, :2].mean(1), p[:, 6:].mean(1)
    length, width = np.linalg.norm(tip - root, axis=1), np.linalg.norm(p[:, 1] - p[:, 0], axis=1)
    normal, weight, _ = before.at(old[:, :2].mean(1))
    own = np.zeros((len(p) * 9, count), "f4")
    np.add.at(own, (np.arange(len(own))[:, None], fur[2]), fur[3])
    own = own.reshape(-1, 9, count)[:, :2].mean(1)
    wrong = np.abs(own - weight).sum(1) > .9
    weight[wrong] = own[wrong]
    # average the skin along the tuft, ignoring any part that lies against another limb
    along_skin = before.at(old.reshape(-1, 3))[1].reshape(-1, 9, count)
    same = np.abs(along_skin - weight[:, None]).sum(2) < .9
    weight = (weight + (along_skin * same[..., None]).sum(1) / np.maximum(same.sum(1), 1)[:, None])
    weight /= weight.sum(1, keepdims=True)
    tree = cKDTree(root)
    near = tree.query(root, k=16)[1]
    along = unit(unit(tip - root)[near].mean(1))

    bad = (misfit(p) > CRUMPLED) & (weight[:, names.index("head")] < .9)
    size = np.median(length[near], 1), np.median(width[near], 1).clip(.9, 2.6)
    flat, _ = flat_tufts(root, along, normal, *size)
    # beside a back spike the normal is the spike's, and would stand the tuft on end
    bad &= (unit(flat[:, 7] - root) * unit(tip - root)).sum(1) > .7
    grow = np.random.default_rng(12)
    moves = [body.pose(*pose) @ np.linalg.inv(body.bind) for pose in POSES]
    keep = np.flatnonzero(~bad)
    colours, tiles = cKDTree(root[keep]), uv[keep]

    def cover_with(roots, along_, weight_, length_, width_):
        """New strands, coloured like the nearest fur, appended to the coat."""
        nonlocal p, n, uv, faces, weight, along
        sp, sn, sw, parent = strands(surface, roots, along_, weight_, length_, width_, grow)
        off = lambda pts, move: cKDTree(carry(surface.p, surface.w, move)).query(
            carry(pts.reshape(-1, 3), np.repeat(sw, 3, 0), move))[0].reshape(-1, 3)
        rest = off(sp[:, 6:], np.tile(np.eye(4), (count, 1, 1)))
        for _ in range(5):                                 # pull in any that lift off when a joint bends
            loose = np.any([off(sp[:, 6:], move) > np.minimum(rest + LOOSE, 3.4) for move in moves], (0, 2))
            base = sp[loose, :2].mean(1, keepdims=True)
            sp[loose] = base + (sp[loose] - base) * .7
        p, n, weight, along = np.r_[p, sp], np.r_[n, sn], np.r_[weight, sw], np.r_[along, along_[parent]]
        uv = np.r_[uv, card_uv(tiles[colours.query(sp[:, :2].mean(1))[1]])]
        faces = np.r_[faces, np.tile(CARD_FACES, (len(sp), 1, 1))]
        return len(sp)

    lost = root[bad], along[bad], weight[bad], size[0][bad], size[1][bad]
    p, n, uv, faces, weight, along = (a[keep] for a in (p, n, uv, faces, weight, along))
    added = cover_with(*lost)
    print(f"  replaced {bad.sum()} crumpled tufts of {len(bad)} with {added} strands")
    blunt = blunt_roots(p, n, weight, names, moves[-1])
    added = cover_with(p[blunt, :2].mean(1) - 2.5 * along[blunt], along[blunt], weight[blunt],
                       np.full(len(blunt), 1.5 * STRAND), np.linalg.norm(p[blunt, 1] - p[blunt, 0], axis=1))
    print(f"  covered {len(blunt)} blunt roots on the shoulder blades with {added} strands")
    root, tip = p[:, :2].mean(1), p[:, 6:].mean(1)
    length, width = np.linalg.norm(tip - root, axis=1), np.linalg.norm(p[:, 1] - p[:, 0], axis=1)

    move = moves[0]
    cover = np.concatenate([p, p[np.arange(len(p))[:, None, None], faces].mean(2)], 1)
    spots, sn, sw = bare_spots(surface, cover.reshape(-1, 3), np.repeat(weight, 16, 0), names, rng, moves)
    i = cKDTree(carry(root, weight, move)).query(carry(spots, sw, move), k=12)[1]
    out = spots * [1, 1, 0]
    sd = unit(unit(along[i].mean(1)) + .8 * (np.array([0, 0, -1.0]) + .5 * unit(out)))
    sd = unit(sd + .32 * rng.normal(size=sd.shape))        # uneven, or they read as roof shingles
    sp, snn = flat_tufts(spots, sd, sn, np.clip(np.median(length[i], 1), 3.2, 4.6) * rng.uniform(.65, 1.3, len(spots)),
                         np.clip(np.median(width[i], 1), .8, 1.2) * rng.uniform(.7, 1.2, len(spots)))
    sp += sn[:, None] * (rng.uniform(0, .35, len(spots))[:, None] * CARD[:, 1])[..., None]
    suv = card_uv(uv[i[:, 0]])
    print(f"  added {len(spots)} tufts to bare skin")
    p, n, uv = np.r_[p, sp], np.r_[n, snn], np.r_[uv, suv]
    faces = np.r_[faces, np.tile(CARD_FACES, (len(spots), 1, 1))]
    weight = np.r_[weight, sw]

    # with the gun arm raised, some shoulder tufts reach into the corner of his mouth
    head = names.index("head")
    local = carry(carry(p.reshape(-1, 3), np.repeat(weight, 9, 0), moves[0]),
                  np.eye(count)[np.full(len(p) * 9, head)], np.linalg.inv(moves[0])).reshape(-1, 9, 3)
    side = np.abs(local[..., 1])
    wall = 7.0 + 9.3 * (1 - np.minimum(side / 9.2 * .98, 1) ** 5) ** .5 - 1.0   # mouth_lining's shape
    inside = ((local[..., 0] > wall) & (local[..., 0] < 18.5) & (side > 3) & (side < 9.2)
              & (local[..., 2] > 94) & (local[..., 2] < 104.5)).any(1) & (weight[:, head] < .5)
    base = p[inside, :2].mean(1, keepdims=True)
    p[inside] = base + (p[inside] - base) * [[[.5]]]
    print(f"  shortened {inside.sum()} tufts that reached into the mouth")

    # One set of weights per tuft: it turns with the skin at its root and can no longer fold.
    top = np.argsort(-weight, 1)[:, :4]
    w = np.take_along_axis(weight, top, 1).astype(float)
    w /= w.sum(1, keepdims=True)
    faces = orient(p, faces, n) + np.arange(len(p))[:, None, None] * 9
    # the belly folds outward in a run: tuck its skin, which is all under fur, further in
    z, front = skin[0][:, 2], skin[0][:, 0]
    trunk = share(skin[2], skin[3], [i for i, x in enumerate(names) if x.startswith(("spine", "pelvis"))])
    tuck = TUCK * np.interp(z, [42, 50, 78, 86], [0, 1, 1, 0]) * np.interp(front, [0, 5], [0, 1]) * trunk
    skin = [skin[0] - skin[1] * tuck[:, None], *skin[1:]]
    fur = [p.reshape(-1, 3), n.reshape(-1, 3), np.repeat(top, 9, 0), np.repeat(w, 9, 0), uv.reshape(-1, 2),
           faces.reshape(-1, 3)]
    skin, detail, fur = finish(skin, detail, fur, Skin(*skin[:4], skin[5], count), names, body)
    return skin, detail, fur, horns


def saved_meshes(path, refined=False):
    """Every mesh of a saved donor as (name, stock meshes it replaces, [(material, mesh), ...])."""
    blocks, index = read_resource(path)[2], {n: i for i, n in enumerate(Abrams().names)}
    recipe = B.block_value(blocks, b"CTRL")
    if recipe.get("refined") and not refined:
        raise SystemExit(f"{path} is already refined; restore the unrefined one from git first")
    for entry in recipe["meshes"]:
        mesh, parts = entry["mesh"], []
        data = B.kv3_read_block(blocks[mesh["m_nDataBlock"]].data).value
        local = np.array([index[str(b)] for b in entry["bones"]])
        for call, vb, ib in zip(data["m_sceneObjects"][0]["m_drawCalls"], mesh["m_vertexBuffers"], mesh["m_indexBuffers"]):
            v = R.decode_vertices(blocks, vb)
            half = vb["m_inputLayoutFields"][1]["m_Format"] == 34
            uv = v[:, 12:16].copy().view("<f2" if half else "<i2").astype(float) / (1 if half else 32767)
            parts.append((str(call["m_material"].value).rpartition("/")[2].removesuffix(".vmat"),
                          [v[:, :12].copy().view("<f4").astype(float),
                           R.unpack_frames(v[:, 16:20].copy().view("<u4")[:, 0].astype(np.int64))[0],
                           local[v[:, 20:24].astype(int)], v[:, 24:28] / 255.0, uv,
                           R.decode_indices(blocks, ib).reshape(-1, 3).astype(np.int64)]))
        yield str(mesh["m_Name"]), [str(h) for h in entry["hosts"]], parts


def join(meshes):
    start = np.cumsum([0] + [len(m[0]) for m in meshes])
    return [np.concatenate([m[i] for m in meshes]) for i in range(5)] + [
        np.concatenate([m[5] + s for m, s in zip(meshes, start)])]


def main():
    import compile as C
    path = C.OUT / "donor.vmdl_c"
    saved = {name: (hosts, parts) for name, hosts, parts in saved_meshes(path)}
    body, face = saved["body0"][1], saved["face"][1]
    skin, detail, fur, horns = refine(body[0][1], face[0][1], join([m for _, m in body[1:]]), [m for _, m in face[1:]])
    guns = [(name, hosts, parts) for name, (hosts, parts) in saved.items() if name.startswith("gun")]
    C.write_donor(guns, skin, detail, fur, [(name, m) for (name, _), m in zip(face[1:], horns)])


if __name__ == "__main__":
    main()
