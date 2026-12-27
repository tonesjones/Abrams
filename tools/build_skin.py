"""Build a Sully Abrams addon VPK from a prepared donor and stock Abrams.

    pip install keyvalues3
    python tools/build_skin.py
    python tools/build_skin.py --skin v2
    python tools/build_skin.py --skin v2 --without effects sounds poses motion
    python tools/build_skin.py --skin fur --game "C:/Program Files (x86)/Steam/steamapps/common/Deadlock"

Without --game the stock model saved in this repo (September 2026) is the host.
With --game the host is read from the installed game, so animations, hitboxes
and the anim graph match the current patch. The game's files are only read.

--without leaves out parts of v2. The game had loaded nothing like them when v2 was made, so if something is
wrong, leave them out one at a time to find it. All of them together make the "safe" zip.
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
import scenes
from splice import BODY_HOST_NAMES, FACE_HOST_NAMES, apply_donor_layout, norm_bone

MODEL = "models/heroes_wip/abrams/abrams.vmdl_c"
STOCK = ROOT / "model_work/fullbody/stock" / MODEL
# compiled portraits, the smooth skin's material, and the stock files the fur build copies formats from
TEMPLATES = ROOT / "model_work/templates.vpk"
# skin: donor meshes, package holding its materials and textures, output folder, zip name
SKINS = {
    "smooth": (ROOT / "model_work/repaired/sulley_donor.vmdl_c", TEMPLATES,
               ROOT / "release/repaired", "Sully_Abrams.zip"),
    "fur": (ROOT / "model_work/fur/donor.vmdl_c", ROOT / "model_work/fur/assets.vpk",
            ROOT / "release/fur", "Sully_Abrams_Fur.zip"),
    "rich": (ROOT / "model_work/rich/donor.vmdl_c", ROOT / "model_work/rich/assets.vpk",
             ROOT / "release/rich", "Sully_Abrams_Rich.zip"),
    "v2": (ROOT / "model_work/v2/donor.vmdl_c", ROOT / "model_work/v2/assets.vpk",
           ROOT / "release/v2", "Sully_Abrams_v2.zip"),
}
# parts of v2 that can be left out: packages in model_work/v2 laid over the rest, except motion, which is in the meshes
EXTRAS = "effects", "sounds", "poses", "motion"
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


def rotate(a, b):
    """Quaternion product a * b, stored x, y, z, w."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]


def update_root_attachments(attachments, root):
    """Move root_motion attachments to the layout Deadlock reads since October 2026.

    Older models store them in the rotated root_motion bone space. The game now
    expects them unrotated, and without that the third-person camera never
    follows the hero. See deadlock-mod-manager issue 902.
    """
    inverse = [-root[0], -root[1], -root[2], root[3]]
    pivot = next(a["value"] for a in attachments if a["key"] == "standing_pivot")
    q = [float(v) for v in pivot["m_vInfluenceRotations"][0]]
    if abs(q[3]) > .999:
        return 0  # already in the new layout
    if abs(sum(a * b for a, b in zip(q, inverse))) < .999:
        raise SystemExit(f"unrecognised standing_pivot rotation {q}")
    count = 0
    for attachment in attachments:
        value = attachment["value"]
        for i, bone in enumerate(value["m_influenceNames"]):
            if bone != "root_motion":
                continue
            rotation = [float(v) for v in value["m_vInfluenceRotations"][i]]
            offset = [float(v) for v in value["m_vInfluenceOffsets"][i]]
            value["m_vInfluenceRotations"][i] = rotate(root, rotation)
            value["m_vInfluenceOffsets"][i] = rotate(rotate(root, offset + [0.0]), inverse)[:3]
            count += 1
    return count


