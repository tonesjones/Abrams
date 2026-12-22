"""Repair the hero portraits' cut-outs and draw the map icon from the same art.

    python tools/portraits.py [stock bull_mm_psd.vtex_c]

Edits model_work/templates.vpk, where build_skin.py finds the portraits. The stock file is only
needed the first time, as the map icon's container. Needs numpy, pillow and scipy.
"""
import io
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost")]
import build_skin as B
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

DIR = "panorama/images/heroes/"
CARDS = ["bull_card_critical_psd", "bull_card_gloat_psd", "bull_card_psd", "bull_sm_psd", "bull_vertical_psd"]
ICON = "bull_mm_psd"
HEAD = (14, 0, 236, 330)                                   # his head in bull_card_psd


def split(raw):
    head = struct.unpack_from("<I", raw)[0]
    return raw[:head], raw[head:]


def cut_out(image):
    """Only the area around the figure is see-through. Black inside it (pupils, mouth, neck) is not."""
    a = np.asarray(image.convert("RGBA")).copy()
    label, count = ndimage.label(a[..., 3] < 128)
    outside = np.zeros(label.shape, bool)
    for i, box in enumerate(ndimage.find_objects(label), 1):
        touches = box[0].start == 0 or box[1].start == 0 or box[1].stop == a.shape[1]
        if touches and box[0].start < .35 * a.shape[0]:
            outside |= label == i
    figure = ndimage.binary_closing(np.pad(~outside, 4, mode="edge"), iterations=2)[4:-4, 4:-4] | ~outside
    figure = ndimage.binary_fill_holes(ndimage.binary_dilation(figure))        # keeps the ink outline
    a[..., 3] = (np.clip(ndimage.gaussian_filter(figure.astype(float), .6) * 1.25 - .125, 0, 1) * 255).astype("u1")
    return Image.fromarray(a)


def icon(card, size):
    """His head alone with a heavy black outline, like Valve's map icons."""
    a = np.asarray(card).copy()
    y, x = np.mgrid[:a.shape[0], :a.shape[1]].astype(float)
    jaw = ((x - 125) / 104) ** 2 + ((y - 178) / 146) ** 2 < 1                  # head without shoulders
    a[..., 3] = np.where(jaw | (y < 92), a[..., 3], 0)
    a[..., 3][:, 236:] = 0
    head = Image.fromarray(a).crop(HEAD)
    w, h = size
    head = head.resize((round(w * 8 * .80), h * 8 - 48), Image.LANCZOS)          # squatter, to fill the square
    big = Image.new("RGBA", (w * 8, h * 8))
    big.paste(head, ((big.width - head.width) // 2, (big.height - head.height) // 2))
    edge = big.getchannel("A").point(lambda v: 255 * (v > 127)).filter(ImageFilter.MaxFilter(25))
    out = Image.new("RGBA", big.size)
    out.putalpha(edge)
    return Image.alpha_composite(out, big).resize(size, Image.LANCZOS)


def main():
    files = {name: load() for name, load in B.read_vpk(B.TEMPLATES).items()}
    if len(sys.argv) > 1:
        files[DIR + ICON + ".vtex_c"] = Path(sys.argv[1]).read_bytes()
    for name in CARDS:
        key = DIR + name + ".vtex_c"
        head, body = split(files[key])
        image = cut_out(Image.open(io.BytesIO(body)))
        if name == "bull_card_psd":
            card = image
        out = io.BytesIO()
        image.save(out, "PNG", optimize=True)
        files[key] = head + out.getvalue()
    key = DIR + ICON + ".vtex_c"
    head, body = split(files[key])
    pixels = np.asarray(icon(card, (50, 50)))[..., [2, 1, 0, 3]].tobytes()     # stored blue first
    files[key] = head + pixels
    assert len(pixels) == len(body)
    B.write_vpk(B.TEMPLATES, files)


if __name__ == "__main__":
    main()
