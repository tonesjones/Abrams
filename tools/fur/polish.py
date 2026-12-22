"""Step 6: close-up detail for the textures. Works on the saved materials, no source model needed.

    python tools/fur/polish.py        # once, on an unpolished model_work/fur/assets.vpk

Gives the fur a normal map with real strands, the eyes a catchlight, the eyes, teeth, nose and
claws their own gloss, and the mouth lining (refine.py) its paint. compile.py applies it too.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import build_skin as B
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

DIR = "models/heroes_wip/abrams/materials/"
SIZE = 2048
FUR, EYE, TEETH, GUMS, NOSE, CLAW = .80, .12, .28, .40, .30, .42       # roughness: 0 mirror, 1 chalk
STRANDS = .55                                                          # steepness of the strand relief


def to_linear(c):
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= .0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - .055)


def strand_normals():
    """The strands geometry.py paints on every fur tile, as relief. Each tile holds one tuft."""
    t = SIZE // 8
    u, r, slope = np.linspace(0, 1, t), np.random.default_rng(1), 0
    for f, w in (7, .35), (13, .3), (23, .2), (41, .15):               # same seed and waves as the paint
        slope = slope + w * np.sqrt(f) * np.cos(2 * np.pi * (f * u + r.random()))
    x = np.tile(-STRANDS * slope / np.abs(slope).max(), (SIZE, 8))
    return x, np.zeros_like(x)


def detail_paint(colour):
    """Catchlights, brighter irises and the mouth lining. `colour` is linear, 2048 square."""
    colour, half = colour.copy(), SIZE // 2
    y, x = np.mgrid[:half, :half].astype(float)
    iris = colour[half:, :half] * 1.5
    iris[..., 1] += .35 * iris[..., 2]
    for cx, cy, rx, ry, k in (375, 385, 74, 60, 1.0), (640, 655, 34, 26, .35):
        d = np.hypot((x - cx) / rx, (y - cy) / ry)
        a = (k * np.clip((1.12 - d) / .24, 0, 1))[..., None]
        iris = iris * (1 - a) + a * np.array([.93, .97, 1.0])
    colour[half:, :half] = iris
    d = np.hypot((x - half / 2) / half, (y - half / 2) / half * 1.1)[..., None]
    colour[half:, half:] = np.array([.030, .004, .010]) * (.35 + 1.5 * np.clip(d, 0, .8))
    return colour


def detail_roughness(colour):
    half, r = SIZE // 2, np.full((SIZE, SIZE), EYE)
    mouth = colour[:half, :half]
    enamel = np.clip((mouth[..., 1] / np.maximum(mouth[..., 0], 1e-4) - .45) / .2, 0, 1)
    r[:half, :half] = GUMS + (TEETH - GUMS) * enamel
    r[half:, half:] = .9
    return r


def glossy_skin(skin):
    """Roughness of the skin texture: matte, except a wet nose and polished claws and horns."""
    p, _, bones, weights, uv, faces = skin
    pairs = np.r_[faces[:, :2], faces[:, 1:]]
    _, weld = np.unique(p.round(3), axis=0, return_inverse=True)
    pairs = np.r_[pairs, np.c_[np.arange(len(p)), weld.reshape(-1) + len(p)]]
    n = pairs.max() + 1
    label = connected_components(coo_matrix((np.ones(len(pairs)), pairs.T), (n, n)))[1][:len(p)]
    horn = label != np.bincount(label).argmax()
    nose = ~horn & (p[:, 0] > 14.5) & (np.abs(p[:, 1]) < 4.5) & (p[:, 2] > 105.3) & (p[:, 2] < 110.2)
    out = np.full((SIZE, SIZE), .86)
    for chosen, value, blur in (horn, CLAW, 1), (nose, NOSE, 5):
        mask = Image.new("L", (SIZE, SIZE))
        pen = ImageDraw.Draw(mask)
        for f in faces[chosen[faces].all(1)]:
            pen.polygon([tuple(q) for q in uv[f] * SIZE], fill=255)
        a = np.asarray(mask.filter(ImageFilter.GaussianBlur(blur))) / 255.0
        out = out * (1 - a) + value * a
    print(f"  gloss on {nose.sum()} nose and {horn.sum()} claw, horn and spike vertices")
    return out


def polish(assets, skin):
    """Edit `assets` ({name: bytes}) in place. `skin` is the refined skin mesh, in inches."""
    import compile as C
    import preview
    if DIR + "sully_fur_strands.vtex_c" in assets:
        raise SystemExit("these materials are already polished; restore assets.vpk from git first")
    load = {k: (lambda v=v: v) for k, v in assets.items()}

    def normal(name, x, y, rough):
        z = np.sqrt(np.maximum(1 - x * x - y * y, .04))

        def pack(a):
            n = a[..., :3] / np.abs(a[..., :3]).sum(2, keepdims=True)
            return (np.dstack([(n[..., 0] + n[..., 1] + 1.00392) / 2, (n[..., 0] - n[..., 1] + 1.00392) / 2,
                               a[..., 3], np.ones(a.shape[:2])]) * 255).round().clip(0, 255).astype("u1")
        C.vtex(name, C.tpl(C.A, "donor_body_normal_png_138a7f39.vtex_c"), C.pyramid(np.dstack([x, y, z, rough]), pack))

    flat = np.zeros((SIZE, SIZE))
    normal("sully_fur_strands", *strand_normals(), flat + FUR)

    colour = preview.decode(load, DIR + "sully_fur_detail.vtex")[..., :3] / 255.0
    colour = detail_paint(to_linear(colour))
    C.vtex("sully_fur_detail", C.tpl(C.A, "donor_body_png_8bbbaa17.vtex_c"),
           C.pyramid(colour, lambda a: np.dstack([(to_srgb(a) * 255).round(), np.zeros(a.shape[:2])]).astype("u1")))
    normal("sully_fur_detail_n", flat, flat, detail_roughness(colour))

    old = preview.unpack_normal(preview.decode(load, DIR + "sully_fur_skin_n.vtex"))
    normal("sully_fur_skin_n", old[..., 0], old[..., 1], glossy_skin(skin))
    C.vmat("sully_fur_fur", "sully_fur_fur", "sully_fur_strands", FUR)
    C.vmat("sully_fur_detail", "sully_fur_detail", "sully_fur_detail_n", EYE)
    assets.update(C.assets)


def main():
    import compile as C
    import refine
    path = C.OUT / "assets.vpk"
    assets = {name: load() for name, load in B.read_vpk(path).items()}
    skin = next(parts[0][1] for name, _, parts in refine.saved_meshes(C.OUT / "donor.vmdl_c", True) if name == "body0")
    Path(C.S).mkdir(parents=True, exist_ok=True)
    polish(assets, skin)
    B.write_vpk(path, assets)
    print("assets", path.stat().st_size)


if __name__ == "__main__":
    main()