def splice(host_path, donor_path, out_path):
    _, version, host = read_resource(host_path)
    _, _, donor = read_resource(donor_path)
    original = list(host)
    ctrl, data, recipe = block_value(host, b"CTRL"), block_value(host, b"DATA"), block_value(donor, b"CTRL")
    bones = {norm_bone(n): i for i, n in enumerate(data["m_modelSkeleton"]["m_boneName"])}
    refs = references(next(b.data for b in host if b.typ == b"RERL"))
    for rid, name in refs:
        if rid != resource_id(name):
            raise SystemExit(f"unexpected resource id for {name}")

    skeleton = data["m_modelSkeleton"]
    root = [float(v) for v in skeleton["m_boneRotParent"][skeleton["m_boneName"].index("root_motion")]]
    stock_rigging = {}
    for mesh in ctrl["embedded_meshes"]:
        index = mesh["m_nDataBlock"]
        mdat = kv3_read_block(host[index].data).value
        converted = update_root_attachments(mdat["m_attachments"], root)
        if converted:
            host[index] = Block(b"MDAT", kv3_write_block(mdat))
        stock_rigging[mesh["m_Name"]] = {k: mdat[k] for k in ("m_attachments", "m_hitboxsets")}
    print(f"camera anchors: {converted} converted per mesh" if converted else "camera anchors: already current")

    base = len(host)
    host += [b for b in donor if b.typ != b"CTRL"]
    layouts, remaps, kind_of = {}, {}, {}
    for entry in recipe["meshes"]:
        layout, name = copy.deepcopy(entry["mesh"]), entry["mesh"]["m_Name"]
        layout["m_nDataBlock"] += base
        for buffer in layout["m_vertexBuffers"] + layout["m_indexBuffers"] + layout["m_toolsBuffers"]:
            buffer["m_nBlockIndex"] += base
        # The compiled donor has no attachments or hitboxes; stock carries both on
        # every mesh. Without hitboxes, shots pass straight through the hero.
        mdat = kv3_read_block(host[layout["m_nDataBlock"]].data).value
        hosts = entry.get("hosts") or sorted(BODY_HOST_NAMES if name == "body" else FACE_HOST_NAMES)
        kind_of.update(dict.fromkeys(hosts, name))
        mdat.update(stock_rigging[hosts[0]])
        host[layout["m_nDataBlock"]] = Block(b"MDAT", kv3_write_block(mdat))
        missing = [b for b in entry["bones"] if norm_bone(b) not in bones]
        if missing:
            raise SystemExit(f"this Abrams no longer has bones {missing}; the skin must be refitted")
        layouts[name], remaps[name] = layout, [bones[norm_bone(b)] for b in entry["bones"]]

    table, starts = list(data["m_remappingTable"]), list(data["m_remappingTableStarts"]) + [None]
    new_table, new_starts, replaced = [], [], []
    for mesh in sorted(ctrl["embedded_meshes"], key=lambda m: m["m_nMeshIndex"]):
        i, name = mesh["m_nMeshIndex"], mesh["m_Name"]
        kind = kind_of.get(name)
        if i != len(new_starts):
            raise SystemExit("mesh indices are not contiguous; this Abrams layout is new")
        new_starts.append(len(new_table))
        new_table += remaps[kind] if kind else table[starts[i]:starts[i + 1]]
        if kind:
            apply_donor_layout(mesh, layouts[kind])
            replaced.append(name)
    if set(replaced) != set(kind_of) or not BODY_HOST_NAMES | FACE_HOST_NAMES <= set(replaced):
        raise SystemExit(f"stock mesh names changed; only found {replaced}")
    data["m_remappingTable"], data["m_remappingTableStarts"] = new_table, new_starts
    materials = recipe.get("materials") or [recipe["material"]]
    refs += [(resource_id(m), m) for m in materials]

    rewritten = {b"CTRL": kv3_write_block(ctrl), b"DATA": kv3_write_block(data), b"RERL": pack_references(refs)}
    host = [Block(b.typ, rewritten[b.typ]) if b.typ in rewritten else b for b in host]
    write_resource(out_path, version, host)

    _, _, check = read_resource(out_path)
    changed = {a.typ for a, b in zip(original, check) if a.data != b.data}
    if changed - {b"MDAT"} != set(rewritten):
        raise SystemExit(f"unexpected block changes: {changed}")
    return materials


