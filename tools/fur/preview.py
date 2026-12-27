"""Check the finished fur VPK and draw it with Deadlock-like rules. Nothing here is packaged.

    pip install bpy numba etcpak keyvalues3 meshoptimizer numpy pillow scipy
    python tools/fur/preview.py check
    python tools/fur/preview.py draw out.png idle:.3:quarter:body bind:0:front:head
    python tools/fur/preview.py closeup out.png [clip:time:degrees[:height] ...]
    python tools/fur/preview.py game out.png [clip:time:bone:degrees:distance:height[:elevation] ...]

`closeup` uses a near perspective camera and any of Abrams' 300 clips (see clips.py); by default it
draws `ui_pose`, the closest match to the match summary screen. It needs no Blender.
For `draw`, a shot is clip:time:view:framing. Clips: bind, idle, run, melee, slide, charge, leap.
Views: front quarter side back. Framings: body head gun tail. Back faces are culled and
vertex normals are used as given, which is how the game draws the fur; Blender is not.

`game` is `closeup` lit like the game's cartoon (NPR) shading. The decompiled shader does not include that code,
and the game's global settings are not public, so both the formulas and the numbers in NPR are a fit to
release/fur/in_game.png, not a copy. Any command takes --vpk FILE to look at another package.
"""
import io
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import build_skin as B
import numpy as np
import repair_mesh as R
from resource_io import kv3_read_block, read_resource

VPK = ROOT / "release/rich/pak69_dir.vpk"
CLIPS = {"idle": "primary_stand_idle", "run": "primary_run_n", "melee": "melee_quick_1",
         "slide": "slide_forward", "charge": "ability_charge", "leap": "ability_leap_smash"}
VIEWS = {"front": (0, -9, .6), "quarter": (-6, -7, 1.5), "side": (-9, 0, .5), "back": (2.5, 8, 2)}


def resource(raw):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "r.bin"
        path.write_bytes(raw)
        return read_resource(path)[2]


def meshes(files):
    """Yield (mesh name, material, position, normal, uv, bones, weights, faces) from the packed model."""
    blocks = resource(files[B.MODEL]())
    data, ctrl = B.block_value(blocks, b"DATA"), B.block_value(blocks, b"CTRL")
    starts = list(data["m_remappingTableStarts"]) + [None]
    for m in ctrl["embedded_meshes"]:
        i = m["m_nMeshIndex"]
        remap = np.array(data["m_remappingTable"][starts[i]:starts[i + 1]])
        mdat = kv3_read_block(blocks[m["m_nDataBlock"]].data).value
        assert mdat["m_hitboxsets"] and mdat["m_attachments"], m["m_Name"]
        for call, vb, ib in zip(mdat["m_sceneObjects"][0]["m_drawCalls"], m["m_vertexBuffers"], m["m_indexBuffers"]):
            v, faces = R.decode_vertices(blocks, vb), R.decode_indices(blocks, ib).reshape(-1, 3)
            assert faces.max() < len(v), m["m_Name"]
            fields = vb["m_inputLayoutFields"]
            half = fields[1]["m_Format"] == 34
            uv = v[:, 12:16].copy().view("<f2" if half else "<i2") / (1.0 if half else 32767.0)
            normal = R.unpack_frames(v[:, 16:20].copy().view("<u4")[:, 0].astype(np.int64))[0]
            if fields[3]["m_Format"] == 30 and len(fields) > 4 and vb["m_nElementSizeInBytes"] == 28:
                bones, weights = v[:, 20:24].astype(int), v[:, 24:28] / 255.0
            elif len(fields) == 4:
                bones, weights = v[:, 20:24].astype(int), np.eye(4)[np.zeros(len(v), int)]
            else:
                continue                                   # stock layouts this tool does not need
            bones = remap[np.minimum(bones, len(remap) - 1)]
            yield (m["m_Name"], str(call["m_material"].value), v[:, :12].copy().view("<f4").astype(float),
                   normal, uv.astype(float), bones, weights, faces)


def check():
    import vpk
    files = B.read_vpk(VPK)
    print("archive checksums:", vpk.open(str(VPK)).verify())
    for name, load in files.items():
        if name.endswith((".vmat_c", ".vpcf_c")):
            refs = next((b.data for b in resource(load()) if b.typ == b"RERL"), None)
            for rid, ref in B.references(refs) if refs else ():
                assert rid == B.resource_id(ref), ref
                if ref + "_c" not in files:
                    print("  from the game:", ref)
    for name, material, p, n, _, _, w, f in meshes(files):
        face = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
        away = ((face * n[f].mean(1)).sum(1) < 0).mean()
        print(f"{name:24}{material.rpartition('/')[2]:28}{len(p):7} verts {len(f):7} tris  "
              f"{away:6.2%} faces against their normals  weights {w.sum(1).min():.2f}")


