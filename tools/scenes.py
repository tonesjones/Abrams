"""Change the two UI scenes that do not suit this skin: move their cameras, and take the orange cast
off the match summary tile.

Each scene is its own small VPK under game/citadel/maps, and an addon can replace it. Only the
cameras' positions and angles and the color and brightness of the tile's lights change: they are patched in
place, so every other byte of the scene's data stays as Valve compiled it. Gameplay, the model and the shared
pose are untouched. The tile always shows the hero's own model: the game puts it there after the scene loads.
"""
import math
import struct
import tempfile
from pathlib import Path
from typing import NamedTuple

from keyvalues3.utils import lz4_decompress_wrp

from resource_io import Block, read_resource, write_resource

SAVED = Path(__file__).resolve().parents[1] / "model_work/scenes"


class Light(NamedTuple):
    """A light as the scene stores it. `scaled` is the brightness in Valve's older unit; its log2 is stored too."""
    color: tuple
    lumens: float
    scaled: float

    def to(self, color, lumens):
        return self, Light(color, lumens, self.scaled * lumens / self.lumens)


# scene: saved copy, then (stock value, new value) for the camera's origin, its pitch, yaw, roll, and any lights
SCENES = {
    # match summary tile
    "maps/ui/hero_postgame_portrait/abrams_postgame_portrait": ("abrams_postgame_portrait.vpk", [
        ("47.358002 59.036232 57.439976", (75.032, 147.375, 45.304)),
        ("-28.270197 225.600021 0.000000", (-12.0, 243.0, 0.0)),
        # white light looks about three times as bright as the stock orange at the same lumens
        Light((191, 191, 191), 285.0, 11.304699897766113).to((191, 191, 191), 430.0),       # key, from his right
        Light((218, 79, 0), 703.0, 27.886699676513672).to((225, 228, 235), 80.0),           # fill, from below
        Light((233, 59, 7), 2000.0, 51.37110137939453).to((225, 230, 240), 540.0)]),        # rim, from behind
    # MVP screen, "Joining the fight as", and the other screens that show him full size
    "maps/ui/hero_prefabs/abrams": ("abrams.vpk", [
        ((62.178897857666016, -208.21714782714844, 30.424081802368164), (65.631, -239.484, 37.52)),
        ((-14.389983177185059, 106.88158416748047, 0.029286181554198265),
         (-12.64, 106.88158416748047, 0.029286181554198265))]),
}
SIZES = 72  # offset in a version 5 KV3 block of the two buffers' sizes: raw, packed, raw, packed
FIRST, SECOND = 0, 1   # the buffers: text, colors and the camera of the full-size scene; then the lights' numbers


def pack(value, stock):
    """[(buffer, stock bytes, new bytes)] for a light, three doubles, or three numbers as text of equal length."""
    if isinstance(stock, Light):
        out = [(FIRST, struct.pack("<3i", *stock.color), struct.pack("<3i", *value.color))]
        for old, new in ((stock.lumens, value.lumens), (stock.scaled, value.scaled)):
            out.append((SECOND, struct.pack("<d", old), struct.pack("<d", new)))
        return out
    if not isinstance(stock, str):
        return [(FIRST, struct.pack("<3d", *stock), struct.pack("<3d", *value))]
    parts = [f"{v:.6f}" for v in value]
    while len(" ".join(parts)) > len(stock):
        i = max(range(3), key=lambda k: len(parts[k].partition(".")[2]))
        if not parts[i].endswith("0"):
            raise SystemExit(f"{value} does not fit in {len(stock)} characters")
        parts[i] = parts[i][:-1]
    text = " ".join(parts)
    text += "0" * (len(stock) - len(text))
    return [(FIRST, stock.encode() + b"\0", text.encode() + b"\0")]


def lz4_literals(raw):
    """A valid LZ4 block that stores the data without compressing it."""
    extra, tail = divmod(len(raw) - 15, 255)
    return b"\xf0" + b"\xff" * extra + bytes([tail]) + raw


def patch(data, changes, scene):
    if data[:4] != b"\x053VK" or struct.unpack_from("<I", data, 20)[0] != 1:
        raise SystemExit(f"{scene}: the scene format changed")
    sizes = struct.unpack_from("<4I", data, SIZES)
    start = at = SIZES + 48
    buffers, stored = [], []
    for raw, size in (sizes[:2], sizes[2:]):
        stored.append(data[at:at + size])
        buffers.append(lz4_decompress_wrp(data[at:at + size], raw))
        at += size
    before = list(buffers)
    for stock, value in changes:
        for which, old, new in pack(value, stock):
            if buffers[which].count(old) != 1:
                raise SystemExit(f"{scene}: Valve changed {stock}; set the framing again in tools/scenes.py")
            place = buffers[which].index(old)
            buffers[which] = buffers[which].replace(old, new)
        if isinstance(stock, Light):                        # the log2 follows the scaled brightness
            old, = struct.unpack_from("<d", buffers[SECOND], place + 8)
            if abs(old - math.log2(stock.scaled)) > .01:      # Valve rounds it
                raise SystemExit(f"{scene}: the layout of the lights changed")
            log = struct.pack("<d", math.log2(value.scaled))
            buffers[SECOND] = buffers[SECOND][:place + 8] + log + buffers[SECOND][place + 16:]
    packed, head = [old if b == a else lz4_literals(b) for a, b, old in zip(before, buffers, stored)], bytearray(data[:start])
    struct.pack_into("<I", head, SIZES + 4, len(packed[0]))
    struct.pack_into("<I", head, SIZES + 12, len(packed[1]))
    total = struct.unpack_from("<I", head, 52)[0]
    struct.pack_into("<I", head, 52, total - (at - start) + sum(map(len, packed)))
    return bytes(head) + b"".join(packed) + data[at:]


def build(read_vpk, write_vpk, game=None):
    """Return the addon's files for both scenes: their VPKs with the cameras moved and the tile relit."""
    out = {}
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder) / "scene.bin"
        for scene, (saved, changes) in SCENES.items():
            source = game / f"game/citadel/{scene}.vpk" if game else SAVED / saved
            files = {n: load() for n, load in read_vpk(source).items()}
            name = f"{scene}/entities/default_ents.vents_c"
            temp.write_bytes(files[name])
            _, version, blocks = read_resource(temp)
            write_resource(temp, version, [
                Block(b.typ, patch(b.data, changes, scene)) if b.typ == b"DATA" else b for b in blocks])
            files[name] = temp.read_bytes()
            write_vpk(temp, files)
            out[f"{scene}.vpk"] = temp.read_bytes()
    return out
