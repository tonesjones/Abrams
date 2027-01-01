"""Check that a new build differs from an older one only in the full-size hero scene's camera.

    python tools/check_camera.py 17fffe6
    python tools/check_camera.py OLD.zip NEW.zip

Each argument is a zip or VPK, or a git revision whose release/rich/Sully_Abrams_Rich.zip is read. With one
argument the new build is release/rich/Sully_Abrams_Rich.zip as it is on disk. The check stops with an error if
any other file in the package changed, if any other entity or key in the scene changed, or if the camera's yaw or
roll changed. It prints the old and new camera.
"""
import io
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost")]
import build_skin as B
from resource_io import kv3_read_block, read_resource

SCENE = "maps/ui/hero_prefabs/abrams"
ZIP = "release/rich/Sully_Abrams_Rich.zip"


def package(source, folder):
    """The files of a build, from a zip, a VPK or a git revision."""
    path = Path(source)
    if path.exists():
        raw = path.read_bytes()
    else:
        raw = subprocess.run(["git", "-C", str(ROOT), "show", f"{source}:{ZIP}"], capture_output=True, check=True).stdout
    if raw[:2] == b"PK":
        raw = zipfile.ZipFile(io.BytesIO(raw)).read(B.VPK_NAME)
    return vpk(raw, folder)


def vpk(raw, folder):
    path = Path(tempfile.mkstemp(dir=folder, suffix=".vpk")[1])
    path.write_bytes(raw)
    return {name: load() for name, load in B.read_vpk(path).items()}


def plain(value):
    """A value that compares by content, not by object."""
    if type(value).__name__ == "flagged_value":
        return "flagged", plain(value.value), repr(value.flags)
    if isinstance(value, (str, bytes, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    return [plain(v) for v in value]


def entities(raw, folder):
    path = Path(tempfile.mkstemp(dir=folder)[1])
    path.write_bytes(raw)
    data = next(b for b in read_resource(path)[2] if b.typ == b"DATA")
    return [plain(dict(e["keyValues3Data"]["values"])) for e in kv3_read_block(data.data).value["m_entityKeyValues"]]


def check(old_source, new_source):
    with tempfile.TemporaryDirectory() as folder:
        old, new = package(old_source, folder), package(new_source, folder)
        if set(old) != set(new):
            raise SystemExit(f"files added or removed: {sorted(set(old) ^ set(new))}")
        changed = [n for n in old if old[n] != new[n]]
        if changed != [f"{SCENE}.vpk"]:
            raise SystemExit(f"expected only {SCENE}.vpk to change, found {changed}")
        old, new = vpk(old[changed[0]], folder), vpk(new[changed[0]], folder)
        ents = f"{SCENE}/entities/default_ents.vents_c"
        changed = [n for n in old if old[n] != new.get(n)]
        if set(old) != set(new) or changed != [ents]:
            raise SystemExit(f"expected only {ents} to change in the scene, found {changed}")
        old, new = entities(old[ents], folder), entities(new[ents], folder)
        if len(old) != len(new):
            raise SystemExit("the scene has a different number of entities")
        cameras = []
        for a, b in zip(old, new):
            keys = {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
            if not keys:
                continue
            if a.get("classname") != "point_camera" or not keys <= {"origin", "angles"}:
                raise SystemExit(f"{a.get('classname')} changed: {sorted(keys)}")
            if a["angles"][1:] != b["angles"][1:]:
                raise SystemExit(f"the camera's yaw or roll changed: {a['angles']} to {b['angles']}")
            cameras.append((a, b))
        if len(cameras) != 1:
            raise SystemExit(f"expected the camera to change, found {len(cameras)} changed cameras")
        (a, b), = cameras
        print(f"camera origin {a['origin']} -> {b['origin']}")
        print(f"camera pitch {a['angles'][0]} -> {b['angles'][0]}, yaw and roll unchanged")
        print("OK: nothing else in the package changed")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    check(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else ROOT / ZIP)