def decode(files, name):
    """The largest level of a packed BC7 texture, as 8-bit RGBA."""
    from PIL import Image
    raw = files[name + "_c"]()
    head = next(b.data for b in resource(raw[:struct.unpack_from("<I", raw)[0]]) if b.typ == b"DATA")
    w, h = struct.unpack_from("<HH", head, 20)
    dds = (b"DDS " + struct.pack("<7I", 124, 0x81007, h, w, w * h, 0, 1) + bytes(44)
           + struct.pack("<2I4s5I", 32, 4, b"DX10", 0, 0, 0, 0, 0) + struct.pack("<5I", 0x1000, 0, 0, 0, 0)
           + struct.pack("<5I", 98, 3, 0, 1, 0))           # 98 is BC7
    return np.asarray(Image.open(io.BytesIO(dds + raw[-w * h:])).convert("RGBA"))


def unpack_normal(a):
    """Tangent-space normal and roughness, the way pbr.slang reads them."""
    x, y = a[..., 0] / 255.0 + a[..., 1] / 255.0 - 1.00392, a[..., 0] / 255.0 - a[..., 1] / 255.0
    n = np.dstack([x, y, 1 - np.abs(x) - np.abs(y)])
    return np.dstack([n / np.linalg.norm(n, axis=2, keepdims=True), a[..., 2] / 255.0])


def texture(files, material, slot="g_tColor"):
    """Colour (linear) with alpha, or the unpacked normal map, from a packed material."""
    if material + "_c" not in files:
        return np.full((1, 1, 4), .2, "f4") if slot == "g_tColor" else np.array([[[0, 0, 1, .8]]], "f4")
    data = kv3_read_block(next(b.data for b in resource(files[material + "_c"]()) if b.typ == b"DATA")).value
    name = str(next(t["m_pValue"].value for t in data["m_textureParams"] if t["m_name"] == slot))
    if slot != "g_tColor":
        try:
            return unpack_normal(decode(files, name)).astype("f4")
        except Exception:                                  # the tiny flat normal map is not BC7
            return np.array([[[0, 0, 1, .8]]], "f4")
    a = decode(files, name) / 255.0
    a[..., :3] **= 2.2
    return a.astype("f4")


def pose(shots, parts, names):
    """Deform the packed meshes with stock clips in Blender. Yields (shot, meshes, centre, view, width)."""
    import bpy
    from mathutils import Vector
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(ROOT / "model_work/fullbody/stock/abrams.gltf"))
    scene = bpy.context.scene
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    for o in list(bpy.data.objects):
        if o.type == "MESH":
            bpy.data.objects.remove(o)
    turn = np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1.0]])
    objects = []
    for k, (_, material, p, n, uv, b, w, f) in enumerate(parts):
        me = bpy.data.meshes.new(str(k))
        me.from_pydata((p @ turn.T * .0254).tolist(), [], f.tolist())
        me.normals_split_custom_set_from_vertices((n @ turn.T).tolist())
        o = bpy.data.objects.new(str(k), me)
        scene.collection.objects.link(o)
        for bone in np.unique(b[w > 1e-6]):
            group = o.vertex_groups.new(name=str(names[bone]))
            level = np.rint((w * (b == bone)).sum(1) * 255).astype(int)
            for x in np.unique(level[level > 0]):
                group.add(np.nonzero(level == x)[0].tolist(), x / 255, "REPLACE")
        o.modifiers.new("a", "ARMATURE").object = arm
        objects.append((o, material, uv, f))
    for shot in shots:
        clip, time, view, framing = shot.split(":")
        arm.animation_data_clear()
        for pb in arm.pose.bones:
            pb.matrix_basis.identity()
        if clip != "bind":
            action = next(a for a in bpy.data.actions if CLIPS[clip] in a.name)
            ad = arm.animation_data_create()
            ad.action = action
            if action.slots:
                ad.action_slot = action.slots[0]
            lo, hi = action.frame_range
            scene.frame_set(int(lo + (hi - lo) * float(time)))
        bpy.context.view_layer.update()
        at = lambda bone: arm.matrix_world @ arm.pose.bones[bone].head
        centre, width = {"body": ((at("head") + at("pelvis")) / 2 + Vector((0, 0, -.45)), 3.4),
                         "head": (at("head") + Vector((0, -.4, -.02)), 1.0),
                         "gun": (at("hand_R") + Vector((.05, -.42, .18)), 1.5),
                         "tail": (at("pelvis") + Vector((0, .35, -.75)), 2.2)}[framing]
        graph, posed = bpy.context.evaluated_depsgraph_get(), []
        for o, material, uv, f in objects:
            e = o.evaluated_get(graph)
            m = e.to_mesh()
            p, n = np.zeros(len(m.vertices) * 3, "f4"), np.zeros(len(m.loops) * 3, "f4")
            loop = np.zeros(len(m.loops), "i4")
            m.vertices.foreach_get("co", p)
            m.corner_normals.foreach_get("vector", n)
            m.loops.foreach_get("vertex_index", loop)
            normal = np.zeros((len(m.vertices), 3))
            normal[loop] = n.reshape(-1, 3)
            posed.append((material, p.reshape(-1, 3).astype(float), normal, uv, f.astype(np.int64)))
        yield shot, posed, np.array(centre), np.array(VIEWS[view], float), width