def extras(without, game):
    """The parts of v2 that lie over the skin. With `game`, effects and poses are made again from the installed files."""
    folder, files = SKINS["v2"][0].parent, {}
    stock = read_vpk(game / "game/citadel/pak01_dir.vpk") if game else {}
    for part in EXTRAS[:-1]:
        if part in without:
            continue
        made = {n: load() for n, load in read_vpk(folder / f"{part}.vpk").items()}
        if game and part in ("effects", "poses"):
            import animation
            import effects
            make = animation.build if part == "poses" else effects.recolour

            def load(name, part=part):
                if name not in stock and name.endswith("_c"):
                    raise SystemExit(f"Valve renamed or removed {name}; build again with --without {part}")
                return stock[name]()
            made = make(load)
        elif game and part == "sounds" and set(made) - set(stock):
            raise SystemExit(f"Valve renamed or removed {min(set(made) - set(stock))}; build again with --without sounds")
        files.update(made)
    return files


def main():
    """Build, and leave no half-made files behind if something stops it."""
    temporary = set()
    try:
        build(temporary)
    except BaseException:
        for path in temporary:
            path.unlink(missing_ok=True)
        raise


def build(temporary):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", type=Path, help="Deadlock install folder; uses its current Abrams as host")
    parser.add_argument("--skin", choices=SKINS, default="smooth")
    parser.add_argument("--out", type=Path, help="write the zip here instead of the skin's release folder")
    parser.add_argument("--without", nargs="+", choices=EXTRAS, default=[], metavar="PART",
                        help="v2 only: leave out " + ", ".join(EXTRAS))
    args = parser.parse_args()
    donor, compiled, release, zip_name = SKINS[args.skin]
    if args.skin == "v2":
        if "motion" in args.without:
            donor = donor.with_name("donor_still.vmdl_c")
        if set(args.without) == set(EXTRAS):
            zip_name = "Sully_Abrams_v2_safe.zip"
        elif args.without:                                    # never over the full zip
            zip_name = f"Sully_Abrams_v2_without_{'_'.join(sorted(set(args.without)))}.zip"
    elif args.without:
        parser.error("--without goes with --skin v2")
    release = args.out or release
    release.mkdir(parents=True, exist_ok=True)
    host = STOCK
    if args.game:
        pak = args.game / "game/citadel/pak01_dir.vpk"
        host = release / "current_stock.vmdl_c"
        temporary.add(host)
        host.write_bytes(read_vpk(pak)[MODEL]())
    digest = hashlib.sha256(host.read_bytes()).hexdigest()
    saved = hashlib.sha256(STOCK.read_bytes()).hexdigest()
    print("host:", host, "(same as saved stock)" if digest == saved else "(DIFFERS from saved stock)")

    spliced = release / "abrams.vmdl_c"
    temporary.add(spliced)
    materials = splice(host, donor, spliced)
    portraits = read_vpk(TEMPLATES)
    files = {n: load() for n, load in portraits.items() if n.startswith("panorama/")}
    if args.skin != "smooth":
        for package in dict.fromkeys((SKINS["fur"][1], compiled)):      # rich holds only what differs from fur
            files.update({n: load() for n, load in read_vpk(package).items()})
        if args.skin == "v2":
            files.update(extras(args.without, args.game))
        files.update(scenes.build(read_vpk, write_vpk, resource_id, pack_references, args.game))
    else:
        body = materials[0].removesuffix(".vmat").rpartition("/")[2]
        files.update({n: load() for n, load in read_vpk(compiled).items() if body in n})
    files[MODEL] = spliced.read_bytes()
    spliced.unlink()
    if args.game:
        host.unlink()
    vpk = release / VPK_NAME
    write_vpk(vpk, files)
    if {n: load() for n, load in read_vpk(vpk).items()} != files:
        raise SystemExit("VPK did not read back correctly")
    with zipfile.ZipFile(release / zip_name, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(vpk, VPK_NAME)
    for name in sorted(files):
        print(f"  {len(files[name]):>9} {name}")
    print("wrote", vpk, hashlib.sha256(vpk.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
