"""Check the finished fur VPK and draw it with Deadlock-like rules. Nothing here is packaged.

    pip install bpy numba etcpak keyvalues3 meshoptimizer numpy pillow scipy
    python tools/fur/preview.py check
    python tools/fur/preview.py draw out.png idle:.3:quarter:body bind:0:front:head
    python tools/fur/preview.py closeup out.png [clip:time:degrees[:height] ...]

`closeup` uses a near perspective camera and any of Abrams' 300 clips (see clips.py); by default it
draws `ui_pose`, the closest match to the match summary screen. It needs no Blender.
For `draw`, a shot is clip:time:view:framing. Clips: bind, idle, run, melee, slide, charge, leap.
Views: front quarter side back. Framings: body head gun tail. Back faces are culled and
vertex normals are used as given, which is how the game draws the fur; Blender is not.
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

VPK = ROOT / "release/fur/pak69_dir.vpk"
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
            refs = next(b.data for b in resource(load()) if b.typ == b"RERL")
            for rid, ref in B.references(refs):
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


if __name__ == "__main__":
    if sys.argv[1:2] == ["draw"]:
        draw(sys.argv[2], sys.argv[3:])
    elif sys.argv[1:2] == ["closeup"]:
        closeup(sys.argv[2], *([sys.argv[3:]] if sys.argv[3:] else []))
    else:
        check()
