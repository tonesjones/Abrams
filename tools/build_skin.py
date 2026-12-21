"""Build the Sully Abrams addon VPK from the repaired donor and stock Abrams.

    pip install keyvalues3
    python tools/build_skin.py
    python tools/build_skin.py --game "C:/Program Files (x86)/Steam/steamapps/common/Deadlock"

Without --game the stock model saved in this repo (September 2026) is the host.
With --game the host is read from the installed game, so animations, hitboxes
and the anim graph match the current patch. The game's files are only read.
"""
import argparse
import copy
import hashlib
import struct
import sys
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/SpliceHost"))
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource
from splice import BODY_HOST_NAMES, FACE_HOST_NAMES, apply_donor_layout, norm_bone

MODEL = "models/heroes_wip/abrams/abrams.vmdl_c"
STOCK = ROOT / "model_work/fullbody/stock" / MODEL
DONOR = ROOT / "model_work/repaired/sulley_donor.vmdl_c"
COMPILED_ASSETS = ROOT / "release/fullbody/pak69_sulley_head_donor_v3_dir.vpk"
RELEASE = ROOT / "release/repaired"
VPK_NAME = "pak69_dir.vpk"
RESOURCE_ID_SEED = 0xEDABCDEF


def resource_id(name):
    """MurmurHash64B, the hash Source 2 uses for resource references."""
    data, m, mask = name.lower().replace("\\", "/").encode(), 0x5BD1E995, 0xFFFFFFFF
    h = [(RESOURCE_ID_SEED ^ len(data)) & mask, 0]
    whole = len(data) // 4 * 4
    for i in range(0, whole, 4):
        k = int.from_bytes(data[i:i + 4], "little") * m & mask
        k = (k ^ k >> 24) * m & mask
        side = i // 4 % 2
        h[side] = (h[side] * m & mask) ^ k
    if len(data) > whole:
        h[1] ^= int.from_bytes(data[whole:], "little")
        h[1] = h[1] * m & mask
    a, b = h
    a = (a ^ b >> 18) * m & mask
    b = (b ^ a >> 22) * m & mask
    a = (a ^ b >> 17) * m & mask
    b = (b ^ a >> 19) * m & mask
    return a << 32 | b


def read_vpk(path):
    """Return {name: bytes-loader} for a VPK, following numbered archives."""
    raw = Path(path).read_bytes()
    magic, version, tree_size = struct.unpack_from("<III", raw)
    if magic != 0x55AA1234 or version != 2:
        raise SystemExit(f"{path} is not a v2 VPK")
    pos, base, files = 28, 28 + tree_size, {}

    def text():
        nonlocal pos
        end = raw.index(b"\0", pos)
        value, pos = raw[pos:end].decode(), end + 1
        return value

    def loader(preload, archive, offset, length):
        def load():
            if archive == 0x7FFF:
                return preload + raw[base + offset:base + offset + length]
            with open(str(path).replace("_dir.vpk", f"_{archive:03}.vpk"), "rb") as f:
                f.seek(offset)
                return preload + f.read(length)
        return load

    while ext := text():
        while folder := text():
            while name := text():
                _, extra, archive, offset, length, _ = struct.unpack_from("<IHHIIH", raw, pos)
                preload = raw[pos + 18:pos + 18 + extra]
                pos += 18 + extra
                full = f"{name}.{ext}" if folder == " " else f"{folder}/{name}.{ext}"
                files[full] = loader(preload, archive, offset, length)
    return files


def write_vpk(path, files):
    groups, body = {}, bytearray()
    for name in sorted(files):
        folder, _, leaf = name.rpartition("/")
        stem, _, ext = leaf.rpartition(".")
        groups.setdefault(ext, {}).setdefault(folder, []).append(
            stem.encode() + b"\0" + struct.pack("<IHHIIH", zlib.crc32(files[name]), 0, 0x7FFF,
                                                len(body), len(files[name]), 0xFFFF))
        body += files[name]
    tree = bytearray()
    for ext, folders in groups.items():
        tree += ext.encode() + b"\0"
        for folder, entries in folders.items():
            tree += folder.encode() + b"\0" + b"".join(entries) + b"\0"
        tree += b"\0"
    tree += b"\0"
    out = struct.pack("<7I", 0x55AA1234, 2, len(tree), len(body), 0, 48, 0) + tree + body
    out += hashlib.md5(tree).digest() + hashlib.md5(b"").digest()
    out += hashlib.md5(out).digest()
    path.write_bytes(out)


def references(raw):
    offset, count = struct.unpack_from("<II", raw)
    result = []
    for i in range(count):
        pos = offset + i * 16
        rid, relative = struct.unpack_from("<Qq", raw, pos)
        start = pos + 8 + relative
        result.append((rid, raw[start:raw.index(b"\0", start)].decode()))
    return result


