"""Copy the stock Abrams files the Sully skin needs out of Deadlock. Only reads the game. Needs nothing but Python.

    python export_stock.py
    python export_stock.py --game "D:/SteamLibrary/steamapps/common/Deadlock"
"""
import argparse
import re
import struct
import sys
import zipfile
from pathlib import Path

GAME = "C:/Program Files (x86)/Steam/steamapps/common/Deadlock"
PART = 20_000_000      # bytes in one zip, before compression
WANTED = re.compile(r"""^(
    models/heroes_wip/abrams/(abrams\.\w+|clips/.*|.*\.vmat_c)
  | models/heroes_wip/abrams/materials/abrams_coat_vmat_g_t(nprtransmissivecolor|tintmaskrimlightmask)_\w+\.vtex_c
  | animgraphs/animgraph2/hero/.*abrams.*
  | particles/(abilities/(abrams|bull)|weapon_fx/bull)/.*
  | particles/abilities/bull_[^/]*
  | sounds/(abilities|weapons|player/footsteps|player/movement)/abrams/.*
  | soundevents/.*(abrams|bull).*
  | scripts/(heroes|abilities)\.vdata_c
  | maps/ui/(hero_prefabs/abrams|hero_postgame_portrait/abrams_postgame_portrait)\.vpk
)$""", re.X)
OURS = re.compile(r"abrams|/bull")
EFFECT = re.compile(rb"particles/(?:abilities/(?:abrams|bull)/|abilities/bull_|weapon_fx/bull/)[\w/]+\.vpcf")


def index(path):
    """{name: (preload, archive, offset, length)} of a version 2 VPK."""
    with open(path, "rb") as f:
        magic, version, size = struct.unpack("<III", f.read(12))
        if magic != 0x55AA1234 or version != 2:
            sys.exit(f"{path} is not a version 2 VPK")
        f.read(16)
        tree = f.read(size)
    at, out = 0, {}

    def text():
        nonlocal at
        end = tree.index(b"\0", at)
        value, at = tree[at:end].decode("utf-8", "replace"), end + 1
        return value
    while ext := text():
        while folder := text():
            while name := text():
                _, extra, archive, offset, length, _ = struct.unpack_from("<IHHIIH", tree, at)
                preload = tree[at + 18:at + 18 + extra]
                at += 18 + extra
                out[("" if folder == " " else folder + "/") + f"{name}.{ext}"] = preload, archive, offset, length
    return out, 28 + size


def reader(path):
    files, base = index(path)
    handles = {}

    def load(name):
        preload, archive, offset, length = files[name]
        if not length:
            return preload
        if archive not in handles:
            handles[archive] = open(path if archive == 0x7FFF else path.replace("_dir.vpk", f"_{archive:03}.vpk"), "rb")
        f = handles[archive]
        f.seek(offset + (base if archive == 0x7FFF else 0))
        data = preload + f.read(length)
        if len(data) != len(preload) + length:
            sys.exit(f"{name} could not be read in full. Verify the game files in Steam and try again.")
        return data
    return files, load


def shared(files, load):
    """Abrams' effects that files of other heroes also use."""
    lines = []
    for name in sorted(files, key=lambda n: files[n][1:3]):
        if name.endswith((".vpcf_c", ".vmdl_c")) and not OURS.search(name) and files[name][3] < 40_000_000:
            for effect in sorted(set(EFFECT.findall(load(name)))):
                lines.append(f"{effect.decode()}\t{name}")
    return "\n".join(sorted(lines)) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", default=GAME, help="Deadlock install folder")
    pak = Path(parser.parse_args().game) / "game/citadel/pak01_dir.vpk"
    if not pak.is_file():
        sys.exit(f"Deadlock was not found at {pak}\nRun again with --game and the folder Steam shows under Browse local files.")
    files, load = reader(str(pak))
    names = sorted(n for n in files if WANTED.match(n))
    print(f"found {len(names)} stock Abrams files; checking which effects other heroes share (a minute or two)", flush=True)
    items = [("shared_effects.txt", shared(files, load).encode())] + [(n, load(n)) for n in names]
    parts, size = [[]], 0
    for item in items:
        if parts[-1] and size + len(item[1]) > PART:
            parts.append([])
            size = 0
        parts[-1].append(item)
        size += len(item[1])
    here = Path(__file__).resolve().parent
    for i, part in enumerate(parts, 1):
        out = here / f"abrams_stock_{i}_of_{len(parts)}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in part:
                z.writestr(name, data)
        print(f"wrote {out}  ({out.stat().st_size / 1e6:.1f} MB)")
    for folder in ("models", "animgraphs", "particles", "sounds", "soundevents", "scripts", "maps"):
        print(f"  {sum(n.startswith(folder + '/') for n in names):4} {folder}")
    print("Done. Upload every abrams_stock zip to the chat.")


if __name__ == "__main__":
    main()
