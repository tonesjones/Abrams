"""Read any of stock Abrams' own animations straight out of his compiled model.

The saved glTF holds only seven clips. The compiled model holds 300, including `ui_pose`.
"""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost")]
import build_skin as B
import numpy as np
from resource_io import read_resource


def quaternions(raw):
    """Unpack 6-byte quaternions to x, y, z, w."""
    b = np.frombuffer(raw, "<u2").reshape(-1, 3).astype(int)
    v = np.where(b & 0x4000, b & 0x3FFF, (b & 0x3FFF) - 16384) * (np.sin(np.pi / 4) / 16384)
    w = np.sqrt(np.maximum(1 - (v ** 2).sum(1), 0)) * np.where(b[:, 2] & 0x8000, -1, 1)
    q = np.c_[v, w]
    turn = np.where(b[:, 0] & 0x8000, np.where(b[:, 1] & 0x8000, 1, 2), np.where(b[:, 1] & 0x8000, 3, 0))
    return q[np.arange(len(q))[:, None], (np.arange(4) + turn[:, None]) % 4]


def matrices(position, rotation):
    x, y, z, w = rotation.T
    m = np.tile(np.eye(4), (len(position), 1, 1))
    m[:, :3, :3] = np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                             2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                             2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], 1).reshape(-1, 3, 3)
    m[:, :3, 3] = position
    return m


class Abrams:
    def __init__(self, path=B.STOCK):
        blocks = read_resource(path)[2]
        self.anim, key = B.block_value(blocks, b"ANIM"), B.block_value(blocks, b"AGRP")["m_decodeKey"]
        skeleton = B.block_value(blocks, b"DATA")["m_modelSkeleton"]
        self.names = [str(n) for n in skeleton["m_boneName"]]
        self.parents = [int(p) for p in skeleton["m_nParent"]]
        self.rest_p = np.array([[float(x) for x in p] for p in skeleton["m_bonePosParent"]])
        self.rest_r = np.array([[float(x) for x in r] for r in skeleton["m_boneRotParent"]])
        self.channels = [(str(c["m_szVariableName"]), dict(zip(map(int, c["m_nElementIndexArray"]),
                                                               map(str, c["m_szElementNameArray"]))))
                         for c in key["m_dataChannelArray"]]
        self.decoders = [str(d["m_szName"]) for d in self.anim["m_decoderArray"]]
        self.bind = self.world(self.rest_p, self.rest_r)

    def world(self, position, rotation):
        out = matrices(position, rotation)
        for i, parent in enumerate(self.parents):
            if parent >= 0:
                out[i] = out[parent] @ out[i]
        return out

    def clip(self, name):
        return next(a for a in self.anim["m_animArray"] if str(a["m_name"]) == name)

    def pose(self, name, time=0.0):
        """World matrix of every bone at a fraction of the way through a clip."""
        data = self.clip(name)["m_pData"]
        frame = int(round(time * (data["m_nFrames"] - 1)))
        p, r, index = self.rest_p.copy(), self.rest_r.copy(), {n: i for i, n in enumerate(self.names)}
        block = next(b for b in data["m_frameblockArray"] if b["m_nStartFrame"] <= frame <= b["m_nEndFrame"])
        k = frame - block["m_nStartFrame"]
        for s in block["m_segmentIndexArray"]:
            segment = self.anim["m_segmentArray"][s]
            raw = bytes(segment["m_container"])
            decoder, _, count, _ = struct.unpack_from("<4h", raw)
            kind, body = self.decoders[decoder], raw[8 + 2 * count:]
            variable, elements = self.channels[segment["m_nLocalChannel"]]
            if variable not in ("Position", "Angle"):
                continue
            bones = [index.get(elements[e]) for e in struct.unpack_from(f"<{count}h", raw, 8)]
            row = 0 if "Static" in kind else k
            if "Quaternion" in kind:
                size = 16 if "Full" in kind else 6
                part = body[row * count * size:(row + 1) * count * size]
                value, target = np.frombuffer(part, "<f4").reshape(-1, 4) if size == 16 else quaternions(part), r
            elif kind == "CCompressedDeltaVector3":
                value, target = np.frombuffer(body, "<f4", count * 3).reshape(-1, 3) + np.frombuffer(
                    body, "<f2", count * 3, count * 12 + k * count * 6).reshape(-1, 3), p
            else:
                size, dtype = (12, "<f4") if "Full" in kind else (6, "<f2")
                value, target = np.frombuffer(body, dtype, count * 3, row * count * size).reshape(-1, 3), p
            for b, v in zip(bones, value):
                if b is not None:
                    target[b] = v
        return self.world(p, r)
