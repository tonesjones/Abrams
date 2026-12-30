"""Step 10: make the smile his own. Runs after shape.py and smile.py, on the same finished rich donor.

    python tools/fur/expression.py                     # everything below, on model_work/rich/donor.vmdl_c, in place
    python tools/fur/expression.py brows               # only some parts: brows, asymmetry, polish
    python tools/build_skin.py --skin rich

- brows: the inner ends of the brows come down and in a little, so they agree with the smile instead of looking worried.
- asymmetry: one mouth corner (SIDE) rises higher, a small dimple dents the cheek just outside it, and the cheek and
  lower lid on that side push up further, so that eye squints more. The other brow lifts a little, as in the portrait.
- polish: the fur below each lower lid slides up over the bare lid's outer edge, across the face and not into it, so
  the lid reads as a narrower band. The fur round the mouth is left alone: its gaps are too few strands, not strands
  in the wrong place, and moving it only sank fur into the muzzle.

Like smile.py it runs once: to change a setting, restore `model_work/rich/donor.vmdl_c` from git first.
Units are inches in Abrams' own space: x forward, y left, z up. The eyeballs, horns, glow and pistol do not move.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import numpy as np
from finish import EYES, ramp
from smile import DONOR, EYEBALL, gauss, moved, rewrite

PARTS = ("brows", "asymmetry", "polish")
# brows: the inner end of each brow, above the inside corner of the eye
BROW = np.array([15.4, 1.9, 115.2])
BROW_SIZE = 2.1
BROW_MOVE = np.array([.25, -.22, -1.10])       # forward, towards the middle, down
BROW_OUTER = np.array([14.2, 5.2, 115.6])       # the outer end lifts a little, so the brow tilts down to the middle
BROW_OUTER_MOVE = np.array([0, 0, .30])
BROW_LIFT = np.array([14.8, 4.4, 115.4])       # the whole brow opposite SIDE lifts, over the wider eye
BROW_LIFT_SIZE, BROW_LIFT_MOVE = 3.4, np.array([.10, .05, .50])
# asymmetry, on one side only: where smile.py left the corner and the cheek, given for his left
SIDE = -1                                      # 1 his left, -1 his right, which is the viewer's left as in the portrait
CORNER = np.array([16.9, 7.8, 99.4])
CORNER_SIZE = 2.8
CORNER_MOVE = np.array([-.20, .30, 1.45])       # the left corner rises this much further
DIMPLE = np.array([16.3, 8.9, 99.6])           # just outside the raised corner
DIMPLE_SIZE = .75
DIMPLE_DEPTH = .45                             # inches into the cheek
CHEEK = np.array([15.5, 6.3, 105.0])
CHEEK_SIZE = 3.2
CHEEK_MOVE = np.array([.20, .05, .60])
SQUINT = 10.0                                  # degrees more turn for the left lower lid
LID_INNER, LID_REACH, LID_CLEAR = (-2.4, .3), (3.8, 5.8), 3.0     # as in smile.py
# polish
LID_BAND = 3.4, 3.8, 4.4, 6.0                  # inches from the eye's centre: fur from the band's edge outwards moves
LID_CREEP = .40                                # inches up towards the eye at the band's edge, in the face's plane


def brows(p):
    q = np.zeros_like(p)
    for s, eye in zip((1, -1), EYES):
        flip = np.array([1, s, 1])
        mine = ramp(s * p[:, 1], -.4, .6)
        clear = ramp(np.linalg.norm(p - eye, axis=1), EYEBALL, 3.6)
        q += (mine * clear * gauss(p, BROW * flip, BROW_SIZE))[:, None] * BROW_MOVE * flip
        q += (mine * clear * gauss(p, BROW_OUTER * flip, BROW_SIZE))[:, None] * BROW_OUTER_MOVE
        if s != SIDE:
            q += (mine * clear * gauss(p, BROW_LIFT * flip, BROW_LIFT_SIZE))[:, None] * BROW_LIFT_MOVE * flip
    return q


def asymmetry(p, lids=True):
    """Moves for one side, worked out on his left and mirrored to SIDE. The dimple pushes back along the face's
    outward direction there."""
    p = p * [1, SIDE, 1]
    eye = EYES[0]
    rel, d = p - eye, np.linalg.norm(p - eye, axis=1)
    mine = ramp(p[:, 1], -.4, .6)
    clear = ramp(d, EYEBALL, 3.6)
    out = np.array([.55, .83, .05]) / np.linalg.norm([.55, .83, .05])           # the cheek faces forward and out there
    q = (mine * clear)[:, None] * (gauss(p, CORNER, CORNER_SIZE)[:, None] * CORNER_MOVE +
                                   gauss(p, CHEEK, CHEEK_SIZE)[:, None] * CHEEK_MOVE -
                                   gauss(p, DIMPLE, DIMPLE_SIZE)[:, None] * DIMPLE_DEPTH * out)
    if lids:
        w = mine * ramp(rel[:, 1], *LID_INNER) * ramp(rel[:, 0], -.6, .8) * (1 - ramp(d, *LID_REACH)) * (1 - ramp(rel[:, 2], -.9, .5))
        a = np.radians(SQUINT) * w * np.minimum(1, LID_CLEAR / np.maximum(d, 1e-9))
        x, z = rel[:, 0] * np.cos(a) - rel[:, 2] * np.sin(a), rel[:, 0] * np.sin(a) + rel[:, 2] * np.cos(a)
        q += np.stack([x, rel[:, 1], z], 1) - rel
    return q * [1, SIDE, 1]


def field(p, parts=PARTS, lids=True, keep_eyes=False):
    q = p.copy()
    if "brows" in parts:
        q += brows(p)
    if "asymmetry" in parts:
        q += asymmetry(p, lids=lids)
    if keep_eyes:
        near = np.zeros(len(p), bool)
        for eye in EYES:
            near |= np.linalg.norm(p - eye, axis=1) <= EYEBALL
        q[near] = p[near]
    return q


def polish(p):
    """Fur only, after the field: no stretch to carry normals through. Slides in y and z only, so fur on the front of
    the face moves across it instead of sinking towards the eye's centre, which is inside the head."""
    q = p.copy()
    for s, eye in zip((1, -1), EYES):
        rel, d = p - eye, np.linalg.norm(p - eye, axis=1)
        a, b, c, e = LID_BAND
        w = ramp(s * p[:, 1], -.4, .6) * ramp(d, a, b) * (1 - ramp(d, c, e)) * (1 - ramp(rel[:, 2], -.6, .2)) * ramp(rel[:, 0], -.5, .8)
        across = rel * [0, 1, 1]
        q -= (w * LID_CREEP)[:, None] * across / np.maximum(np.linalg.norm(across, axis=1), 1e-9)[:, None]
    return q


def main(parts):
    def move(p, n, t, about):
        detail = about["material"] == "sully_fur_detail"
        q, n, t = moved(p, n, t, f=field, parts=parts, lids=not detail, keep_eyes=detail)
        if "polish" in parts and about["material"] == "sully_fur_fur":
            q = polish(q)
        return q, n, t
    rewrite(DONOR, "expression", move, after="smile")


if __name__ == "__main__":
    chosen = tuple(sys.argv[1:]) or PARTS
    if set(chosen) - set(PARTS):
        raise SystemExit(f"parts: {', '.join(PARTS)}")
    main(chosen)
