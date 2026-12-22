"""Materials and effects for Abrams' new pistol (shape: gun_model.py, paint: gun_textures.py).

Called by compile.py. The glow uses the self-illumination that the stock head material
already uses. All particle effects are short lists of Valve's own systems: Seven's electric
muzzle flash and the electric-bullet arcs. The smoky glow is not a particle: it is three
additive layers of geometry (glow_shells.py, glow_textures.py), so it always draws. The
material settings come from pbr.slang in SteamDatabase/GameTracking-Deadlock.
"""
import copy
import os
import struct
import tempfile

import build_skin as B
import etcpak
import numpy as np
import glow_textures
import gun_textures
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

DIR = "models/heroes_wip/abrams/materials/"
TEMPLATES = B.read_vpk(B.TEMPLATES)
GLOW = [0.08, 0.42, 1.0]
STRENGTH = 7.0
# Glow layers drawn over the pistol and horns. alpha_angle < 0 lights only the outline and > 0
# fades the outline away; scroll is texture widths per second; quantize makes veins jump.
LAYERS = {
    "rim": dict(scale=3.8, alpha_angle=-2.2, scroll=[.03, .02], quantize=0.0),
    "arcs": dict(scale=7.5, alpha_angle=0.0, scroll=[.37, .23], quantize=.09),
    "smoke": dict(scale=1.25, alpha_angle=1.4, scroll=[.05, .035], quantize=0.0),
}
FX = "particles/weapon_fx/"
EFFECTS = {
    FX + "bull/bull_muzzle_flash.vpcf": [
        FX + "gigawatt/gigawatt_muzzle_flash.vpcf",
        FX + "gigawatt/gigawatt_muzzle_flash_elec.vpcf",
        FX + "bull/bull_muzzle_flash_smoke.vpcf",
        FX + "bull/bull_muzzle_flash_ember.vpcf",
    ],
    FX + "bull/bull_shotgun_tracer.vpcf": [
        FX + "electric_bullets_tracer.vpcf",
        FX + "bull/bull_shotgun_tracer_bullet.vpcf",
    ],
}


def stock(name):
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
        f.write(TEMPLATES[DIR + name]())
    try:
        return read_resource(f.name)
    finally:
        os.unlink(f.name)


def value(blocks, typ=b"DATA"):
    return kv3_read_block(next(b.data for b in blocks if b.typ == typ)).value


def to_bytes(version, blocks, work):
    write_resource(work, version, blocks)
    return work.read_bytes()


def mask_texture(mask):
    template = TEMPLATES[DIR + "abrams_head_emmisive_mask_png_1f8bb825.vtex_c"]()
    head = struct.unpack_from("<I", template)[0]
    mips, a = [], mask * 255.0
    while a.shape[0] >= 4:
        level = np.repeat(a.round().astype("u1")[:, :, None], 4, 2)
        level[:, :, 3] = 255
        mips.append(etcpak.compress_bc4(np.ascontiguousarray(level).tobytes(), a.shape[1], a.shape[0]))
        a = a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2).mean((1, 3))
    payload = b"".join(mips[::-1])
    if len(payload) != len(template) - head:
        raise SystemExit(f"mask payload is {len(payload)}, template holds {len(template) - head}")
    return template[:head] + payload


def gun_material(name, textures, work):
    _, version, blocks = stock("abrams_gun.vmat_c")
    head = value(stock("abrams_head.vmat_c")[2])
    data = value(blocks)
    data["m_materialName"] = name
    pick = lambda group, name: copy.deepcopy(next(p for p in head[group] if p["m_name"] == name))
    for name in ("F_OVERRIDE_BLOOM_AMOUNT", "F_SELF_ILLUM"):
        data["m_intParams"].append(pick("m_intParams", name))
    floats = {"g_flOverrideBloomAmount1": 6.0, "g_flSelfIllumAlbedoFactor1": 0.0,
              "g_flSelfIllumScale1": STRENGTH}
    vectors = {"g_vSelfIllumFresnelMaskTint1": [3.0, 3.0, 3.0, 0.0],
               "g_vSelfIllumScrollSpeed1": [0.0, 0.0, 0.0, 0.0], "g_vSelfIllumTint1": GLOW + [0.0]}
    for name, number in floats.items():
        data["m_floatParams"].append(pick("m_floatParams", name) | {"m_flValue": number})
    for name, vector in vectors.items():
        data["m_vectorParams"].append(pick("m_vectorParams", name) | {"m_value": vector})
    for group in ("m_intParams", "m_floatParams", "m_vectorParams"):
        data[group].sort(key=lambda p: p["m_name"].lower())
    for param in data["m_textureParams"]:
        if param["m_name"] in textures:
            param["m_pValue"].value = textures[param["m_name"]]
    names = dict.fromkeys(str(t["m_pValue"].value) for t in data["m_textureParams"])
    new = {b"DATA": kv3_write_block(data), b"RERL": B.pack_references([(B.resource_id(n), n) for n in names])}
    return to_bytes(version, [Block(b.typ, new.get(b.typ, b.data)) for b in blocks], work)


