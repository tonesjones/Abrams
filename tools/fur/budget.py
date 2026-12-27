"""Spend triangles where they are seen. enrich.py calls this; nothing here runs on its own.

Draws the posed coat from all around, with every tuft in its own number, and counts the pixels each one
covers. Tufts that never show are dropped. The most visible ones keep 7 triangles and three tips; the
others become a single pointed blade of 3.
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from refine import carry

# clips that between them raise, lower, bend and stretch everything
POSES = (("primary_stand_idle", 0), ("primary_run_n", .3), ("primary_run_n", .7), ("ui_pose", 0), ("ability_charge", .5),
         ("ability_leap_smash", .3), ("melee_quick_1", .4), ("reload_run_round", .5), ("slide_forward", .5))
WIDTH, PIXELS = 150.0, 900       # inches across a picture, and its size: 6 pixels to the inch
TILTS = (-35, .3), (0, 1.0), (22, 1.5), (60, .5)      # camera height in degrees, and what a pixel counts from there
DROP = .14                       # share of the tufts to leave out: the least visible, with under 1% of the pixels
CLOSE_UP = 8.0                   # how much more a pixel of that fur counts when the 7 triangles are given out
BEHIND = 3.0                     # the player looks at his back all match


def painter():
    import numba

    @numba.njit(cache=True, nogil=True)
    def fill(P, F, own, Z, I):
        H, W = Z.shape
        for q in range(len(F)):
            a, b, c = F[q]
            ax, ay, az = P[a]
            bx, by, bz = P[b]
            cx, cy, cz = P[c]
            A = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            if A >= -1e-9:                                 # faces away: the game does not draw it
                continue
            for y in range(max(0, int(min(ay, by, cy))), min(H - 1, int(max(ay, by, cy)) + 1) + 1):
                for x in range(max(0, int(min(ax, bx, cx))), min(W - 1, int(max(ax, bx, cx)) + 1) + 1):
                    px, py = x + .5, y + .5
                    u = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / A
                    v = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / A
                    t = 1 - u - v
                    if u < 0 or v < 0 or t < 0:
                        continue
                    z = u * az + v * bz + t * cz
                    if z > Z[y, x]:
                        Z[y, x], I[y, x] = z, own[q]
    return fill


def visible(coat, solids, abrams):
    """Weighted pixels each tuft covers over all poses and views. `solids` are (position, weights, faces) that hide fur."""
    fill, n = painter(), len(coat.p)
    faces = [coat.f.reshape(-1, 3) + np.repeat(np.arange(n), 7)[:, None] * 9]
    own, start = [np.repeat(np.arange(n), 7)], n * 9
    for p, _, f in solids:
        faces.append(f + start)
        own.append(np.full(len(f), n))
        start += len(p)
    faces, own = np.concatenate(faces).astype(np.int64), np.concatenate(own)
    weights = np.repeat(coat.w, 9, 0)

    def one(pose):
        move, total = abrams.pose(*pose) @ np.linalg.inv(abrams.bind), np.zeros(n)
        p = np.concatenate([carry(coat.p.reshape(-1, 3), weights, move)] + [carry(q, w, move) for q, w, _ in solids])
        p = p - (p.min(0) + p.max(0)) / 2
        for tilt, worth in TILTS:
            for turn in range(0, 360, 45):
                a, e = np.radians(turn), np.radians(tilt)
                view = np.array([np.cos(a) * np.cos(e), np.sin(a) * np.cos(e), np.sin(e)])
                right = np.array([-np.sin(a), np.cos(a), 0])
                up, s = np.cross(view, right), PIXELS / WIDTH
                screen = np.stack([p @ right * s + PIXELS / 2, PIXELS / 2 - p @ up * s, p @ view], 1)
                depth, image = np.full((PIXELS, PIXELS), -1e9), np.full((PIXELS, PIXELS), n, np.int64)
                fill(screen, faces, own, depth, image)
                total += np.bincount(image.reshape(-1), minlength=n + 1)[:n] * worth * (BEHIND if 135 <= turn <= 225 else 1)
        return total
    with ThreadPoolExecutor(4) as pool:
        return sum(pool.map(one, POSES))


def share_out(seen, triangles, face, brow):
    """Which tufts stay, and which of those keep all 7 triangles, for a total of `triangles`.
    `face` marks fur that the menus show close up, where single blades look like scales. It comes first.
    All of `brow` does: its fringe hangs over the eyes, where single blades look sparse."""
    keep = np.flatnonzero((seen > np.quantile(seen, DROP)) | (face & (seen > 0)) | brow)
    if len(keep) * 3 > triangles:
        keep = np.sort(keep[np.argsort(-seen[keep], kind="stable")[:triangles // 3]])
    full, rank = np.zeros(len(keep), bool), seen[keep] * np.where(brow[keep], 1e6, np.where(face[keep], CLOSE_UP, 1))
    full[np.argsort(-rank, kind="stable")[:max(0, (triangles - len(keep) * 3) // 4)]] = True
    return keep, full


def order(seen, seed=5):
    """A random order in which the distance models take tufts, the visible ones likelier to come first."""
    u = np.random.default_rng(seed).random(len(seen))
    return np.argsort(-u ** (1 / np.clip(seen / np.median(seen), .15, 4)), kind="stable")
