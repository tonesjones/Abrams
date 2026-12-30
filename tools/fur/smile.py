"""Step 9: a Duchenne smile. Runs after shape.py. Raise the cheeks until the lower lids push up, and push the mouth corners further.

    python tools/fur/smile.py          # model_work/rich/donor.vmdl_c, in place
    python tools/build_skin.py --skin rich

Works on the finished rich donor, so the coat is not grown again: every vertex of the skin, its fur, the mouth
and the teeth moves through one smooth field, and fur goes where the skin under it goes. The eyeballs, the
horns, their glow and the pistol do not move. Like refine.py it runs once: to change a setting, restore
`model_work/rich/donor.vmdl_c` from git first.
Units are inches in Abrams' own space: x forward, y left, z up.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import build_skin as B
import numpy as np
import repair_mesh as R
from finish import EYES, ramp
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

DONOR = ROOT / "model_work/rich/donor.vmdl_c"
# lower lids: turned up over the eyeball, and held off it where they now cover the iris, which stands off at 2.8
LID_TURN = 13.0                  # degrees at the lid's rim
LID_INNER = -2.4, 0.3            # inches across from the eye's centre, towards the nose, where the turn fades out
LID_REACH = 3.8, 5.8             # inches from the eye's centre where the turn fades out
LID_CLEAR = 3.0                  # inches from the eye's centre: further out the lid slides by the arc it has here
LID_LIFT = .55                   # inches the turned lid stands further off the eye, so its rim clears the iris
# cheeks: the mass between the eye and the mouth corner rises and fills out
CHEEK = np.array([15.0, 6.0, 103.8])
CHEEK_SIZE = 3.6                 # inches: the falloff's radius
CHEEK_MOVE = np.array([.55, .30, 1.25])     # forward, outward, up at the centre
# mouth corners: about 20% past the reference, because the grin reads smaller at game distance
CORNER = np.array([17.2, 7.0, 98.4])
CORNER_SIZE = 2.6
CORNER_MOVE = np.array([-.25, .75, 1.0])    # back into the cheek, outward, up
EYEBALL = 3.0                    # detail vertices nearer an eye's centre than this are the eye itself


def gauss(p, centre, size):
    return np.exp(-(np.linalg.norm(p - centre, axis=1) / size) ** 2)


def field(p, lids=True, keep_eyes=False):
    """Where each point goes. `lids` turns the lower lids; `keep_eyes` leaves the eyeballs where they are."""
    q = p.copy()
    for s, eye in zip((1, -1), EYES):
        rel, d = p - eye, np.linalg.norm(p - eye, axis=1)
        mine = ramp(s * p[:, 1], -.4, .6)                                   # nothing crosses the middle of the face
        near_eye = ramp(d, EYEBALL, 3.6)                                    # the lids take over there
        if keep_eyes:
            near_eye = near_eye * (d > EYEBALL)
        flip = np.array([1, s, 1])
        q += mine[:, None] * near_eye[:, None] * (gauss(p, CHEEK * flip, CHEEK_SIZE)[:, None] * CHEEK_MOVE * flip +
                                                  gauss(p, CORNER * flip, CORNER_SIZE)[:, None] * CORNER_MOVE * flip)
        if lids:
            w = mine * ramp(s * rel[:, 1], *LID_INNER) * ramp(rel[:, 0], -.6, .8) * (1 - ramp(d, *LID_REACH)) * (1 - ramp(rel[:, 2], -.9, .5))
            a = np.radians(LID_TURN) * w * np.minimum(1, LID_CLEAR / np.maximum(d, 1e-9))  # slide by one arc, not swing
            x, z = rel[:, 0] * np.cos(a) - rel[:, 2] * np.sin(a), rel[:, 0] * np.sin(a) + rel[:, 2] * np.cos(a)
            turned = np.stack([x, rel[:, 1], z], 1)
            # the same lift for every layer of the lid, so the rim tucked under the iris cannot roll over the outside
            turned *= 1 + (w * LID_LIFT)[:, None] / np.maximum(np.linalg.norm(turned, axis=1, keepdims=True), 1e-9)
            q += turned - rel
    return q


def moved(p, n, t, f=None, **kw):
    """Positions, and normals and tangents carried through the local stretch of `f` (this file's field by default)."""
    f = f or field
    q, e = f(p, **kw), 1e-3
    J = np.stack([(f(p + np.eye(3)[k] * e, **kw) - q) / e for k in range(3)], 2)
    n = np.einsum("vij,vj->vi", np.linalg.inv(J).transpose(0, 2, 1), n)
    t = np.einsum("vij,vj->vi", J, t)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    t -= n * (t * n).sum(1, keepdims=True)
    return q, n, t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)


def rewrite(donor, flag, move, after=None):
    """Run every vertex of the skin, fur and mouth, at all four levels, through move(p, n, t, about), once."""
    hdr, ver, blocks = read_resource(donor)
    at = next(i for i, b in enumerate(blocks) if b.typ == b"CTRL")
    recipe = kv3_read_block(blocks[at].data).value
    if recipe.get(flag):
        raise SystemExit(f"{donor} already has its {flag}; restore it from git first")
    if after and not recipe.get(after):
        raise SystemExit(f"run {after}.py first")
    for entry in recipe["meshes"]:
        mesh, name = entry["mesh"], str(entry["mesh"]["m_Name"])
        if name.startswith("gun"):
            continue
        data = kv3_read_block(blocks[mesh["m_nDataBlock"]].data).value
        for call, vb, ib in zip(data["m_sceneObjects"][0]["m_drawCalls"], mesh["m_vertexBuffers"], mesh["m_indexBuffers"]):
            material = str(call["m_material"].value).rpartition("/")[2].removesuffix(".vmat")
            if "glow" in material:
                continue
            v = R.decode_vertices(blocks, vb)
            p = v[:, :12].copy().view("<f4").astype(float)
            n, t, sign = R.unpack_frames(v[:, 16:20].copy().view("<u4")[:, 0].astype(np.int64))
            half = vb["m_inputLayoutFields"][1]["m_Format"] == 34
            about = dict(material=material, bones=np.array([str(b) for b in entry["bones"]])[v[:, 20:24]],
                         weights=v[:, 24:28] / 255.0, faces=R.decode_indices(blocks, ib).reshape(-1, 3),
                         uv=v[:, 12:16].copy().view("<f2" if half else "<i2") / (1.0 if half else 32767.0))
            q, n, t = move(p, n, t, about)
            shift = np.linalg.norm(q - p, axis=1)
            if shift.max() < 1e-4:
                continue
            v[:, :12] = q.astype("<f4").view("u1").reshape(-1, 12)
            v[:, 16:20] = R.pack_frames(n, t, sign).astype("<u4")[:, None].view("u1")
            old = blocks[vb["m_nBlockIndex"]]
            blocks[vb["m_nBlockIndex"]] = Block(old.typ, R.encode_vertices(v, old.data[0]))
            assert (R.decode_vertices(blocks, vb) == v).all()
            print(f"  {name:6} {material:17} {(shift > .01).sum():6} of {len(p):6} vertices moved, at most {shift.max():.2f} in")
    recipe[flag] = True
    blocks[at] = Block(b"CTRL", kv3_write_block(recipe))
    write_resource(donor, ver, blocks, hdr)
    print("donor", donor.stat().st_size)


def main():
    def move(p, n, t, about):
        detail = about["material"] == "sully_fur_detail"
        return moved(p, n, t, lids=not detail, keep_eyes=detail)
    rewrite(DONOR, "smile", move, after="shape")


if __name__ == "__main__":
    main()
