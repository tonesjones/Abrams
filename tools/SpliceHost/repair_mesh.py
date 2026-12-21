"""Repair the supplied Sully mesh, keeping its topology, UVs and skin weights.

Input is the accepted baseline, whose animation and crosshair were confirmed in
game. Three defects are fixed and a small donor is saved for build_skin.py:

1. The source GLB has corrupt vertex normals around the mouth, cheeks and
   armpits, which render as black smears. All tangent frames are rebuilt.
2. The fit to Abrams scaled the head and torso differently, which turned neck
   triangles inside out. The mismatch is spread smoothly over the neck.
3. The eyes sampled a solid white mask instead of the colour texture.

    pip install numpy scipy keyvalues3 meshoptimizer
    python tools/SpliceHost/repair_mesh.py
"""
import copy
import json
import struct
import sys
from pathlib import Path

import meshoptimizer
import numpy as np
import scipy.sparse as sparse
import scipy.sparse.linalg
from meshoptimizer._loader import lib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "model_work/fullbody/accepted_baseline/abrams_fullbody.vmdl_c"
SOURCE = ROOT / "model_work/import_head/sully.glb"
OUT = ROOT / "model_work/repaired/sulley_donor.vmdl_c"
# The compiled body material samples Image_0 (colour) and Image_1 (normal).
# The GLB uses those same textures for the eyes; the old eye material sampled
# Image_2, a solid white specular mask.
MATERIAL = "models/heroes_wip/abrams/materials/sulley_head_donor_body.vmat"
FIT_SCALE = 0.044 / 0.0254  # source units to inches, as in build_fullbody.py
NECK_RINGS = 5  # edge rings below the neck that absorb the mismatch
HEAD_RINGS = 2  # rings above it, on the back of the head only
CREASE_COS = np.cos(np.radians(80))
ANGLE_STEP = 2 * np.pi / 2047


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def decode_vertices(blocks, info):
    raw = meshoptimizer.decode_vertex_buffer(
        info["m_nElementCount"], info["m_nElementSizeInBytes"], blocks[info["m_nBlockIndex"]].data)
    raw = np.frombuffer(np.asarray(raw).tobytes(), np.uint8)
    return raw.reshape(info["m_nElementCount"], info["m_nElementSizeInBytes"]).copy()


def decode_indices(blocks, info):
    import ctypes
    count, size = info["m_nElementCount"], info["m_nElementSizeInBytes"]
    data = blocks[info["m_nBlockIndex"]].data
    out = ctypes.create_string_buffer(count * size)
    status = lib.meshopt_decodeIndexBuffer(
        out, ctypes.c_size_t(count), ctypes.c_size_t(size),
        (ctypes.c_ubyte * len(data)).from_buffer_copy(data), ctypes.c_size_t(len(data)))
    if status:
        raise ValueError("index buffer did not decode")
    return np.frombuffer(out.raw, "<u2" if size == 2 else "<u4").astype(int)


def encode_vertices(vertices, version_byte):
    import ctypes
    lib.meshopt_encodeVertexVersion(ctypes.c_int(version_byte & 0x0F))
    count, stride = vertices.shape
    lib.meshopt_encodeVertexBufferBound.restype = ctypes.c_size_t
    lib.meshopt_encodeVertexBuffer.restype = ctypes.c_size_t
    bound = lib.meshopt_encodeVertexBufferBound(ctypes.c_size_t(count), ctypes.c_size_t(stride))
    out = (ctypes.c_ubyte * bound)()
    raw = vertices.tobytes()
    size = lib.meshopt_encodeVertexBuffer(
        out, ctypes.c_size_t(bound), (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw),
        ctypes.c_size_t(count), ctypes.c_size_t(stride))
    return bytes(out[:size])


def tangent_basis(n):
    s = np.where(n[:, 2] >= 0, 1.0, -1.0)
    r = 1 / (s + n[:, 2])
    a = -n[:, 0] * n[:, 1] * r
    t1 = np.stack([1 - s * n[:, 0] ** 2 * r, s * a, -s * n[:, 0]], 1)
    t2 = np.stack([a, s - n[:, 1] ** 2 * r, -n[:, 1]], 1)
    return t1, t2


