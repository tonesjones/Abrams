"""Blue glow for Abrams' revolver, and blue lightning when it fires.

Called by compile.py. The glow turns on the self-illumination that the stock head
material already uses. The firing effects are short lists of Valve's own particle
systems: Seven's electric muzzle flash and the electric-bullet arcs, plus Abrams'
own smoke, embers and bullet.
"""
import copy
import struct

import build_skin as B
import etcpak
import numpy as np
from PIL import Image, ImageFilter
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

DIR = "models/heroes_wip/abrams/materials/"
RAW = B.ROOT / "vanilla_raw" / DIR
PNG = B.ROOT / "vanilla_extract" / DIR
GLOW = [0.08, 0.42, 1.0]
STRENGTH = 3.0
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


def value(blocks, typ=b"DATA"):
    return kv3_read_block(next(b.data for b in blocks if b.typ == typ)).value


def to_bytes(version, blocks, work):
    write_resource(work, version, blocks)
    return work.read_bytes()


def glow_mask():
    """Faint over the metal, strong along edges and engraved lines, none on the wooden grip."""
    load = lambda n: Image.open(PNG / n).convert("RGB").resize((2048, 2048), Image.LANCZOS)
    normal = np.asarray(load("abrams_gun_normal.png")).astype(float) / 255
    metal = np.asarray(load("abrams_gun_3169bff9_metal.png")).astype(float)[..., 0] / 255
    edge = sum(np.abs(np.gradient(normal[..., c], axis=a)) for c in (0, 1) for a in (0, 1))
    edge = np.clip(edge / np.percentile(edge, 97), 0, 1)
    soft = lambda a, r: np.asarray(Image.fromarray((a * 255).astype("u1")).filter(ImageFilter.GaussianBlur(r))) / 255
    lines = np.clip(soft(edge, 2) * 1.3, 0, 1)
    halo = np.clip(soft(edge, 14) * 1.2, 0, 1)
    metal = soft(metal, 3)
    return np.clip(metal * (.10 + .75 * lines + .35 * halo), 0, 1)


def mask_texture(mask):
    template = (RAW / "abrams_head_emmisive_mask_png_1f8bb825.vtex_c").read_bytes()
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


def gun_material(textures, work):
    _, version, blocks = read_resource(RAW / "abrams_gun.vmat_c")
    head = value(read_resource(RAW / "abrams_head.vmat_c")[2])
    data = value(blocks)
    pick = lambda group, name: copy.deepcopy(next(p for p in head[group] if p["m_name"] == name))
    for name in ("F_OVERRIDE_BLOOM_AMOUNT", "F_SELF_ILLUM"):
        data["m_intParams"].append(pick("m_intParams", name))
    floats = {"g_flOverrideBloomAmount1": 6.0, "g_flSelfIllumAlbedoFactor1": 0.0,
              "g_flSelfIllumFresnelMaskExponent": 5.0, "g_flSelfIllumScale1": STRENGTH}
    vectors = {"g_vSelfIllumFresnelMaskTint1": [1.0, 1.0, 1.0, 0.0],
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


def effect(children, work):
    import keyvalues3 as kv3
    ref = value(read_resource(RAW / "abrams_gun.vmat_c")[2])["m_textureParams"][0]["m_pValue"]
    entries = []
    for child in children:
        flagged = copy.deepcopy(ref)
        flagged.value = child
        entries.append({"m_ChildRef": flagged})
    data = {"_class": "CParticleSystemDefinition", "m_nBehaviorVersion": 12, "m_nMaxParticles": 1,
            "m_nInitialParticles": 1, "m_controlPointConfigurations": [{"m_name": "preview"}], "m_Children": entries}
    refs = B.pack_references([(B.resource_id(c), c) for c in children])
    return to_bytes(1, [Block(b"RERL", refs), Block(b"DATA", kv3_write_block(data))], work)


def add(assets, work):
    # Deadlock has since replaced the colour and normal maps this material names, so ship them.
    textures = {"g_tSelfIllumMask": DIR + "sully_gun_glow.vtex", "g_tColor": DIR + "sully_gun_color.vtex",
                "g_tNormalRoughness": DIR + "sully_gun_normal.vtex"}
    assets[textures["g_tSelfIllumMask"] + "_c"] = mask_texture(glow_mask())
    assets[textures["g_tColor"] + "_c"] = (RAW / "abrams_gun_color_png_3169bff9.vtex_c").read_bytes()
    assets[textures["g_tNormalRoughness"] + "_c"] = (RAW / "abrams_gun_normal_png_cb93dfa9.vtex_c").read_bytes()
    assets[DIR + "abrams_gun.vmat_c"] = gun_material(textures, work)
    for name, children in EFFECTS.items():
        assets[name + "_c"] = effect(children, work)