def rasteriser():
    import numba

    @numba.njit(cache=True)
    def fill(P, F, N, U, T, Z, C, L1, L2, V, glow, scale, power, ox, oy):
        H, W = Z.shape
        h, w = T.shape[:2]
        for q in range(len(F)):
            a, b, c = F[q]
            ax, ay, az = P[a]
            bx, by, bz = P[b]
            cx, cy, cz = P[c]
            A = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            if A >= -1e-9:                                 # faces away: culled
                continue
            for y in range(max(0, int(min(ay, by, cy))), min(H - 1, int(max(ay, by, cy)) + 1) + 1):
                for x in range(max(0, int(min(ax, bx, cx))), min(W - 1, int(max(ax, bx, cx)) + 1) + 1):
                    px, py = x + .5, y + .5
                    u = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / A
                    v = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / A
                    t = 1 - u - v
                    if u < 0 or v < 0 or t < 0:
                        continue
                    z = u * az + v * bz + t * cz
                    if z <= Z[y, x]:
                        continue
                    n = u * N[a] + v * N[b] + t * N[c]
                    n = n / (np.sqrt((n * n).sum()) + 1e-9)
                    s = u * U[a] + v * U[b] + t * U[c]
                    texel = T[int((s[1] + oy) % 1.0 * h) % h, int((s[0] + ox) % 1.0 * w) % w]
                    facing = min(1.0, max(0.0, (n * V).sum()))
                    if glow:
                        k = texel[3] * scale
                        if power < 0:
                            k *= (1 - facing) ** -power
                        elif power > 0:
                            k *= facing ** power
                        for i in range(3):
                            C[y, x, i] += texel[i] * k
                    else:
                        light = .5 + .18 * facing + .62 * max(0.0, (n * L1).sum()) + .3 * max(0.0, (n * L2).sum())
                        Z[y, x] = z
                        for i in range(3):
                            C[y, x, i] = texel[i] * light
    return fill


