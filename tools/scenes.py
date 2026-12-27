"""Change the two UI scenes that do not suit this skin: move the full-size scene's camera, and show the
flat hero portrait on the match summary tile.

Each scene is its own small VPK under game/citadel/maps, and an addon can replace it. The cameras are patched
in place, so every other byte of the entities stays as Valve compiled it. Gameplay, the model and the shared
pose are untouched.

The game always puts the hero's own model on the tile's hero entity, so replacing that model does nothing.
Instead the tile's camera turns its back on him and looks at a flat card. The card takes the place of the
scene's floor shadow, which is part of the map and not an entity.
"""
import math
import struct
import tempfile
from pathlib import Path

from keyvalues3.utils import lz4_decompress_wrp

from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

SAVED = Path(__file__).resolve().parents[1] / "model_work/scenes"


TILE = "maps/ui/hero_postgame_portrait/abrams_postgame_portrait"
SHADOW = f"{TILE}/worldnodes/n0_lr0_c0_s_cb_nomerge0_hero_picker_shadow.vmdl_c"
CARD_MATERIAL = "models/heroes_wip/abrams/materials/sully_card.vmat"     # in card.vpk, with its textures
CAMERA, PITCH, YAW = (88.212, 172.519, 43.615), -12.0, 63.0             # yaw 243 would face the hero
FOV, ASPECT = 40, 284 / 800            # the camera's vertical field of view, and the tile's shape
ZOOM, ABOUT = 1.18, (.39, .515)        # measured in game: the tile is drawn this much larger, around this point
TOP, HEIGHT, CENTRE = .0875, .68, .58  # where the portrait should sit, as fractions of the tile
PORTRAIT = 280 / 380                   # width over height of bull_card_psd
SOLID = .98                            # the art is plain black from .97 of its height down
FLOOR = 1.3                            # the black goes on to here, past the tile's bottom edge at 1
DISTANCE = 60                          # inches from the camera; the scene's lights do not reach it


# scene: saved copy, then (stock value, new value) for the camera's origin and its pitch, yaw, roll
SCENES = {
    # match summary tile
    TILE: ("abrams_postgame_portrait.vpk", [
        ("47.358002 59.036232 57.439976", CAMERA),
        ("-28.270197 225.600021 0.000000", (PITCH, YAW, 0.0))]),
    # MVP screen, "Joining the fight as", and the other screens that show him full size
    "maps/ui/hero_prefabs/abrams": ("abrams.vpk", [
        ((62.178897857666016, -208.21714782714844, 30.424081802368164), (65.631, -239.484, 37.52)),
        ((-14.389983177185059, 106.88158416748047, 0.029286181554198265),
         (-12.64, 106.88158416748047, 0.029286181554198265))]),
}
SIZES = 72  # offset in a version 5 KV3 block of the two buffers' sizes: raw, packed, raw, packed


def pack(value, stock):
    """The stock and new value as the scene stores them: three doubles, or three numbers as text of equal length."""
    if not isinstance(stock, str):
        return struct.pack("<3d", *stock), struct.pack("<3d", *value)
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


def patch(data, changes, scene):
    if data[:4] != b"\x053VK" or struct.unpack_from("<I", data, 20)[0] != 1:
        raise SystemExit(f"{scene}: the scene format changed")
    raw_size, size = struct.unpack_from("<2I", data, SIZES)
    start = SIZES + 48
    buffer = lz4_decompress_wrp(data[start:start + size], raw_size)
    for stock, value in changes:
        old, new = pack(value, stock)
        if buffer.count(old) != 1:
            raise SystemExit(f"{scene}: Valve changed {stock}; set the framing again in tools/scenes.py")
        buffer = buffer.replace(old, new)
    packed, head = lz4_literals(buffer), bytearray(data[:start])
    struct.pack_into("<I", head, SIZES + 4, len(packed))
    total = struct.unpack_from("<I", head, 52)[0]
    struct.pack_into("<I", head, 52, total - size + len(packed))
    return bytes(head) + packed + data[start + size:]


def axes():
    p, y = math.radians(PITCH), math.radians(YAW)
    ahead = (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), -math.sin(p))
    right = (math.sin(y), -math.cos(y), 0.0)
    up = (-ahead[2] * math.cos(y), -ahead[2] * math.sin(y), math.cos(p))
    return ahead, right, up


