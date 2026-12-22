"""Materials and effects for Abrams' new pistol (shape: gun_model.py, paint: gun_textures.py).

Called by compile.py. The glow uses the self-illumination that the stock head material
already uses. All particle effects are short lists of Valve's own systems: Seven's electric
muzzle flash, the electric-bullet arcs, and the smoky glow from Abrams' book.
"""
import copy
import struct

import build_skin as B
import etcpak
import numpy as np
import gun_textures
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

DIR = "models/heroes_wip/abrams/materials/"
RAW = B.ROOT / "vanilla_raw" / DIR
GLOW = [0.08, 0.42, 1.0]
STRENGTH = 3.0
SMOKE = "particles/sully/gun_smoke_{}.vpcf"
BOOK_GLOW = "particles/abilities/abrams/abrams_ambient_book_glow.vpcf"
# Two smoke emitters along the pistol, in weapon-bone space (inches). build_skin.py adds the
# attachments and starts the effects: one as the hero's ambient particle, one from the
# model's own particle list, which is how the book's glow is started.
HOOKS = {
    "attachments": {"sully_gun_rear": [8.0, 0.0, 8.5], "sully_gun_front": [25.0, 0.0, 9.5]},
    "ambient": [SMOKE.format("rear"), "sully_gun_rear"],
    "listed": [SMOKE.format("front"), "preview"],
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


def value(blocks, typ=b"DATA"):
    return kv3_read_block(next(b.data for b in blocks if b.typ == typ)).value


def to_bytes(version, blocks, work):
    write_resource(work, version, blocks)
    return work.read_bytes()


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


def gun_material(name, textures, work):
    _, version, blocks = read_resource(RAW / "abrams_gun.vmat_c")
    head = value(read_resource(RAW / "abrams_head.vmat_c")[2])
    data = value(blocks)
    data["m_materialName"] = name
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


def effect(children, work, attachment=None):
    import keyvalues3 as kv3
    ref = value(read_resource(RAW / "abrams_gun.vmat_c")[2])["m_textureParams"][0]["m_pValue"]
    entries = []
    for child in children:
        flagged = copy.deepcopy(ref)
        flagged.value = child
        entries.append({"m_ChildRef": flagged})
    config = {"m_name": "preview"}
    if attachment:
        config["m_drivers"] = [{"m_iControlPoint": 0, "m_iAttachType": "PATTACH_POINT_FOLLOW",
                                "m_attachmentName": attachment, "m_vecOffset": [0.0, 0.0, 0.0],
                                "m_angOffset": [0.0, 0.0, 0.0], "m_entityName": "self"}]
    data = {"_class": "CParticleSystemDefinition", "m_nBehaviorVersion": 12, "m_nMaxParticles": 1,
            "m_nInitialParticles": 1, "m_controlPointConfigurations": [config], "m_Children": entries}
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
    for name, attachment in ((SMOKE.format("rear"), "sully_gun_rear"), (SMOKE.format("front"), "sully_gun_front")):
        assets[name + "_c"] = effect([BOOK_GLOW], work, attachment)
