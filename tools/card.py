"""Make the flat card that shows the hero portrait on the match summary tile.

    python tools/card.py CSDK_FOLDER

The tile is a small 3D scene. scenes.py points it at the model made here, a rectangle that faces
the tile's camera and shows bull_card_psd, the portrait already in model_work/templates.vpk.
Writes model_work/scenes/card.vpk. Needs numpy, pillow and Reduced CSDK 12 (Windows).
"""
import io
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost")]
import build_skin as B
import numpy as np
import scenes
from PIL import Image

ADDON = "sully_card"
MODEL = scenes.CARD.removesuffix(".vmdl")
MATERIAL = "models/heroes_wip/abrams/materials/sully_card"
ORIGIN, (PITCH, YAW, _) = (np.array(new) for _, new in scenes.SCENES[scenes.TILE][1][:2])
FOV, ASPECT = 40, 284 / 800          # the camera's vertical field of view, and the tile's shape
DISTANCE = 60                        # inches from the camera; the scene's lights do not reach it
TOP, HEIGHT, CENTRE = .0875, .68, .58  # where the portrait sits, as fractions of the tile
SIZE = 1024
KV3 = "<!-- kv3 encoding:text:version{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d} format:%s -->\n"


def axes():
    p, y = np.radians([PITCH, YAW])
    ahead = np.array([np.cos(p) * np.cos(y), np.cos(p) * np.sin(y), -np.sin(p)])
    right = np.array([np.sin(y), -np.cos(y), 0])
    return ahead, right, np.cross(right, ahead)


def project(point):
    """Where a point in the scene lands on the tile, as fractions from its top left."""
    ahead, right, up = axes()
    q = np.asarray(point) - ORIGIN
    tall = 2 * (q @ ahead) * np.tan(np.radians(FOV / 2))
    return .5 + q @ right / tall / ASPECT, .5 - q @ up / tall


def corners(width_over_height):
    """The rectangle, from its top left clockwise as the camera sees it."""
    ahead, right, up = axes()
    tall = 2 * DISTANCE * np.tan(np.radians(FOV / 2))
    h, w = HEIGHT * tall, HEIGHT * tall * width_over_height
    x, y = (CENTRE - .5) * tall * ASPECT, (.5 - TOP) * tall
    at = ORIGIN + ahead * DISTANCE
    return [at + right * (x + i * w / 2) + up * (y - j * h) for i, j in ((-1, 0), (1, 0), (1, 1), (-1, 1))]


def textures():
    """Colour, and a mask of the figure. The bottom fades to black, so the portrait has no hard edge."""
    raw = B.read_vpk(B.TEMPLATES)["panorama/images/heroes/bull_card_psd.vtex_c"]()
    art = Image.open(io.BytesIO(raw[struct.unpack_from("<I", raw)[0]:])).convert("RGBA")
    big = np.asarray(art.resize((SIZE, SIZE), Image.LANCZOS)).astype(float)
    fade = np.clip((.97 - np.linspace(0, 1, SIZE)) / .31, 0, 1)[:, None, None]
    color = Image.fromarray((big[..., :3] * fade).round().astype("u1"))
    return art.width / art.height, color, Image.fromarray(big[..., 3].astype("u1"))


def write_source(content):
    ratio, color, mask = textures()
    folder = content / Path(MATERIAL).parent
    folder.mkdir(parents=True)
    color.save(content / f"{MATERIAL}_color.png")
    mask.save(content / f"{MATERIAL}_mask.png")
    (content / f"{MATERIAL}.vmat").write_text(f'''"Layer0"
{{
    "shader" "pbr.vfx"
    "F_ALPHA_TEST" "1"
    "F_SELF_ILLUM" "1"
    "F_RENDER_BACKFACES" "1"
    "TextureColor1" "{MATERIAL}_color.png"
    "TextureTranslucency1" "{MATERIAL}_mask.png"
    "TextureSelfIllumMask1" "[1.0 1.0 1.0 0.0]"
    "TextureNormal1" "[0.5 0.5 1.0 0.0]"
    "TextureRoughness1" "[1.0 1.0 1.0 0.0]"
    "g_flSelfIllumAlbedoFactor1" "1.0"
    "g_flSelfIllumScale1" "1.0"
    "g_flAlphaTestReference1" "0.5"
}}
''')
    turn = [1, 2, 0]                  # the compiler reads .obj files as y up
    lines = ["v %.5f %.5f %.5f" % tuple(p[turn]) for p in corners(ratio)]
    lines += ["vt 0 1", "vt 1 1", "vt 1 0", "vt 0 0", "vn %.5f %.5f %.5f" % tuple(-axes()[0][turn]),
              "usemtl card", "f 1/1/1 4/4/1 3/3/1", "f 1/1/1 3/3/1 2/2/1"]
    (content / f"{MODEL}.obj").write_text("\n".join(lines) + "\n")
    (content / f"{MODEL}.vmdl").write_text(KV3 % "modeldoc28:version{fb63b6ca-f435-4aa0-a2c7-c66ddc651dca}" + f'''{{
    rootNode = {{ _class = "RootNode" children = [
        {{ _class = "MaterialGroupList" children = [ {{ _class = "DefaultMaterialGroup" remaps = [  ]
            use_global_default = true global_default_material = "{MATERIAL}.vmat" }} ] }},
        {{ _class = "RenderMeshList" children = [ {{ _class = "RenderMeshFile" name = "card"
            filename = "{MODEL}.obj" import_scale = 1.0 }} ] }},
    ] }}
}}
''')


def main():
    csdk = Path(sys.argv[1]).resolve()
    content, game = (csdk / side / "citadel_addons" / ADDON for side in ("content", "game"))
    for folder in (content, game):
        if folder.exists():
            shutil.rmtree(folder)     # only this script writes here
        folder.mkdir(parents=True)
    shutil.copy(csdk / "game/citadel_addons/hero_image_template/addoninfo.txt", game)
    write_source(content)
    run = subprocess.run([str(csdk / "game/bin_tools/win64/resourcecompiler.exe"),
                          "-danger_mode_ignore_schema_mismatches", "-f", "-nop4", "-game",
                          str(csdk / "game/citadel"), "-i", str(content / f"{MODEL}.vmdl"), str(content / f"{MATERIAL}.vmat")],
                         capture_output=True, text=True, errors="replace", timeout=100)
    print(run.stdout[-5000:], run.stderr[-1500:])
    # the compiler also copies the game's own default textures; packing those would replace them for every model
    files = {p.relative_to(game).as_posix(): p.read_bytes() for p in game.rglob("*_c")
             if p.relative_to(game).parts[0] == "models"}
    if f"{MODEL}.vmdl_c" not in files or f"{MATERIAL}.vmat_c" not in files:
        raise SystemExit(f"the compiler did not write the card: {sorted(files)}")
    B.write_vpk(scenes.SAVED / "card.vpk", files)
    for name in sorted(files):
        print(len(files[name]), name)


if __name__ == "__main__":
    main()
