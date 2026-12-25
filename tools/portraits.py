"""Repair the hero portraits' cut-outs and draw the small icons from the same art.

    python tools/portraits.py [stock bull_mm_psd.vtex_c]
    python tools/portraits.py eyes [stock bull_sm_psd_19f8ca40.vtex_c]

Edits model_work/templates.vpk, where build_skin.py finds the portraits. The second form gives the
portraits the model's blue eyes and redraws both icons from them; it can be run again safely. A stock
file is only needed the first time, as that icon's container. After either, run card.py: the match
summary tile shows bull_card_psd too. Needs etcpak, numpy, pillow and scipy.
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
MASKED = "bull_sm_psd_19f8ca40"                            # bull_sm_psd again, as BC7 with brightness for alpha
GREEN_EYED = ["bull_card_psd", "bull_sm_psd", "bull_vertical_psd"]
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


def blue_eyes(image):
    """Turn the green irises the blue of the model's. Nothing else in the art is green; the fur is cyan."""
    a = np.asarray(image.convert("RGBA")).copy()
    red, green, blue = (a[..., i].astype(float) for i in range(3))
    iris = (green > 1.18 * blue) & (green > 1.12 * red) & (green > 45) & (a[..., 3] > 200)
    label, count = ndimage.label(ndimage.binary_dilation(iris))
    size = ndimage.sum(iris, label, range(1, count + 1))
    keep = np.isin(label, 1 + np.flatnonzero(size > .15 * size.max())) & iris if count else iris
    bright = np.maximum(green, 1)[keep]
    for i, share in enumerate((.22, .55, 1.12)):           # red, green and blue of the model's iris
        a[..., i][keep] = np.clip(bright * share, 0, 255)
    return Image.fromarray(a), int(keep.sum())


def masked_icon(card, stock):
    """bull_sm_psd's colours with their brightness as alpha, in the stock file's format and sizes."""
    import etcpak
    a = np.asarray(card.convert("RGBA")).astype(float)
    a[..., :3] *= a[..., 3:] / 255
    a[..., 3] = a[..., :3] @ [.299, .587, .114]
    levels = []
    while a.shape[0] >= 4:
        levels.append(np.ascontiguousarray(a.round().clip(0, 255).astype("u1")))
        a = a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2, 4).mean((1, 3))
    packed = [etcpak.compress_bc7(v.tobytes(), v.shape[1], v.shape[0]) for v in levels]
    head, body = split(stock)
    assert sum(map(len, packed)) == len(body)
    return head + b"".join(packed[::-1])


def eyes(stock=None):
    files = {name: load() for name, load in B.read_vpk(B.TEMPLATES).items()}
    if stock:
        files[DIR + MASKED + ".vtex_c"] = Path(stock).read_bytes()
    art = {}
    for name in GREEN_EYED:
        key = DIR + name + ".vtex_c"
        head, body = split(files[key])
        art[name], changed = blue_eyes(Image.open(io.BytesIO(body)))
        print(name, changed, "iris pixels")
        if changed:
            out = io.BytesIO()
            art[name].save(out, "PNG", optimize=True)
            files[key] = head + out.getvalue()
    key = DIR + ICON + ".vtex_c"
    head, body = split(files[key])
    files[key] = head + np.asarray(icon(art["bull_card_psd"], (50, 50)))[..., [2, 1, 0, 3]].tobytes()
    assert len(files[key]) == len(head) + len(body)
    key = DIR + MASKED + ".vtex_c"
    files[key] = masked_icon(art["bull_sm_psd"], files[key])
    B.write_vpk(B.TEMPLATES, files)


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
    if sys.argv[1:2] == ["eyes"]:
        eyes(*sys.argv[2:3])
    else:
        main()
