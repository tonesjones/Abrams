"""Step 5b: break up the fur rows on the neck, flatten stray strands, and let the face move.

refine.py calls finish() last, on the shape the game sees. Units are inches in Abrams' own space.

Abrams' face bones sit inside his much smaller head, so they cannot carry Sully's face at full weight:
a turn that moves Abrams' eye by a fraction of an inch would throw Sully's across his head. Each
part therefore gets a small share of a bone, and the rest stays on the head. His eye bones are not
used at all: during the leap they turn by up to 180 degrees. The lids follow the same gaze.
"""
import numpy as np
from scipy.spatial import cKDTree

EYES = np.array([[12.2, 2.85, 110.65], [12.2, -2.85, 110.65]])
IRIS = .50                       # share of the lower lids' motion; moves the irises an inch at most
UPPER_LID, LOWER_LID = .45, .25
BROW = {"aboveeye_mid": .40, "forehead_mid": .25, "brow_mid": .12}
JAW = .30
ROWS = .55                       # how far a tuft slides along its own length, as a share of it
TILT = 2.6                       # inches the tip of a shoulder or nape strand may stand off the skin
HORN_TILT = 1.9                  # the same for the fur around the horns
TAIL_TILT = 2.4                  # and for the tail, whose far-away tufts are drawn over three times as wide
RAISED = ("ability_leap_smash", .3), ("ability_leap_hover_loop", 0), ("melee_quick_1", .4), ("primary_stand_idle", 0)
LIFT = .12                       # inches the irises stand off the eyeballs, so they can slide without sinking in
DETACHED = 1.6                   # inches; head fur rooted further from the skin than this floats


