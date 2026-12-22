"""Paint the pistol from the masks baked by gun_model.py: colour, metalness, roughness, glow."""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, zoom

WORK = Path(__file__).resolve().parents[2] / "model_work/fur/work"
#        colour (sRGB)        metal  rough
FINISH = [((.125, .130, .145), .88, .24),   # black: polished dark nitride
          ((.640, .660, .700), 1.0, .20),   # steel
          ((.060, .056, .060), .00, .62),   # grip panels
          ((.030, .120, .260), .00, .50)]   # glowing core


def paint():
    b = np.load(WORK / "gun_bake.npz")
    up = lambda a: np.clip(zoom(a, 2, order=1), 0, 1)
    ident = np.clip(np.rint(b["ident"] * 4), 0, 3).astype(int).repeat(2, 0).repeat(2, 1)
    ao, edge = up(b["ao"]), np.clip((1 - up(b["edge"])) * 9, 0, 1)
    edge = gaussian_filter(edge, 1.2)
    rng = np.random.default_rng(7)
    brushed = gaussian_filter(rng.normal(size=ident.shape), (.6, 14))
    brushed /= brushed.std()
    colour = np.array([f[0] for f in FINISH])[ident]
    metal = np.array([f[1] for f in FINISH])[ident]
    rough = np.array([f[2] for f in FINISH])[ident]
    # polished, slightly worn edges on the black parts
    wear = (edge * (ident == 0))[..., None]
    colour = colour * (1 - .35 * wear) + np.array([.40, .42, .46]) * .35 * wear
    metal = np.maximum(metal, wear[..., 0])
    rough = np.clip(rough + .018 * brushed * (ident <= 1) - .08 * wear[..., 0], .12, .9)
    colour = colour * (.45 + .55 * ao[..., None])
    # glow: full on the core and rail lights, wide lines along edges, a hint over the metal
    core = (ident == 3).astype(float)
    glow = np.clip(core + (.030 + .30 * gaussian_filter(edge, 5) + .16 * edge) * (ident <= 1), 0, 1)
    return np.clip(colour, 0, 1), np.clip(metal, 0, 1), rough, glow


if __name__ == "__main__":
    c, m, r, g = paint()
    save = lambda n, a: Image.fromarray((a * 255).round().astype("u1")).save(WORK / f"gun_{n}.png")
    save("color", c); save("metal", m); save("rough", r); save("glow", g)