def octahedral_decode(packed):
    x = ((packed >> 12) & 0x3FF) * (2 / 1023) - 1
    y = ((packed >> 22) & 0x3FF) * (2 / 1023) - 1
    z = 1 - abs(x) - abs(y)
    t = np.clip(-z, 0, None)
    return unit(np.stack([x + np.where(x >= 0, -t, t), y + np.where(y >= 0, -t, t), z], 1))


def unpack_frames(packed):
    n = octahedral_decode(packed)
    t1, t2 = tangent_basis(n)
    angle = (((packed >> 1) & 0x7FF) * ANGLE_STEP)[:, None]
    return n, t1 * np.cos(angle) + t2 * np.sin(angle), packed & 1


def pack_frames(n, t, sign_bit):
    o = n / abs(n).sum(1, keepdims=True)
    x, y = o[:, 0].copy(), o[:, 1].copy()
    low = o[:, 2] < 0
    x[low] = (1 - abs(o[low, 1])) * np.where(o[low, 0] >= 0, 1, -1)
    y[low] = (1 - abs(o[low, 0])) * np.where(o[low, 1] >= 0, 1, -1)
    xy = (np.rint((x + 1) * 511.5).astype(np.int64) << 12) | (np.rint((y + 1) * 511.5).astype(np.int64) << 22)
    # Measure the angle in the basis the shader rebuilds from the quantised normal.
    t1, t2 = tangent_basis(octahedral_decode(xy))
    angle = np.arctan2((t * t2).sum(1), (t * t1).sum(1)) % (2 * np.pi)
    return xy | (np.rint(angle / ANGLE_STEP).astype(np.int64) << 1) | sign_bit


def rebuild_frames(position, uv, indices):
    """Angle-weighted normals, smooth across UV seams, split at real creases."""
    faces = indices.reshape(-1, 3)
    _, weld = np.unique(position.round(3), axis=0, return_inverse=True)
    weld = weld.reshape(-1)
    corner = position[faces]
    face_n = unit(np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0]))
    weighted = np.empty((len(faces), 3, 3))
    own = np.zeros_like(position)
    for k in range(3):
        a = unit(corner[:, (k + 1) % 3] - corner[:, k])
        b = unit(corner[:, (k + 2) % 3] - corner[:, k])
        weighted[:, k] = face_n * np.arccos(np.clip((a * b).sum(1), -1, 1))[:, None]
        np.add.at(own, faces[:, k], weighted[:, k])
    own = unit(own)
    around = [[] for _ in range(weld.max() + 1)]
    for f, k in np.ndindex(len(faces), 3):
        around[weld[faces[f, k]]].append((f, k))
    normal = np.zeros_like(position)
    for v in range(len(position)):
        f, k = np.array(around[weld[v]]).T
        keep = face_n[f] @ own[v] > CREASE_COS
        normal[v] = weighted[f[keep], k[keep]].sum(0) if keep.any() else own[v]
    normal = unit(normal)

    e1, e2 = corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0]
    d1, d2 = uv[faces[:, 1]] - uv[faces[:, 0]], uv[faces[:, 2]] - uv[faces[:, 0]]
    det = np.sign(d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1])
    face_t = (e1 * d2[:, 1:] - e2 * d1[:, 1:]) * det[:, None]
    tangent = np.zeros_like(position)
    for k in range(3):
        np.add.at(tangent, faces[:, k], face_t)
    tangent = unit(tangent - normal * (tangent * normal).sum(1, keepdims=True))
    return normal, tangent