def pack_references(refs):
    raw = bytearray(struct.pack("<II", 8, len(refs)) + bytes(16 * len(refs)))
    for i, (rid, name) in enumerate(refs):
        pos = 8 + i * 16
        struct.pack_into("<Qq", raw, pos, rid, len(raw) - (pos + 8))
        raw += name.encode() + b"\0"
    return bytes(raw)


def block_value(blocks, typ):
    return kv3_read_block(next(b.data for b in blocks if b.typ == typ)).value


def splice(host_path, out_path):
    _, version, host = read_resource(host_path)
    _, _, donor = read_resource(DONOR)
    original = list(host)
    ctrl, data, recipe = block_value(host, b"CTRL"), block_value(host, b"DATA"), block_value(donor, b"CTRL")
    bones = {norm_bone(n): i for i, n in enumerate(data["m_modelSkeleton"]["m_boneName"])}
    refs = references(next(b.data for b in host if b.typ == b"RERL"))
    for rid, name in refs:
        if rid != resource_id(name):
            raise SystemExit(f"unexpected resource id for {name}")

    base = len(host)
    host += [b for b in donor if b.typ != b"CTRL"]
    layouts, remaps = {}, {}
    for entry in recipe["meshes"]:
        layout, name = copy.deepcopy(entry["mesh"]), entry["mesh"]["m_Name"]
        layout["m_nDataBlock"] += base
        for buffer in layout["m_vertexBuffers"] + layout["m_indexBuffers"] + layout["m_toolsBuffers"]:
            buffer["m_nBlockIndex"] += base
        missing = [b for b in entry["bones"] if norm_bone(b) not in bones]
        if missing:
            raise SystemExit(f"this Abrams no longer has bones {missing}; the skin must be refitted")
        layouts[name], remaps[name] = layout, [bones[norm_bone(b)] for b in entry["bones"]]

    table, starts = list(data["m_remappingTable"]), list(data["m_remappingTableStarts"]) + [None]
    new_table, new_starts, replaced = [], [], []
    for mesh in sorted(ctrl["embedded_meshes"], key=lambda m: m["m_nMeshIndex"]):
        i, name = mesh["m_nMeshIndex"], mesh["m_Name"]
        kind = "body" if name in BODY_HOST_NAMES else "face" if name in FACE_HOST_NAMES else None
        if i != len(new_starts):
            raise SystemExit("mesh indices are not contiguous; this Abrams layout is new")
        new_starts.append(len(new_table))
        new_table += remaps[kind] if kind else table[starts[i]:starts[i + 1]]
        if kind:
            apply_donor_layout(mesh, layouts[kind])
            replaced.append(name)
    if set(replaced) != BODY_HOST_NAMES | FACE_HOST_NAMES:
        raise SystemExit(f"stock mesh names changed; only found {replaced}")
    data["m_remappingTable"], data["m_remappingTableStarts"] = new_table, new_starts
    refs.append((resource_id(recipe["material"]), recipe["material"]))

    rewritten = {b"CTRL": kv3_write_block(ctrl), b"DATA": kv3_write_block(data), b"RERL": pack_references(refs)}
    host = [Block(b.typ, rewritten[b.typ]) if b.typ in rewritten else b for b in host]
    write_resource(out_path, version, host)

    _, _, check = read_resource(out_path)
    changed = {a.typ for a, b in zip(original, check) if a.data != b.data}
    if changed != set(rewritten):
        raise SystemExit(f"unexpected block changes: {changed}")
    return recipe["material"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", type=Path, help="Deadlock install folder; uses its current Abrams as host")
    args = parser.parse_args()
    RELEASE.mkdir(parents=True, exist_ok=True)
    host = STOCK
    if args.game:
        pak = args.game / "game/citadel/pak01_dir.vpk"
        host = RELEASE / "current_stock.vmdl_c"
        host.write_bytes(read_vpk(pak)[MODEL]())
    digest = hashlib.sha256(host.read_bytes()).hexdigest()
    saved = hashlib.sha256(STOCK.read_bytes()).hexdigest()
    print("host:", host, "(same as saved stock)" if digest == saved else "(DIFFERS from saved stock)")

    spliced = RELEASE / "abrams.vmdl_c"
    material = splice(host, spliced)
    assets = read_vpk(COMPILED_ASSETS)
    body = material.removesuffix(".vmat").rpartition("/")[2]
    files = {n: load() for n, load in assets.items() if body in n or n.startswith("panorama/")}
    files[MODEL] = spliced.read_bytes()
    spliced.unlink()
    if args.game:
        host.unlink()
    vpk = RELEASE / VPK_NAME
    write_vpk(vpk, files)
    if {n: load() for n, load in read_vpk(vpk).items()} != files:
        raise SystemExit("VPK did not read back correctly")
    with zipfile.ZipFile(RELEASE / "Sully_Abrams.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(vpk, VPK_NAME)
    for name in sorted(files):
        print(f"  {len(files[name]):>9} {name}")
    print("wrote", vpk, hashlib.sha256(vpk.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