def layer_material(name, layer, work):
    """Unlit additive layer; the texture's alpha is its opacity."""
    _, version, blocks = stock("abrams_gun.vmat_c")
    data = value(blocks)
    data["m_materialName"] = DIR + name + ".vmat"
    make = lambda pairs, key: [{"m_name": n, key: v} for n, v in sorted(pairs.items(), key=lambda p: p[0].lower())]
    data["m_intParams"] = make(dict.fromkeys(
        ("F_ADDITIVE_BLEND", "F_DISABLE_DEPTH_WRITE", "F_DO_NOT_CAST_SHADOWS", "F_TRANSLUCENT", "F_UNLIT",
         "F_USE_STATUS_EFFECTS_PROXY"), 1), "m_nValue")
    data["m_floatParams"] = make({"g_flAlbedoScrollQuantize1": layer["quantize"], "g_flOpacityScale1": 1.0,
                                  "g_flAlphaAnglePower1": layer["alpha_angle"],
                                  "g_flUnlitAdditiveScale1": layer["scale"]}, "m_flValue")
    data["m_vectorParams"] = make({"g_vAlbedoScrollSpeed1": layer["scroll"] + [0.0, 0.0],
                                   "g_vColorTint1": [1.0, 1.0, 1.0, 0.0]}, "m_value")
    maps = {str(t["m_name"]): t for t in data["m_textureParams"]}
    maps["g_tColor"]["m_pValue"].value = DIR + name + ".vtex"
    maps["g_tNormalRoughness"]["m_pValue"].value = DIR + "sully_fur_flat_n.vtex"
    maps["g_tAmbientOcclusion"]["m_pValue"].value = DIR + "sully_fur_ao.vtex"
    metal = copy.deepcopy(maps["g_tSelfIllumMask"])       # stock's black default mask
    metal["m_name"] = "g_tMetalness"
    data["m_textureParams"] = sorted([*maps.values(), metal], key=lambda t: t["m_name"].lower())
    names = dict.fromkeys(str(t["m_pValue"].value) for t in data["m_textureParams"])
    new = {b"DATA": kv3_write_block(data), b"RERL": B.pack_references([(B.resource_id(n), n) for n in names])}
    return to_bytes(version, [Block(b.typ, new.get(b.typ, b.data)) for b in blocks], work)


def effect(children, work):
    import keyvalues3 as kv3
    ref = value(stock("abrams_gun.vmat_c")[2])["m_textureParams"][0]["m_pValue"]
    entries = []
    for child in children:
        flagged = copy.deepcopy(ref)
        flagged.value = child
        entries.append({"m_ChildRef": flagged})
    data = {"_class": "CParticleSystemDefinition", "m_nBehaviorVersion": 12, "m_nMaxParticles": 1,
            "m_nInitialParticles": 1, "m_controlPointConfigurations": [{"m_name": "preview"}], "m_Children": entries}
    refs = B.pack_references([(B.resource_id(c), c) for c in children])
    return to_bytes(1, [Block(b"RERL", refs), Block(b"DATA", kv3_write_block(data))], work)


def add(assets, work, color, normal):
    """color and normal are compile.py's texture writers: (name, RGBA or RGB arrays)."""
    paint, metal, rough, glow = gun_textures.paint()
    color("sully_gun", np.dstack([paint, metal]))
    normal("sully_gun_n", rough)
    assets[DIR + "sully_gun_glow.vtex_c"] = mask_texture(glow)
    textures = {"g_tSelfIllumMask": DIR + "sully_gun_glow.vtex", "g_tColor": DIR + "sully_gun.vtex",
                "g_tNormalRoughness": DIR + "sully_gun_n.vtex", "g_tAmbientOcclusion": DIR + "sully_fur_ao.vtex"}
    assets[DIR + "sully_gun.vmat_c"] = gun_material(DIR + "sully_gun.vmat", textures, work)
    for name, children in EFFECTS.items():
        assets[name + "_c"] = effect(children, work)
    for name, layer in LAYERS.items():
        color(f"sully_glow_{name}", getattr(glow_textures, name)())
        assets[DIR + f"sully_glow_{name}.vmat_c"] = layer_material(f"sully_glow_{name}", layer, work)