def posed_source():
    """Body mesh of the GLB in its skinned pose: positions in Source axes, UVs."""
    raw = SOURCE.read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    doc, binary = json.loads(raw[20:20 + size]), raw[28 + size:]
    types = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
    widths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def accessor(i):
        a = doc["accessors"][i]
        view, kind, width = doc["bufferViews"][a["bufferView"]], np.dtype(types[a["componentType"]]), widths[a["type"]]
        start, step = view.get("byteOffset", 0) + a.get("byteOffset", 0), view.get("byteStride", kind.itemsize * width)
        return np.stack([np.frombuffer(binary, kind, width, start + k * step) for k in range(a["count"])])

    world = [None] * len(doc["nodes"])

    def visit(i, parent):
        node = doc["nodes"][i]
        if "matrix" in node:
            local = np.array(node["matrix"], float).reshape(4, 4).T
        else:
            x, y, z, w = node.get("rotation", [0, 0, 0, 1])
            local = np.eye(4)
            local[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            local[:3, :3] *= node.get("scale", [1, 1, 1])
            local[:3, 3] = node.get("translation", [0, 0, 0])
        world[i] = parent @ local
        for child in node.get("children", []):
            visit(child, world[i])

    for root in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        visit(root, np.eye(4))
    holder = max((n for n in doc["nodes"] if "skin" in n), key=lambda n: doc["accessors"][
        doc["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"]]["count"])
    attributes = doc["meshes"][holder["mesh"]]["primitives"][0]["attributes"]
    skin = doc["skins"][holder["skin"]]
    inverse = accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    joints = np.stack([world[j] for j in skin["joints"]]) @ inverse
    position, weight = accessor(attributes["POSITION"]), accessor(attributes["WEIGHTS_0"]).astype(float)
    matrices = np.einsum("vk,vkij->vij", weight / weight.sum(1, keepdims=True), joints[accessor(attributes["JOINTS_0"])])
    p = np.einsum("vij,vj->vi", matrices, np.c_[position, np.ones(len(position))])[:, :3]
    return np.stack([p[:, 2], p[:, 0], p[:, 1]], 1), accessor(attributes["TEXCOORD_0"])  # glTF Y-up to Source


def unfold_neck(position, uv, indices, head_weight):
    """Harmonically blend the fit offset across the neck; head and torso stay fixed."""
    source, source_uv = posed_source()
    match = np.empty(len(position), int)
    for v in range(len(position)):
        near = np.nonzero((abs(source_uv - uv[v]) < 2e-4).all(1))[0]
        # Mirrored limbs share UVs; the plan view tells the candidates apart.
        match[v] = near[np.linalg.norm(source[near, :2] * FIT_SCALE - position[v, :2], axis=1).argmin()]
    shape = source[match]
    _, weld = np.unique(shape.round(4), axis=0, return_inverse=True)
    weld = weld.reshape(-1)
    count = np.bincount(weld)

    def merge(values):
        total = np.zeros((len(count),) + values.shape[1:])
        np.add.at(total, weld, values)
        return total / count.reshape((-1,) + (1,) * (values.ndim - 1))

    x, y, head = merge(shape), merge(position), merge(head_weight)
    faces = weld[indices.reshape(-1, 3)]
    edges = np.unique(np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1), axis=0)
    a, b = edges[edges[:, 0] != edges[:, 1]].T
    stiffness = 1 / np.maximum(np.linalg.norm(x[a] - x[b], axis=1), .05)
    link = sparse.coo_matrix((np.r_[stiffness, stiffness], (np.r_[a, b], np.r_[b, a])), (len(x), len(x))).tocsr()
    laplacian = (sparse.diags(np.asarray(link.sum(1)).ravel()) - link).tocsr()

    neck = (head > 0) & (head < 1)
    below, above = neck.copy(), neck.copy()
    for _ in range(NECK_RINGS):
        below |= (link @ below.astype(float) > 0) & (head < 1)
    for _ in range(HEAD_RINGS):
        above |= link @ above.astype(float) > 0
    free = below | (above & (x[:, 0] < 6))
    inside, fixed = np.nonzero(free)[0], np.nonzero(~free)[0]
    offset = y - x * FIT_SCALE
    offset[inside] = sparse.linalg.spsolve(laplacian[inside][:, inside].tocsc(),
                                           -(laplacian[inside][:, fixed] @ offset[fixed]))

    def folded(p):
        n = [np.cross(q[faces[:, 1]] - q[faces[:, 0]], q[faces[:, 2]] - q[faces[:, 0]]) for q in (x, p)]
        return int(((n[0] * n[1]).sum(1) < 0).sum())

    result = x * FIT_SCALE + offset
    print(f"neck: {len(inside)} points relaxed, inside-out triangles {folded(y)} -> {folded(result)}")
    moved = position.copy()
    moved[free[weld]] = result[weld][free[weld]]
    return moved