def draw(out, shots, size=960):
    import gun
    from PIL import Image, ImageDraw
    files = B.read_vpk(VPK)
    names = B.block_value(resource(files[B.MODEL]()), b"DATA")["m_modelSkeleton"]["m_boneName"]
    parts = [m for m in meshes(files) if "lod" not in m[0]]
    maps = {m: texture(files, m) for m in {p[1] for p in parts}}
    fill = rasteriser()
    sheet = Image.new("RGB", (480 * min(4, len(shots)), 480 * -(-len(shots) // 4)))
    for i, (shot, posed, centre, view, width) in enumerate(pose(shots, parts, names)):
        view /= np.linalg.norm(view)
        right = np.cross([0, 0, 1.0], view)
        right /= np.linalg.norm(right)
        up, s = np.cross(view, right), size / width
        depth = np.full((size, size), -1e9)
        image = np.ones((size, size, 3)) * [.03, .02, .017]
        lights = [right * .55 + up * .55 + view * .65, -right * .8 + up * .3 - view * .3]
        lights = [q / np.linalg.norm(q) for q in lights]
        for material, p, n, uv, f in sorted(posed, key=lambda m: "glow_" in m[0]):
            q = p - centre
            screen = np.stack([q @ right * s + size / 2, size / 2 - q @ up * s, q @ view], 1)
            layer = gun.LAYERS.get(material.rpartition("glow_")[2].removesuffix(".vmat")) if "glow_" in material else None
            settings = (True, layer["scale"], layer["alpha_angle"], .4 * i * layer["scroll"][0] % 1,
                        .4 * i * layer["scroll"][1] % 1) if layer else (False, 1.0, 0.0, 0.0, 0.0)
            fill(screen, f, n, uv, maps[material], depth, image, *lights, view, *settings)
        image = np.clip(image / (1 + .18 * image), 0, 1) ** (1 / 2.2)
        tile = Image.fromarray((image * 255).astype("u1")).resize((480, 480), Image.LANCZOS)
        ImageDraw.Draw(tile).text((6, 6), shot, fill="white")
        sheet.paste(tile, (480 * (i % 4), 480 * (i // 4)))
    sheet.save(out)


def lit_rasteriser():
    """Like rasteriser(), with normal maps and highlights. Perspective: P holds 1 / depth."""
    import numba

    @numba.njit(cache=True)
    def fill(P, X, F, N, U, T, M, Z, C, L, S, eye):
        H, W = Z.shape
        h, w = T.shape[:2]
        mh, mw = M.shape[:2]
        for q in range(len(F)):
            a, b, c = F[q]
            ax, ay, az = P[a]
            bx, by, bz = P[b]
            cx, cy, cz = P[c]
            A = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            if A >= -1e-9:
                continue
            e1, e2, d1, d2 = X[b] - X[a], X[c] - X[a], U[b] - U[a], U[c] - U[a]
            det = d1[0] * d2[1] - d2[0] * d1[1]
            tu, tv = np.zeros(3), np.zeros(3)
            if abs(det) > 1e-12:
                tu, tv = (e1 * d2[1] - e2 * d1[1]) / det, (e2 * d1[0] - e1 * d2[0]) / det
                tu /= np.sqrt((tu * tu).sum()) + 1e-9
                tv /= np.sqrt((tv * tv).sum()) + 1e-9
            for y in range(max(0, int(min(ay, by, cy))), min(H - 1, int(max(ay, by, cy)) + 1) + 1):
                for x in range(max(0, int(min(ax, bx, cx))), min(W - 1, int(max(ax, bx, cx)) + 1) + 1):
                    px, py = x + .5, y + .5
                    u = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / A
                    v = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / A
                    t = 1 - u - v
                    if u < 0 or v < 0 or t < 0:
                        continue
                    z = u * az + v * bz + t * cz
                    if z <= Z[y, x]:
                        continue
                    Z[y, x] = z
                    u, v, t = u * az / z, v * bz / z, t * cz / z
                    n = u * N[a] + v * N[b] + t * N[c]
                    n = n / (np.sqrt((n * n).sum()) + 1e-9)
                    s = u * U[a] + v * U[b] + t * U[c]
                    m = M[int(s[1] % 1.0 * mh) % mh, int(s[0] % 1.0 * mw) % mw]
                    n = n + (tu * m[0] + tv * m[1]) / max(m[2], .1)
                    n = n / np.sqrt((n * n).sum())
                    texel = T[int(s[1] % 1.0 * h) % h, int(s[0] % 1.0 * w) % w]
                    view = eye - (u * X[a] + v * X[b] + t * X[c])
                    view = view / np.sqrt((view * view).sum())
                    r4 = max(m[3], .05) ** 4
                    for i in range(3):
                        C[y, x, i] = texel[i] * (.42 + .15 * max(0.0, (n * view).sum()))
                    for k in range(len(L)):
                        d = max(0.0, (n * L[k]).sum())
                        half = view + L[k]
                        half = half / np.sqrt((half * half).sum())
                        g = max(0.0, (n * half).sum()) ** 2 * (r4 - 1) + 1
                        spec = .04 * r4 / (4 * g * g * max(.15, (view * half).sum()) ** 2 * (4 * np.sqrt(r4) + 2)) * 4
                        for i in range(3):
                            C[y, x, i] += S[k, i] * d * (texel[i] + min(spec, 6.0))
    return fill


def closeup(out, shots=("ui_pose:0:65", "ui_pose:0:115"), width=1200, height=1000, distance=62, focal=1000):
    """Near perspective views with gloss and normal maps, aimed at the neck unless a shot adds a
    height in inches: clip:time:degrees:height. Degrees: 0 is his front, 90 his left."""
    from PIL import Image
    from clips import Abrams
    files, body, fill = B.read_vpk(VPK), Abrams(), lit_rasteriser()
    parts = [m for m in meshes(files) if "lod" not in m[0] and "glow_" not in m[1]]
    maps = {m: texture(files, m) for m in {p[1] for p in parts}}
    relief = {m: texture(files, m, "g_tNormalRoughness") for m in maps}
    colours = np.array([[.75, .72, .66], [.30, .36, .45]])
    sheet = Image.new("RGB", (width * len(shots), height))
    for i, shot in enumerate(shots):
        clip, time, angle, *raise_ = shot.split(":")
        world = body.pose(clip, float(time))
        move, target = world @ np.linalg.inv(body.bind), world[body.names.index("neck_0")][:3, 3]
        target = target + [0, 0, float(raise_[0]) if raise_ else 0]
        a = np.radians(float(angle))
        back = np.array([np.cos(a), np.sin(a), -.05])
        eye, back = target + back * distance, back / np.linalg.norm(back)
        right = np.cross([0, 0, 1.0], back)
        right /= np.linalg.norm(right)
        up = np.cross(back, right)
        lights = [q / np.linalg.norm(q) for q in (right * .55 + up * .55 + back * .65, -right * .8 + up * .3 - back * .3)]
        depth, image = np.full((height, width), -1e9), np.ones((height, width, 3)) * [.03, .02, .017]
        for _, material, p, n, uv, bones, weights, f in parts:
            m = np.einsum("vk,vkij->vij", weights, move[bones])
            q = np.einsum("vij,vj->vi", m[:, :3, :3], p) + m[:, :3, 3] - eye
            n = np.einsum("vij,vj->vi", m[:, :3, :3], n)
            n /= np.linalg.norm(n, axis=1, keepdims=True)
            z = -(q @ back)
            f = f[(z[f] > 2).all(1)].astype(np.int64)
            z = np.maximum(z, .5)
            screen = np.stack([q @ right / z * focal + width / 2, height / 2 - q @ up / z * focal, 1 / z], 1)
            fill(screen, q, f, n, uv, maps[material], relief[material], depth, image, np.array(lights), colours, np.zeros(3))
        image = np.clip(image / (1 + .18 * image), 0, 1) ** (1 / 2.2)
        sheet.paste(Image.fromarray((image * 255).astype("u1")), (width * i, 0))
    sheet.save(out)


# The game's global NPR settings are not public. These are fitted by eye to release/fur/in_game.png. Names follow
# the shader's g_flNPR... settings where it has one. Colours are linear. Light directions are (right, up, to viewer).
NPR = dict(
    sun_direction=(.45, .65, .60), sun=(2.13, 1.00, .90),
    fill_direction=(-.80, .20, .10), fill=(.16, .19, .24),
    sky=(1.22, .96, .51), ground=(.76, .48, .21),
    direct_light_wrap=.45, diffuse_step_sharpness=1.6, diffuse_pbr_blend=.55,
    specular_reflectance=.035, specular_tint=.5, specular_roughness_bias=0.0, specular_steps=2,
    specular_step_sharpness=3.0, specular_peak=4.0,
    rim_falloff=2.6, rim_strength=.75, rim_wrap=.6, rim_up_ramp=(-.7, .5), rim_albedo=.55,
    transmission=.9, sheen=1.0, self_illum=.45, exposure=1.0, shoulder=.18, haze=(.049, .027, .013),
    background=(.085, .050, .033),
    missing_colour=(.10, .075, .11),               # a material left to the game: only the book
    missing_roughness=.8,
)
# what the shader declares for a slot whose texture is not packed (Default4 and default_black_mask)
DEFAULTS = {"g_tColor": None, "g_tNormalRoughness": None, "g_tTintMaskRimLightMask": (1, 1, 1, 0),
            "g_tNprTransmissiveColor": (0, 0, 0, 0), "g_tSheen": (.5, .5, .5, .5), "g_tSelfIllumMask": (0, 0, 0, 0)}
DXGI = {1: (71, .5), 2: (77, 1), 4: (28, 4), 20: (98, 1), 21: (83, 1), 27: (80, .5)}      # vtex format: DDS, bytes a pixel


def pixels(files, name):
    """The largest level of a packed texture in any of the usual formats, as floats from 0 to 1."""
    from PIL import Image
    raw = files[name + "_c"]()
    head = next(b.data for b in resource(raw[:struct.unpack_from("<I", raw)[0]]) if b.typ == b"DATA")
    w, h = struct.unpack_from("<HH", head, 20)
    kind, per = DXGI[head[26]]
    size = int(max(w, 4) * max(h, 4) * per)
    dds = (b"DDS " + struct.pack("<7I", 124, 0x81007, h, w, size, 0, 1) + bytes(44)
           + struct.pack("<2I4s5I", 32, 4, b"DX10", 0, 0, 0, 0, 0) + struct.pack("<5I", 0x1000, 0, 0, 0, 0)
           + struct.pack("<5I", kind, 3, 0, 1, 0))
    image = Image.open(io.BytesIO(dds + raw[-size:]))
    a = np.asarray(image if image.mode == "L" else image.convert("RGBA"), "f4") / 255.0
    return np.dstack([a] * 4) if a.ndim == 2 else a


def material(files, name):
    """Flags, numbers and textures of one material, ready to sample."""
    flat = {"g_tColor": (*NPR["missing_colour"], 0), "g_tNormalRoughness": (0, 0, 1, NPR["missing_roughness"])}
    flat.update({k: v for k, v in DEFAULTS.items() if v is not None})
    out = {"flags": {}, "maps": {k: np.array([[v]], "f4") for k, v in flat.items()}}
    out["maps"]["g_tSheen"][..., :3] **= 2.2                                 # declared as an sRGB colour
    if name + "_c" not in files:
        return out
    data = kv3_read_block(next(b.data for b in resource(files[name + "_c"]()) if b.typ == b"DATA")).value
    for table, key in (("m_intParams", "m_nValue"), ("m_floatParams", "m_flValue"), ("m_vectorParams", "m_value")):
        for t in data.get(table, []):
            v = t[key]
            v = getattr(v, "value", v)
            out["flags"][str(t["m_name"])] = [float(getattr(x, "value", x)) for x in v] if key == "m_value" else float(v)
    for t in data["m_textureParams"]:
        slot, path = str(t["m_name"]), str(t["m_pValue"].value)
        if slot not in DEFAULTS or path + "_c" not in files:
            continue
        a = pixels(files, path)
        if slot == "g_tNormalRoughness":
            a = unpack_normal(a * 255.0).astype("f4")
        elif slot in ("g_tColor", "g_tNprTransmissiveColor", "g_tSheen"):
            a = a.copy()
            a[..., :3] **= 2.2
        out["maps"][slot] = a
    return out


def scene(files, level=""):
    """Meshes of one level of detail ('' is the close model, else 'lod2') and their materials."""
    parts = [m for m in meshes(files) if (m[0].endswith("_" + level) if level else "lod" not in m[0])]
    return parts, {m: material(files, m) for m in {p[1] for p in parts}}


def raster_passes():
    """Which triangle each pixel shows, and the additive glow drawn over it. P holds 1 / depth."""
    import numba

    @numba.njit(cache=True)
    def solid(P, F, Z, ID, UV):
        H, W = Z.shape
        for q in range(len(F)):
            a, b, c = F[q]
            ax, ay, az = P[a]
            bx, by, bz = P[b]
            cx, cy, cz = P[c]
            A = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            if A >= -1e-9:
                continue
            for y in range(max(0, int(min(ay, by, cy))), min(H - 1, int(max(ay, by, cy)) + 1) + 1):
                for x in range(max(0, int(min(ax, bx, cx))), min(W - 1, int(max(ax, bx, cx)) + 1) + 1):
                    px, py = x + .5, y + .5
                    u = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / A
                    v = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / A
                    t = 1 - u - v
                    if u < 0 or v < 0 or t < 0:
                        continue
                    z = u * az + v * bz + t * cz
                    if z <= Z[y, x]:
                        continue
                    Z[y, x] = z
                    ID[y, x] = q
                    UV[y, x, 0] = u * az / z
                    UV[y, x, 1] = v * bz / z

    @numba.njit(cache=True)
    def glow(P, X, F, N, U, T, Z, C, eye, scale, power, ox, oy):
        H, W = Z.shape
        h, w = T.shape[:2]
        for q in range(len(F)):
            a, b, c = F[q]
            ax, ay, az = P[a]
            bx, by, bz = P[b]
            cx, cy, cz = P[c]
            A = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            if A >= -1e-9:
                continue
            for y in range(max(0, int(min(ay, by, cy))), min(H - 1, int(max(ay, by, cy)) + 1) + 1):
                for x in range(max(0, int(min(ax, bx, cx))), min(W - 1, int(max(ax, bx, cx)) + 1) + 1):
                    px, py = x + .5, y + .5
                    u = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / A
                    v = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / A
                    t = 1 - u - v
                    if u < 0 or v < 0 or t < 0:
                        continue
                    z = u * az + v * bz + t * cz
                    if z <= Z[y, x]:
                        continue
                    u, v, t = u * az / z, v * bz / z, t * cz / z
                    n = u * N[a] + v * N[b] + t * N[c]
                    n = n / (np.sqrt((n * n).sum()) + 1e-9)
                    view = eye - (u * X[a] + v * X[b] + t * X[c])
                    view = view / np.sqrt((view * view).sum())
                    s = u * U[a] + v * U[b] + t * U[c]
                    texel = T[int((s[1] + oy) % 1.0 * h) % h, int((s[0] + ox) % 1.0 * w) % w]
                    facing = min(1.0, max(0.0, (n * view).sum()))
                    k = texel[3] * scale
                    if power < 0:
                        k *= (1 - facing) ** -power
                    elif power > 0:
                        k *= facing ** power
                    for i in range(3):
                        C[y, x, i] += texel[i] * k
    return solid, glow


def smooth(low, high, x):
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def shade(mat, uv, n, tu, tv, view, basis):
    """Linear colour of the pixels of one material. basis is the camera's (right, up, back)."""
    def sample(slot):
        t = mat["maps"][slot]
        h, w = t.shape[:2]
        return t[(uv[:, 1] % 1.0 * h).astype(int) % h, (uv[:, 0] % 1.0 * w).astype(int) % w]
    dot = lambda a, b: (a * b).sum(-1)
    norm = lambda a: a / (np.linalg.norm(a, axis=-1, keepdims=True) + 1e-9)
    flags, g = mat["flags"], NPR
    m = sample("g_tNormalRoughness")
    n = norm(n + (tu * m[:, :1] + tv * m[:, 1:2]) / np.maximum(m[:, 2:3], .1))
    albedo, rough = sample("g_tColor")[:, :3], np.clip(m[:, 3], .05, 1)
    sun_way, fill_way = (norm(np.array(g[k]) @ basis) for k in ("sun_direction", "fill_direction"))
    sun = np.array(g["sun"])
    nl, nv = dot(n, sun_way), np.clip(dot(n, view), 0, 1)
    # stepped, wrapped diffuse
    wrapped = np.clip((nl + g["direct_light_wrap"]) / (1 + g["direct_light_wrap"]), 0, 1)
    edge = .5 / g["diffuse_step_sharpness"]
    diffuse = smooth(.5 - edge, .5 + edge, wrapped) * (1 - g["diffuse_pbr_blend"]) + wrapped * g["diffuse_pbr_blend"]
    ambient = np.array(g["ground"]) + (np.array(g["sky"]) - g["ground"]) * (n[:, 2:3] + 1) / 2
    colour = albedo * (ambient + sun * diffuse[:, None] + np.array(g["fill"]) * np.clip(dot(n, fill_way), 0, 1)[:, None])
    # stepped highlight
    a2 = np.clip(rough + g["specular_roughness_bias"], .05, 1) ** 4
    nh = np.clip(dot(n, norm(view + sun_way)), 0, 1)
    lobe = (a2 / (nh * nh * (a2 - 1) + 1)) ** 2 * g["specular_steps"]          # 1 at the peak, then cut in steps
    cut = .5 / g["specular_step_sharpness"]
    lobe = (np.floor(lobe) + smooth(.5 - cut, .5 + cut, lobe % 1.0)) / g["specular_steps"]
    f0 = g["specular_reflectance"] * (1 + g["specular_tint"] * (albedo / (albedo.max(1, keepdims=True) + 1e-6) - 1))
    spec = lobe * np.minimum(1 / (np.pi * a2), g["specular_peak"]) * np.clip(nl, 0, 1)
    if flags.get("F_NO_SPECULAR_AT_FULL_ROUGHNESS"):
        spec = spec * (rough < .99)
    colour += f0 * spec[:, None] * sun
    # rim light, scaled by the rim light mask
    mask = sample("g_tTintMaskRimLightMask")[:, 1]
    edge_on = (1 - nv) ** g["rim_falloff"]
    facing = np.clip((nl + g["rim_wrap"]) / (1 + g["rim_wrap"]), 0, 1)
    rim = g["rim_strength"] * edge_on * facing * smooth(*g["rim_up_ramp"], n[:, 2]) * mask
    tint = np.array(flags.get("g_vNPRRimLightTint1", [1, 1, 1])[:3])
    colour += rim[:, None] * tint * sun * (1 + g["rim_albedo"] * (albedo - 1))
    # light coming through from behind
    through = np.clip((-nl + g["direct_light_wrap"]) / (1 + g["direct_light_wrap"]), 0, 1) + edge_on
    colour += sample("g_tNprTransmissiveColor")[:, :3] * sun * (g["transmission"] * through)[:, None]
    if flags.get("F_SHEEN"):                                                   # Charlie distribution, as for cloth
        s = sample("g_tSheen")
        inv = 1 / np.clip(s[:, 3], .07, 1) ** 2
        d = (2 + inv) * np.clip(1 - nh * nh, 0, 1) ** (inv / 2) / (2 * np.pi)
        nl0 = np.clip(nl, 0, 1)
        lit = d * nl0 / (4 * (nl0 + nv - nl0 * nv) + 1e-4)
        tint = np.array(flags.get("g_vSheenColorTint1", [1, 1, 1])[:3]) ** 2.2
        colour += s[:, :3] * tint * g["sheen"] * (sun * lit[:, None] + ambient * ((1 - nv) ** 3)[:, None])
    if flags.get("F_SELF_ILLUM"):
        tint = np.array(flags.get("g_vSelfIllumTint1", [1, 1, 1])[:3])
        mix = flags.get("g_flSelfIllumAlbedoFactor1", 0)
        glow = sample("g_tSelfIllumMask")[:, :1] * tint * (1 + mix * (albedo - 1))
        colour += glow * flags.get("g_flSelfIllumScale1", 1) * g["self_illum"]
    return colour


def render(parts, materials, move, target, degrees, distance, width=1200, height=1000, focal=1000,
           elevation=-2.9, fill=None, near=2.0):
    """One posed view in game-like light, drawn at twice the size and scaled down. move: a matrix per bone.
    Triangles nearer than `near` inches are left out, to see past what is in the way."""
    import gun
    from PIL import Image
    solid, glow = fill or raster_passes()
    a, e = np.radians(degrees), np.radians(elevation)
    back = np.array([np.cos(a) * np.cos(e), np.sin(a) * np.cos(e), np.sin(e)])
    eye = target + back * distance
    right = np.cross([0, 0, 1.0], back)
    right /= np.linalg.norm(right)
    up = np.cross(back, right)
    W, H, zoom = width * 2, height * 2, focal * 2
    posed = []
    for _, name, p, n, uv, bones, weights, f in parts:
        m = np.einsum("vk,vkij->vij", weights, move[bones])
        q = np.einsum("vij,vj->vi", m[:, :3, :3], p) + m[:, :3, 3] - eye
        n = np.einsum("vij,vj->vi", m[:, :3, :3], n)
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
        z = -(q @ back)
        f = f[(z[f] > near).all(1)].astype(np.int64)
        z = np.maximum(z, .5)
        screen = np.stack([q @ right / z * zoom + W / 2, H / 2 - q @ up / z * zoom, 1 / z], 1)
        posed.append((name, screen, q, n, uv, f))
    opaque = [x for x in posed if "glow_" not in x[0]]
    start = np.cumsum([0] + [len(x[1]) for x in opaque])
    screen, q, n, uv = (np.concatenate([x[i] for x in opaque]) for i in range(1, 5))
    faces = np.concatenate([x[5] + s for x, s in zip(opaque, start)])
    owner = np.repeat(np.arange(len(opaque)), [len(x[5]) for x in opaque])
    depth, ids, bary = np.full((H, W), 0.0), np.full((H, W), -1), np.zeros((H, W, 2))
    solid(screen, faces, depth, ids, bary)
    image = np.ones((H, W, 3)) * NPR["background"]
    hit = ids >= 0
    tri, (u, v) = ids[hit], bary[hit].T
    corners = faces[tri]
    mix = np.stack([u, v, 1 - u - v], 1)
    at = lambda x: np.einsum("ik,ik...->i...", mix, x[corners])
    # one tangent frame per triangle, from its texture coordinates
    e1, e2 = q[faces[:, 1]] - q[faces[:, 0]], q[faces[:, 2]] - q[faces[:, 0]]
    d1, d2 = uv[faces[:, 1]] - uv[faces[:, 0]], uv[faces[:, 2]] - uv[faces[:, 0]]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    det = np.where(np.abs(det) > 1e-12, det, np.inf)[:, None]
    tu, tv = (e1 * d2[:, 1:] - e2 * d1[:, 1:]) / det, (e2 * d1[:, :1] - e1 * d2[:, :1]) / det
    tu, tv = (t / (np.linalg.norm(t, axis=1, keepdims=True) + 1e-9) for t in (tu, tv))
    normal, coords, view = at(n), at(uv), -at(q)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-9
    view /= np.linalg.norm(view, axis=1, keepdims=True)
    colour, basis = np.zeros((len(tri), 3)), np.array([right, up, back])
    for k, x in enumerate(opaque):
        on = owner[tri] == k
        if on.any():
            colour[on] = shade(materials[x[0]], coords[on], normal[on], tu[tri[on]], tv[tri[on]], view[on], basis)
    image[hit] = colour + NPR["haze"]                                          # lifts the darks, as the game's air does
    for name, screen, q, n, uv, f in posed:
        if "glow_" in name:
            layer = gun.LAYERS[name.rpartition("glow_")[2].removesuffix(".vmat")]
            glow(screen, q, f, n, uv, materials[name]["maps"]["g_tColor"], depth, image, np.zeros(3),
                 layer["scale"], layer["alpha_angle"], .4 * layer["scroll"][0] % 1, .4 * layer["scroll"][1] % 1)
    image = image * NPR["exposure"]
    image = np.clip(image / (1 + NPR["shoulder"] * image), 0, 1) ** (1 / 2.2)
    return Image.fromarray((image * 255).astype("u1")).resize((width, height), Image.LANCZOS)


def game(out, shots=("primary_stand_idle:0.3:pelvis:28:250:14:10",), width=1000, height=1200, focal=1600):
    """clip:time:bone:degrees:distance:height[:elevation]. Like closeup, aimed at a bone, from a distance in inches."""
    from PIL import Image
    from clips import Abrams
    files, body, fill = B.read_vpk(VPK), Abrams(), raster_passes()
    parts, materials = scene(files)
    sheet = Image.new("RGB", (width * len(shots), height))
    for i, shot in enumerate(shots):
        clip, time, bone, degrees, distance, raise_, *rest = shot.split(":")
        world = body.pose(clip, float(time))
        target = world[body.names.index(bone)][:3, 3] + [0, 0, float(raise_)]
        sheet.paste(render(parts, materials, world @ np.linalg.inv(body.bind), target, float(degrees), float(distance),
                           width, height, focal, *map(float, rest), fill=fill), (width * i, 0))
    sheet.save(out)


if __name__ == "__main__":
    if "--vpk" in sys.argv:
        at = sys.argv.index("--vpk")
        VPK = Path(sys.argv[at + 1])
        del sys.argv[at:at + 2]
    if sys.argv[1:2] == ["draw"]:
        draw(sys.argv[2], sys.argv[3:])
    elif sys.argv[1:2] == ["closeup"]:
        closeup(sys.argv[2], *([sys.argv[3:]] if sys.argv[3:] else []))
    elif sys.argv[1:2] == ["game"]:
        game(sys.argv[2], *([sys.argv[3:]] if sys.argv[3:] else []))
    else:
        check()
