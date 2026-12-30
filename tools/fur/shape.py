"""Step 8: the portrait's head. A long face that gets wider all the way down to a big jaw, and a deep, open grin.

    git checkout 4fca099 -- model_work/rich/donor.vmdl_c    # v1.0.4's face: the three steps below each run once
    python tools/fur/shape.py
    python tools/fur/smile.py
    python tools/fur/expression.py
    python tools/build_skin.py --skin rich

Works on the finished rich donor, so the coat is not grown again: one smooth field moves the skin, its fur and the mouth.

- width: the temples and cheeks beside the eyes fill out and the jowls under the mouth widen, so the outline is one
  slope from the brow to the jaw instead of a ball under a narrow forehead.
- jaw: everything under the lips' parting line drops, most in the middle, so the mouth opens into a deep curve.
  The chin drops further and comes forward.
- teeth: the lower row stands up out of the lip, and the tongue sinks out of sight behind it.

Only points that hang on his head or face bones move, so the chest and shoulders behind his chin stay put.
Units are inches in Abrams' own space: x forward, y left, z up.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import numpy as np
from finish import EYES, ramp
from scipy.interpolate import PchipInterpolator
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from smile import DONOR, moved, rewrite

# how far the sides move out, by height
WIDTH = PchipInterpolator([84, 88, 92, 95, 99, 102, 105, 108, 111, 114, 117],
                          [2.4, 2.9, 3.0, 2.5, 1.3, .2, .2, 1.6, 2.4, 1.3, .3])
SIDE = 4.5, 9.0                  # inches from the middle of the face where the sides start to move, and move fully
PARTING = 99.65, .0086, 2.76     # height of the line between the lips: at the middle, and how it rises to the corners
CORNER = 7.9                     # inches from the middle to the mouth's corners
OPEN = 1.6                       # inches the lower lip drops at the middle
CHIN_DROP, CHIN_OUT = 2.0, 1.1   # inches the chin moves further down, and forward
TEETH = .40                      # share of the lip's drop that the lower teeth follow
TONGUE = 1.1                     # inches the tongue sinks below the lip's own drop
LINING = 1.2                     # inches the foot of the dark wall comes forward, to keep neck fur out of the open mouth


def opening(y):
    return OPEN * np.maximum(1 - np.abs(y / CORNER) ** 2.6, 0) 


def field(p, hold=1.0, piece=None):
    """Where each point goes. `hold` is the share of a point's weight on the head and face bones.
    piece: None for skin and fur, or 0 upper mouth and eyes, 1 lower teeth and gums, 2 tongue, 3 the dark behind."""
    x, y, z = p.T
    q = p.copy()
    side = np.abs(y)
    front = ramp(x, 3, 8)
    parting = PARTING[0] + PARTING[1] * np.minimum(side, 9.5) ** PARTING[2]
    below = 1 - ramp(z - parting, -.7, .7)
    if piece in (1, 2):
        q[:, 2] -= opening(y) * (TEETH if piece == 1 else 1) + (TONGUE if piece == 2 else 0)
        return q
    if piece == 0:
        return q
    q[:, 2] -= hold * front * opening(y) * below
    if piece == 3:
        q[:, 0] += LINING * (1 - ramp(z, 96, 100)) * (1 - ramp(side, 3.5, 6.5))
        return q
    chin = 1 - ramp(z, 90, 99)
    q[:, 2] -= hold * front * CHIN_DROP * chin
    q[:, 0] += hold * front * CHIN_OUT * chin
    clear = np.ones(len(p))
    for eye in EYES:
        clear *= ramp(np.linalg.norm(p - eye, axis=1), 3.4, 5.6)
    q[:, 1] += hold * np.sign(y) * WIDTH(np.clip(z, 84, 117)) * ramp(side, *SIDE) * clear * ramp(x, -6, 2)
    return q


def on_face(bones, weights):
    """The share of each point's weight on the head, jaw, lids and brows."""
    held = (bones == "head") | (bones == "jaw")
    for start in ("lid_", "brow_", "aboveeye", "forehead"):
        held |= np.char.startswith(bones, start)
    return (weights * held).sum(1)


def pieces(p, uv, faces):
    """Which piece of the mouth mesh each point is on (see field). Whole pieces, told apart by where they sit in the
    texture, so that no tooth is split."""
    pairs = np.vstack([faces[:, :2], faces[:, 1:], cKDTree(p).query_pairs(1e-3, output_type="ndarray")])
    part = connected_components(coo_matrix((np.ones(len(pairs)), pairs.T), (len(p),) * 2))[1]
    out = np.zeros(len(p), int)
    for i in np.unique(part):
        on = part == i
        u, v = np.median(uv[on], 0)
        out[on] = (3 if v > .5 else 0) if u > .5 else 1 if .285 < v < .5 else 2 if v < .11 else 0
    return out


def main():
    def move(p, n, t, about):
        if about["material"] != "sully_fur_detail":
            return moved(p, n, t, f=field, hold=on_face(about["bones"], about["weights"]))
        kind = pieces(p, about["uv"], about["faces"])
        print("  mouth: upper and eyes, lower teeth, tongue, dark:", np.bincount(kind, minlength=4))
        q, n, t = p.copy(), n.copy(), t.copy()
        for k in np.unique(kind):
            on = kind == k
            q[on], n[on], t[on] = moved(p[on], n[on], t[on], f=field, piece=k)
        return q, n, t
    rewrite(DONOR, "shape", move)


if __name__ == "__main__":
    main()