def main():
    _, version, blocks = read_resource(BASELINE)
    ctrl = kv3_read_block(next(b.data for b in blocks if b.typ == b"CTRL")).value
    data = kv3_read_block(next(b.data for b in blocks if b.typ == b"DATA")).value
    out, meshes = [], []

    def add(typ, payload):
        out.append(Block(typ, payload))
        return len(out) - 1

    for host_name, name in (("abrams_model", "body"), ("abrams_face_model", "face")):
        mesh = copy.deepcopy(next(m for m in ctrl["embedded_meshes"] if m["m_Name"] == host_name))
        vb, ib = mesh["m_vertexBuffers"][0], mesh["m_indexBuffers"][0]
        before = decode_vertices(blocks, vb)
        after = before.copy()
        position = before[:, :12].copy().view("<f4").astype(float)
        uv = before[:, 12:16].copy().view("<i2") / 32767.0
        packed = before[:, 16:20].copy().view("<u4")[:, 0].astype(np.int64)
        old_n, old_t, sign_bit = unpack_frames(packed)
        if abs((pack_frames(old_n, old_t, sign_bit) & 1) - sign_bit).any():
            raise ValueError("tangent-frame codec does not round-trip")
        indices = decode_indices(blocks, ib)
        starts, index = data["m_remappingTableStarts"], mesh["m_nMeshIndex"]
        # Bones are stored by name so the donor fits any later version of the stock rig.
        bones = [data["m_modelSkeleton"]["m_boneName"][i]
                 for i in data["m_remappingTable"][starts[index]:starts[index + 1]]]
        if name == "body":
            head = before[:, 20:24] == bones.index("head")
            head_weight = (before[:, 24:28] * head).sum(1) / before[:, 24:28].sum(1)
            position = unfold_neck(position, uv, indices, head_weight)
            after[:, :12] = position.astype("<f4").view(np.uint8)
        normal, tangent = rebuild_frames(position, uv, indices)
        # Degenerate UVs give no tangent; keep the original direction there.
        bad = np.linalg.norm(tangent, axis=1) < .5
        tangent[bad] = old_t[bad]
        after[:, 16:20] = pack_frames(normal, tangent, sign_bit).astype("<u4")[:, None].view(np.uint8)
        check_n, check_t, _ = unpack_frames(after[:, 16:20].copy().view("<u4")[:, 0].astype(np.int64))
        turned = np.degrees(np.arccos(np.clip((old_n * normal).sum(1), -1, 1)))
        print(f"{name}: {len(after)} verts, {(turned > 30).sum()} normals were >30 deg wrong, "
              f"codec error {np.degrees(np.arccos(np.clip((check_n * normal).sum(1), -1, 1))).max():.2f} deg normal, "
              f"min tangent agreement {(check_t * tangent).sum(1).min():.4f}")
        source = blocks[vb["m_nBlockIndex"]].data
        encoded = encode_vertices(after, source[0])
        mdat = kv3_read_block(blocks[mesh["m_nDataBlock"]].data).value
        for scene in mdat["m_sceneObjects"]:
            for call in scene["m_drawCalls"]:
                call["m_material"].value = MATERIAL
        mesh["m_nDataBlock"] = add(b"MDAT", kv3_write_block(mdat))
        vb["m_nBlockIndex"] = add(b"MVTX", encoded)
        ib["m_nBlockIndex"] = add(b"MIDX", blocks[ib["m_nBlockIndex"]].data)
        for tool in mesh["m_toolsBuffers"]:
            tool["m_nBlockIndex"] = add(b"MVTX", blocks[tool["m_nBlockIndex"]].data)
        reread = decode_vertices(out, vb)
        assert (reread == after).all() and encoded[0] == source[0]
        assert (reread[:, 12:16] == before[:, 12:16]).all() and (reread[:, 20:] == before[:, 20:]).all()
        mesh["m_Name"] = name
        meshes.append({"mesh": mesh, "bones": bones})
    add(b"CTRL", kv3_write_block({"material": MATERIAL, "meshes": meshes}))
    write_resource(OUT, version, out)
    print("wrote", OUT.relative_to(ROOT), OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
