"""Change the two UI scenes that do not suit this skin: move their cameras, and show the hero
portrait on the match summary tile in place of the 3D model (card.py makes that card).

Each scene is its own small VPK under game/citadel/maps, and an addon can replace it. Only the
cameras' positions and angles and the tile's model and entity name change: they are patched in place, so every
other byte of the scene's data stays as Valve compiled it. Gameplay, the model and the shared pose are untouched.
"""
import struct
import tempfile
from pathlib import Path

from keyvalues3.utils import lz4_decompress_wrp

from resource_io import Block, read_resource, write_resource

TILE = "maps/ui/hero_postgame_portrait/abrams_postgame_portrait"
HERO = "models/heroes_wip/abrams/abrams.vmdl"
CARD = "models/heroes_wip/abrams/sulcrd.vmdl"   # as long as HERO, so it can be patched in place
SAVED = Path(__file__).resolve().parents[1] / "model_work/scenes"
# scene: saved copy, then (stock value, new value) for the camera's origin and its pitch, yaw, roll
SCENES = {
    # match summary tile
    TILE: ("abrams_postgame_portrait.vpk", [
        ("47.358002 59.036232 57.439976", (88.212, 172.519, 43.615)),
        ("-28.270197 225.600021 0.000000", (-12.0, 243.0, 0.0)),
        (HERO, CARD),
        # the game gives any entity called hero_root the hero's own model, which would undo the line above
        ("[PR#]hero_root", "[PR#]card_root")]),
    # MVP screen, "Joining the fight as", and the other screens that show him full size
    "maps/ui/hero_prefabs/abrams": ("abrams.vpk", [
        ((62.178897857666016, -208.21714782714844, 30.424081802368164), (65.631, -239.484, 37.52)),
        ((-14.389983177185059, 106.88158416748047, 0.029286181554198265),
         (-12.64, 106.88158416748047, 0.029286181554198265))]),
}
SIZES = 72  # offset in a version 5 KV3 block of the two buffers' sizes: raw, packed, raw, packed


def pack(value, stock):
    """The new value in the form the scene stores the stock one: three doubles, or text of equal length."""
    if not isinstance(stock, str):
        return struct.pack("<3d", *stock), struct.pack("<3d", *value)
    if isinstance(value, str):
        assert len(value) == len(stock)
        return stock.encode() + b"\0", value.encode() + b"\0"
    parts = [f"{v:.6f}" for v in value]
    while len(" ".join(parts)) > len(stock):
        i = max(range(3), key=lambda k: len(parts[k].partition(".")[2]))
        if not parts[i].endswith("0"):
            raise SystemExit(f"{value} does not fit in {len(stock)} characters")
        parts[i] = parts[i][:-1]
    text = " ".join(parts)
    text += "0" * (len(stock) - len(text))
    return stock.encode() + b"\0", text.encode() + b"\0"


def lz4_literals(raw):
    """A valid LZ4 block that stores the data without compressing it."""
    extra, tail = divmod(len(raw) - 15, 255)
    return b"\xf0" + b"\xff" * extra + bytes([tail]) + raw


def move_camera(data, changes, scene):
    if data[:4] != b"\x053VK" or struct.unpack_from("<I", data, 20)[0] != 1:
        raise SystemExit(f"{scene}: the scene format changed")
    raw_size, size = struct.unpack_from("<2I", data, SIZES)
    start = SIZES + 48
    buffer = lz4_decompress_wrp(data[start:start + size], raw_size)
    for stock, value in changes:
        old, new = pack(value, stock)
        if buffer.count(old) != 1:
            raise SystemExit(f"{scene}: Valve moved the camera; set the framing again in tools/scenes.py")
        buffer = buffer.replace(old, new)
    packed, head = lz4_literals(buffer), bytearray(data[:start])
    struct.pack_into("<I", head, SIZES + 4, len(packed))
    total = struct.unpack_from("<I", head, 52)[0]
    struct.pack_into("<I", head, 52, total - size + len(packed))
    return bytes(head) + packed + data[start + size:]


def preload_card(raw, resource_id):
    """Name the card in the tile's preload list in place of the hero."""
    for old, new in ((HERO.encode() + b"\0", CARD.encode() + b"\0"),
                     (struct.pack("<Q", resource_id(HERO)), struct.pack("<Q", resource_id(CARD)))):
        if raw.count(old) != 1:
            raise SystemExit(f"{TILE}: the preload list changed")
        raw = raw.replace(old, new)
    return raw


def build(read_vpk, write_vpk, resource_id, game=None):
    """Return the addon's files for both scenes: their VPKs with the cameras moved, and the tile's card."""
    out = {n: load() for n, load in read_vpk(SAVED / "card.vpk").items()}
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder) / "scene.bin"
        for scene, (saved, changes) in SCENES.items():
            source = game / f"game/citadel/{scene}.vpk" if game else SAVED / saved
            files = {n: load() for n, load in read_vpk(source).items()}
            name = f"{scene}/entities/default_ents.vents_c"
            temp.write_bytes(files[name])
            _, version, blocks = read_resource(temp)
            write_resource(temp, version, [
                Block(b.typ, move_camera(b.data, changes, scene)) if b.typ == b"DATA" else b for b in blocks])
            files[name] = temp.read_bytes()
            if scene == TILE:
                files[f"{scene}.vmap_c"] = preload_card(files[f"{scene}.vmap_c"], resource_id)
            write_vpk(temp, files)
            out[f"{scene}.vpk"] = temp.read_bytes()
    return out