def corners():
    """The card's points in the scene, and where each one is on the art: three rows, each from left to right.

    The third row carries the black at the foot of the art down past the tile, so that no edge shows against
    the tile's dotted backdrop.
    """
    ahead, right, up = axes()
    tall = 2 * DISTANCE * math.tan(math.radians(FOV / 2))
    half = HEIGHT * PORTRAIT / ASPECT / 2
    out = []
    for y, v in ((TOP, 0), (TOP + HEIGHT * SOLID, SOLID), (FLOOR, SOLID)):
        for x, u in ((CENTRE - half, 0), (CENTRE + half, 1)):
            x, down = (at + (want - at) / ZOOM for want, at in zip((x, y), ABOUT))  # undo the tile's enlargement
            side, rise = (x - .5) * tall * ASPECT, (.5 - down) * tall
            out.append(([c + DISTANCE * a + side * r + rise * h for c, a, r, h in zip(CAMERA, ahead, right, up)], (u, v)))
    return out


def edit(files, name, change):
    """Replace a compiled file's blocks with what change(blocks) returns."""
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder) / "file.bin"
        temp.write_bytes(files[name])
        _, version, blocks = read_resource(temp)
        write_resource(temp, version, change(blocks))
        files[name] = temp.read_bytes()


def show_card(files, resource_id, pack_references):
    """Turn the floor shadow into the card, and move the map's bounds to it so that the game draws it."""
    card = corners()
    points = [point for point, _ in card]
    low, high = ([f(p[i] for p in points) for i in range(3)] for f in (min, max))

    def mesh(blocks):
        value = {b.typ: kv3_read_block(b.data).value for b in blocks if b.typ in (b"MDAT", b"CTRL")}
        part, = value[b"MDAT"]["m_sceneObjects"]
        draw, = part["m_drawCalls"]
        part["m_vMinBounds"], part["m_vMaxBounds"] = low, high
        draw["m_nVertexCount"], draw["m_nIndexCount"] = 6, 12
        draw["m_material"].value = CARD_MATERIAL
        layout, = value[b"CTRL"]["embedded_meshes"]
        place, tangent = layout["m_vertexBuffers"]
        index, = layout["m_indexBuffers"]
        if [b["m_nElementSizeInBytes"] for b in (place, tangent, index)] != [16, 4, 2]:
            raise SystemExit("the tile's floor shadow has a new layout")
        data = {place["m_nBlockIndex"]: b"".join(struct.pack("<3f2h", *p, *(round(32767 * t) for t in uv)) for p, uv in card),
                # any direction does: the card lights itself
                tangent["m_nBlockIndex"]: struct.pack("<I", 0xDAADA932) * 6,
                index["m_nBlockIndex"]: struct.pack("<12H", 0, 2, 3, 0, 3, 1, 2, 4, 5, 2, 5, 3)}
        for buffer, count in ((place, 6), (tangent, 6), (index, 12)):
            buffer["m_nElementCount"], buffer["m_bMeshoptCompressed"] = count, False
        refs = pack_references([(resource_id(CARD_MATERIAL), CARD_MATERIAL)])
        return [Block(b.typ, data[i] if i in data else kv3_write_block(value[b.typ]) if b.typ in value
                      else refs if b.typ == b"RERL" else b.data) for i, b in enumerate(blocks)]

    def world(blocks):
        out = []
        for b in blocks:
            if b.typ == b"DATA":
                value = kv3_read_block(b.data).value
                node, = value["m_worldNodes"]
                node["m_vMinBounds"], node["m_vMaxBounds"] = low, high
                made = value["m_builderParams"]               # keyvalues3 only writes signed numbers
                made["m_nCompileFingerprint"] = (made["m_nCompileFingerprint"] + 2 ** 63) % 2 ** 64 - 2 ** 63
                b = Block(b.typ, kv3_write_block(value))
            out.append(b)
        return out

    edit(files, SHADOW, mesh)
    edit(files, f"{TILE}/world.vwrld_c", world)


def build(read_vpk, write_vpk, resource_id, pack_references, game=None):
    """Return the addon's files for both scenes: their VPKs, and the card's material and textures."""
    out = {n: load() for n, load in read_vpk(SAVED / "card.vpk").items()}
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder) / "scene.bin"
        for scene, (saved, changes) in SCENES.items():
            source = game / f"game/citadel/{scene}.vpk" if game else SAVED / saved
            files = {n: load() for n, load in read_vpk(source).items()}
            name = f"{scene}/entities/default_ents.vents_c"
            edit(files, name, lambda blocks: [
                Block(b.typ, patch(b.data, changes, scene)) if b.typ == b"DATA" else b for b in blocks])
            if scene == TILE:
                show_card(files, resource_id, pack_references)
            write_vpk(temp, files)
            out[f"{scene}.vpk"] = temp.read_bytes()
    return out