def ramp(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def face_weights(p, names):
    """Share of every face bone at points on the skin or in its fur, as {bone index: share}."""
    x, y, z = p.T
    out, front = {}, ramp(x, 7, 10.5)
    for side, eye in zip("LR", EYES):
        d = np.linalg.norm(p - eye, axis=1)
        near = front * (1 - ramp(d, 3.0, 4.6))
        own = ramp(y if side == "L" else -y, .1, 1.2)       # nothing crosses the bridge of the nose
        out[f"lid_upper_mid_{side}"] = UPPER_LID * near * own * ramp(z, 111.3, 112.6)
        out[f"lid_lower_mid_{side}"] = LOWER_LID * near * own * (1 - ramp(z, 108.4, 109.8))
        across = np.abs(y - 1.25 * eye[1])
        brow = front * own * ramp(z, 112.8, 114.4) * (1 - ramp(z, 116.2, 118.2)) * (1 - ramp(across, 3.2, 6.5))
        for bone, most in BROW.items():
            out[f"{bone}_{side}"] = most * brow
    lip = 97.6 + .055 * y * y                                # the smile rises towards its corners
    out["jaw"] = JAW * ramp(x, 5, 11) * (1 - ramp(z - lip, -1.6, .9)) * ramp(z, 87.5, 91.5) * (1 - ramp(np.abs(y), 5.5, 9))
    return {names.index(k): v for k, v in out.items()}


def share_out(bones, weights, extra, head):
    """Move part of the head's share to the face bones and keep the four largest."""
    total = np.zeros((len(bones), 4 + len(extra)))
    which = np.zeros(total.shape, int)
    which[:, :4], total[:, :4] = bones, weights
    on_head = np.where(bones == head, weights, 0).sum(1)
    for k, (bone, part) in enumerate(extra.items()):
        which[:, 4 + k], total[:, 4 + k] = bone, on_head * part
    taken = total[:, 4:].sum(1) / np.maximum(on_head, 1e-9)
    total[:, :4] = np.where(bones == head, weights * (1 - taken)[:, None], weights)
    top = np.argsort(-total, 1, kind="stable")[:, :4]
    # what does not fit in four influences goes back to the largest one, which is the head
    w = np.take_along_axis(total, top, 1)
    w[:, 0] += total.sum(1) - w.sum(1)
    return np.take_along_axis(which, top, 1), w


def detail_weights(m, names):
    """Eyes, teeth, gums, tongue and the wall behind them, told apart by their texture quarters."""
    p, n, bones, weights, uv, f = m
    head, jaw = names.index("head"), names.index("jaw")
    lids = [names.index(f"lid_lower_mid_{s}") for s in "LR"]
    iris = (uv[:, 0] < .5) & (uv[:, 1] > .5)
    lower = (uv[:, 0] < .5) & ((uv[:, 1] > .285) & (uv[:, 1] < .5) | (uv[:, 1] < .115))
    p = p.copy()
    for eye in EYES:
        mine = iris & (p[:, 1] * eye[1] > 0)
        p[mine] += LIFT * (p[mine] - eye) / np.linalg.norm(p[mine] - eye, axis=1, keepdims=True)
    extra = {lids[0]: iris * IRIS / 2, lids[1]: iris * IRIS / 2, jaw: lower * JAW}
    bones, weights = share_out(bones, weights, extra, head)
    print(f"  face: {iris.sum()} iris and {lower.sum()} lower-mouth vertices follow the face bones")
    return [p, n, bones, weights, uv, f]


def cover_raised_arms(p, n, uv, faces, full, surface, names, rng, moves):
    """Tufts for skin, mostly in the armpits, that refine.py's poses left bare."""
    from refine import CARD_FACES, bare_spots, card_uv, flat_tufts, unit
    cover = np.concatenate([p, p[np.arange(len(p))[:, None, None], faces].mean(2)], 1)
    at, up, weight = bare_spots(surface, cover.reshape(-1, 3), np.repeat(full, 16, 0), names, rng, moves)
    root = p[:, :2].mean(1)
    near = cKDTree(root).query(at, k=12)[1]
    # follow neighbours that move with this patch, not fur on the limb beside it
    same = np.exp(-3 * np.abs(full[near] - weight[:, None]).sum(2))
    along = unit(((p[:, 6:].mean(1) - root)[near] * same[..., None]).sum(1) + .25 * rng.normal(size=at.shape))
    q, m = flat_tufts(at, along, up, rng.uniform(2.4, 4.0, len(at)), rng.uniform(.8, 1.3, len(at)))
    colour = near[np.arange(len(at)), same.argmax(1)]
    print(f"  added {len(at)} tufts to skin that raised arms uncover")
    return (np.r_[p, q], np.r_[n, m], np.r_[uv, card_uv(uv[colour])],
            np.r_[faces, np.tile(CARD_FACES, (len(at), 1, 1))], np.r_[full, weight])


def finish(skin, detail, fur, surface, names, body):
    """`surface` is refine.Skin of the finished skin, `body` is clips.Abrams."""
    from refine import carry, orient, unit
    moves = [body.pose(*pose) @ np.linalg.inv(body.bind) for pose in RAISED]
    move = moves[-1]                                            # as he stands in a match
    rng, head = np.random.default_rng(21), names.index("head")
    p, n = fur[0].reshape(-1, 9, 3).copy(), fur[1].reshape(-1, 9, 3).copy()
    bones, weights = fur[2].reshape(-1, 9, 4)[:, 0], fur[3].reshape(-1, 9, 4)[:, 0]
    uv, faces = fur[4].reshape(-1, 9, 2), fur[5].reshape(-1, 7, 3) - np.arange(len(p))[:, None, None] * 9
    full = np.zeros((len(p), len(names)))
    np.add.at(full, (np.arange(len(p))[:, None], bones), weights)
    root, tip = p[:, :2].mean(1), p[:, 6:].mean(1)
    length, along = np.linalg.norm(tip - root, axis=1), unit(tip - root)
    gap, near = surface.tree.query(root)
    normal = surface.n[near]

    # rows: the source model laid the fur on the neck in level bands, so slide each tuft by a different amount
    nape = full[:, head] + full[:, names.index("neck_0")]
    on = ((nape > .5) & (root[:, 0] < 4) & (root[:, 2] > 90) & (np.abs(root[:, 1]) < 14)
          & (np.abs(root[:, 0] - 5) + np.abs(np.abs(root[:, 1]) - 7) > 4))              # leave the horns' collar alone
    pick = np.flatnonzero(on)
    twin = np.r_[pick, rng.choice(pick, len(pick) // 2, replace=False)]                   # fill the gaps this opens
    grown = np.arange(len(twin)) >= len(pick)
    q, a, o, size = p[twin].copy(), along[twin], normal[twin], length[twin]
    base = root[twin]
    turn = rng.normal(0, np.radians(11), len(twin))
    side = np.cross(o, a)
    rel = q - base[:, None]
    c, s = np.cos(turn)[:, None, None], np.sin(turn)[:, None, None]
    axis = o[:, None]
    rel = rel * c + np.cross(np.broadcast_to(axis, rel.shape), rel) * s + axis * (rel * axis).sum(2, keepdims=True) * (1 - c)
    rel *= rng.uniform(.72, 1.22, len(twin))[:, None, None]
    slide = a * (rng.uniform(-ROWS, ROWS, len(twin)) * size)[:, None] + side * rng.uniform(-.45, .45, len(twin))[:, None]
    moved = base + slide
    # keep each root as deep in the coat as it was
    def height(at, hint):
        d, i = surface.tree.query(at, k=6)
        w = 1 / (d + .05)
        w /= w.sum(1, keepdims=True)
        out = unit((surface.n[i] * w[..., None]).sum(1))
        return ((at - (surface.p[i] * w[..., None]).sum(1)) * out).sum(1), out
    h0, _ = height(base, o)
    h1, out = height(moved, o)
    moved -= out * (h1 - h0)[:, None]
    good = (out * o).sum(1) > .8                                # do not slide over an edge
    q[good] = (moved[:, None] + rel)[good]
    p[pick] = q[:len(pick)]
    extra = np.flatnonzero(grown & good)
    p, n = np.r_[p, q[extra]], np.r_[n, n[twin[extra]]]
    uv, faces, full = np.r_[uv, uv[twin[extra]]], np.r_[faces, faces[twin[extra]]], np.r_[full, full[twin[extra]]]
    print(f"  staggered {good[:len(pick)].sum()} tufts on the neck and added {len(extra)}")

    p, n, uv, faces, full = cover_raised_arms(p, n, uv, faces, full, surface, names, rng, moves)

    # shoulder strands whose tips stand clear of the coat when he stands
    root = p[:, :2].mean(1)
    posed, up = carry(surface.p, surface.w, move), carry(surface.n, surface.w, move * [1, 1, 1, 0])
    tree = cKDTree(posed)
    top = carry(root, full, move)
    arms = full[:, [i for i, x in enumerate(names) if x.startswith(("clavicle", "arm_upper", "scapula", "spine_3", "neck"))]].sum(1)
    shoulder = (arms > .4) & (full[:, head] < .5) & (top[:, 2] > 80)
    horns = (full[:, head] > .5) & (root[:, 2] > 104) & (np.abs(root[:, 1]) > 4.5) & (root[:, 0] < 9)
    tail = full[:, [i for i, x in enumerate(names) if x.startswith("tail_")]].sum(1) > .5
    limit = np.where(tail, TAIL_TILT, np.where(shoulder, TILT, np.where(horns, HORN_TILT, 99)))
    stand_off = lambda: tree.query(carry(p[:, 6:].mean(1), full, move))[0]
    count = 0
    for _ in range(5):
        stand = stand_off()
        high = np.flatnonzero(stand > limit)
        if not len(high):
            break
        count = max(count, len(high))
        o = surface.n[surface.tree.query(root[high])[1]]
        rel = p[high] - root[high][:, None]
        lift = (rel * o[:, None]).sum(2, keepdims=True)
        reach = np.linalg.norm(rel[:, 6:].mean(1), axis=1)
        drop = np.minimum((stand[high] - limit[high] + .15) / np.maximum(reach, .5), .5)
        share = np.clip((rel * unit(rel[:, 6:].mean(1))[:, None]).sum(2) / np.maximum(reach, .5)[:, None], 0, 1)
        p[high] = root[high][:, None] + rel - o[:, None] * (drop * reach)[:, None, None] * share[..., None] ** 1.3
        n[high] = unit(n[high] * .4 + o[:, None])
    stiff = stand_off() > limit + .3                            # too long and straight to lie down
    print(f"  laid down {count} raised strands, removed {stiff.sum()} that would not lie flat")

    loose = stiff | (full[:, head] > .5) & (surface.tree.query(p[:, :2].mean(1))[0] > DETACHED)
    print(f"  removed {(loose & ~stiff).sum()} tufts that floated beside the head")
    p, n, uv, faces, full = (v[~loose] for v in (p, n, uv, faces, full))

    order = np.argsort(-full, 1, kind="stable")[:, :4]
    w = np.take_along_axis(full, order, 1)
    w /= w.sum(1, keepdims=True)
    order, w = share_out(order, w, face_weights(p[:, :2].mean(1), names), head)
    faces = orient(p, faces.copy(), n) + np.arange(len(p))[:, None, None] * 9
    fur = [p.reshape(-1, 3), n.reshape(-1, 3), np.repeat(order, 9, 0), np.repeat(w, 9, 0), uv.reshape(-1, 2),
           faces.reshape(-1, 3)]
    b, w = share_out(skin[2], skin[3], face_weights(skin[0], names), head)
    return [skin[0], skin[1], b, w, *skin[4:]], detail_weights(detail, names), fur
