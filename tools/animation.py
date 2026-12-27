"""Read and change the animation clips the game plays (.vnmclip).

    python tools/animation.py check STOCK_FOLDER
    python tools/animation.py STOCK_FOLDER          # writes model_work/v2/poses.vpk

Deadlock plays these files, not the 300 clips inside Abrams' model. A clip holds one track per bone. A still
track keeps its value in the settings. A moving one adds, per frame, 3 words of rotation, 3 of position
and 1 of scale, each only if that part moves. Only tracks that are changed are packed again.
"""
import copy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost"), str(ROOT / "tools/fur")]
import build_skin as B
import numpy as np
from resource_io import Block, kv3_write_block, read_resource, write_resource

HALF = 1 / np.sqrt(2)
CLIPS, SKELETON = "models/heroes_wip/abrams/clips/", "models/heroes_wip/abrams/abrams.vnmskel_c"
# Reload: Abrams tucks his book between forearm and chest, which on this body is the jaw. Where it goes instead, against
# the forearm: a move in inches, a turn (axis times radians) and the point it turns about. Found by search.
BOOK = np.array([13.53, -8.21, -4.48]), np.array([-0.791, -0.23, 0.396]), np.array([8.2, 2.76, 5.28])
TUCK = {"reload_idle_start": (1, 7), "reload_idle_round": None, "reload_idle_end": (9, 3)}      # frames over which it moves there or back
# The scene turns him this far, and its camera looks this way. Both only serve to name directions as the player sees them.
TURNED, LOOK = 234.872, 106.88158
AXES = "m_translationRangeX", "m_translationRangeY", "m_translationRangeZ"


def resource(raw):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "r"
        path.write_bytes(raw)
        return read_resource(path)


def unpack_turns(words):
    """3 words to x, y, z, w: the largest part is left out, and its number sits in the two top bits."""
    v = (words & 0x7FFF) / 32767 * 2 * HALF - HALF
    big = (words[..., 0] >> 15) * 2 + (words[..., 1] >> 15)
    out = np.zeros(words.shape[:-1] + (4,))
    rest = np.array([[1, 2, 3], [0, 2, 3], [0, 1, 3], [0, 1, 2]])[big]
    np.put_along_axis(out, rest, v, -1)
    np.put_along_axis(out, big[..., None], np.sqrt(np.maximum(1 - (v ** 2).sum(-1), 0))[..., None], -1)
    return out


def pack_turns(q):
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    big = np.abs(q).argmax(-1)
    q = q * np.where(np.take_along_axis(q, big[..., None], -1) < 0, -1, 1)
    rest = np.array([[1, 2, 3], [0, 2, 3], [0, 1, 3], [0, 1, 2]])[big]
    words = np.rint((np.take_along_axis(q, rest, -1) + HALF) / (2 * HALF) * 32767).clip(0, 32767).astype(int)
    words[..., 0] |= (big >> 1) << 15
    words[..., 1] |= (big & 1) << 15
    return words


class Clip:
    """turn[frame, bone] as x, y, z, w; at[frame, bone]; size[frame, bone]; all against the parent bone."""

    def __init__(self, raw, names):
        _, self.version, self.blocks = resource(raw)
        self.data, self.names = B.block_value(self.blocks, b"DATA"), names
        self.tracks = tracks = self.data["m_trackCompressionSettings"]
        n = self.frames = int(self.data["m_nNumFrames"])
        self.words = np.frombuffer(bytes(self.data["m_compressedPoseData"]), "<u2").reshape(n, -1).astype(int)
        first = lambda t, k: float(t[k]["m_flRangeStart"])
        self.turn = np.tile([[float(x) for x in t["m_constantRotation"]] for t in tracks], (n, 1, 1))
        self.at = np.tile([[first(t, a) for a in AXES] for t in tracks], (n, 1, 1))
        self.size = np.tile([first(t, "m_scaleRange") for t in tracks], (n, 1))
        self.where = {}
        for i, t in enumerate(tracks):
            k = int(t["m_nTrackReadOffset"])
            if not t["m_bIsRotationStatic"]:
                self.turn[:, i] = unpack_turns(self.words[:, k:k + 3])
                self.where[i, "turn"], k = k, k + 3
            if not t["m_bIsTranslationStatic"]:
                for a, axis in enumerate(AXES):
                    self.at[:, i, a] += self.words[:, k + a] / 65535 * float(t[axis]["m_flRangeLength"])
                self.where[i, "at"], k = k, k + 3
            if not t["m_bIsScaleStatic"]:
                self.size[:, i] += self.words[:, k] / 65535 * float(t["m_scaleRange"]["m_flRangeLength"])
                k += 1
        self.stock = self.turn.copy(), self.at.copy()

    def world(self, parents, frame=0):
        """Matrix of every bone in the model's space."""
        from clips import matrices
        out = matrices(self.at[frame], self.turn[frame])
        out[:, :3, :3] *= self.size[frame][:, None, None]
        for i, parent in enumerate(parents):
            if parent >= 0:
                out[i] = out[parent] @ out[i]
        return out

    def changed(self):
        turn = np.abs(self.turn - self.stock[0]).max((0, 2)) > 1e-9
        at = np.abs(self.at - self.stock[1]).max((0, 2)) > 1e-9
        return [(i, "turn") for i in np.flatnonzero(turn)] + [(i, "at") for i in np.flatnonzero(at)]

    def raw(self):
        """The clip as a file. A track that did not move before cannot start to: the frame layout stays stock's."""
        data, words = copy.deepcopy(self.data), self.words.copy()
        for i, part in self.changed():
            t, k = data["m_trackCompressionSettings"][i], self.where.get((i, part))
            value = getattr(self, part)[:, i]
            if k is None and np.abs(value - value[0]).max() > 1e-6:
                raise SystemExit(f"{self.names[i]} is still in this clip and cannot be made to move")
            if part == "turn":
                if k is None:
                    t["m_constantRotation"] = [float(x) for x in value[0] / np.linalg.norm(value[0])]
                else:
                    words[:, k:k + 3] = pack_turns(value)
                continue
            for a, axis in enumerate(AXES):
                low, length = float(value[:, a].min()), max(float(np.ptp(value[:, a])), .1)
                t[axis]["m_flRangeStart"] = low
                if k is not None:
                    t[axis]["m_flRangeLength"] = length
                    words[:, k + a] = np.rint((value[:, a] - low) / length * 65535)
        data["m_compressedPoseData"] = words.astype("<u2").tobytes()
        # stock keeps old data for its own tools in RED2; it plays no part in the game and is left as it was
        blocks = [Block(b.typ, kv3_write_block(data)) if b.typ == b"DATA" else b for b in self.blocks]
        with tempfile.TemporaryDirectory() as d:
            write_resource(Path(d) / "r", self.version, blocks)
            return (Path(d) / "r").read_bytes()


def skeleton(raw):
    data = B.block_value(resource(raw)[2], b"DATA")
    return [str(x) for x in data["m_boneIDs"]], [int(x) for x in data["m_parentIndices"]]


class Pose:
    """One frame as matrices in the model's space, with the few moves an animator needs."""

    def __init__(self, clip, parents, frame=0):
        self.clip, self.parents, self.frame = clip, parents, frame
        self.m = clip.world(parents, frame)
        a = np.radians(LOOK - TURNED)
        self.toward = -np.array([np.cos(a), np.sin(a), 0])           # towards the player
        self.right, self.up = np.array([np.sin(a), -np.cos(a), 0]), np.array([0, 0, 1.0])

    def __getitem__(self, name):
        return self.m[self.clip.names.index(name)]

    def below(self, name):
        i, out = self.clip.names.index(name), []
        for k in range(i, len(self.parents)):
            if k == i or self.parents[k] in out:
                out.append(k)
        return out

    def move(self, name, by):
        self.m[self.below(name), :3, 3] += by

    def turn(self, name, axis, degrees):
        self.spin(name, turning(axis, np.radians(degrees)))

    def spin(self, name, r):
        i, at = self.below(name), self[name][:3, 3].copy()
        self.m[i, :3, :3] = r @ self.m[i, :3, :3]
        self.m[i, :3, 3] = (self.m[i, :3, 3] - at) @ r.T + at

    def reach(self, upper, lower, hand, target, elbow):
        """Bend a limb so that the hand gets to `target`, with the elbow towards `elbow`. The hand keeps its turn."""
        held = self[hand][:3, :3].copy()
        a, b, c = (self[x][:3, 3].copy() for x in (upper, lower, hand))
        l1, l2, way = np.linalg.norm(b - a), np.linalg.norm(c - b), target - a
        d = min(np.linalg.norm(way), (l1 + l2) * .995)
        way = way / np.linalg.norm(way)
        side = elbow - way * (elbow @ way)
        k = (d * d + l1 * l1 - l2 * l2) / (2 * d)
        joint = a + way * k + side / np.linalg.norm(side) * np.sqrt(max(l1 * l1 - k * k, 0))
        self.spin(upper, between(b - a, joint - a))
        self.spin(lower, between(self[hand][:3, 3] - self[lower][:3, 3], a + way * d - self[lower][:3, 3]))
        self.spin(hand, held @ self[hand][:3, :3].T)

    def save(self):
        """Back to turns and places against the parent bones."""
        for i, parent in enumerate(self.parents):
            local = np.linalg.inv(self.m[parent]) @ self.m[i] if parent >= 0 else self.m[i]
            turn = quaternion(local[:3, :3])
            old = self.clip.turn[self.frame, i]
            if min(np.abs(turn - old).max(), np.abs(turn + old).max()) > 1e-4:
                self.clip.turn[self.frame, i] = turn
            if np.abs(local[:3, 3] - self.clip.at[self.frame, i]).max() > 1e-3:
                self.clip.at[self.frame, i] = local[:3, 3]


def turning(axis, angle):
    from scipy.spatial.transform import Rotation
    return Rotation.from_rotvec(np.asarray(axis) / np.linalg.norm(axis) * angle).as_matrix()


def quaternion(m):
    from scipy.spatial.transform import Rotation
    return Rotation.from_matrix(m / np.linalg.norm(m, axis=0)).as_quat()


def between(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    axis = np.cross(a, b)
    return np.eye(3) if np.linalg.norm(axis) < 1e-9 else turning(axis, np.arctan2(np.linalg.norm(axis), a @ b))


def frame_of(ahead, up):
    ahead = ahead / np.linalg.norm(ahead)
    up = up - ahead * (up @ ahead)
    up = up / np.linalg.norm(up)
    return np.stack([ahead, up, np.cross(ahead, up)], 1)


def tuck_book(clip, parents, ramp):
    """Hold the book under the forearm, clear of his jaw. Nothing else in the clip changes, nor its timing."""
    move, spin, about = BOOK
    from scipy.spatial.transform import Rotation
    for t in range(clip.frames):
        share = 1.0 if ramp is None else np.clip((t - ramp[0]) / (ramp[1] - ramp[0]), 0, 1)
        share = share * share * (3 - 2 * share)
        pose = Pose(clip, parents, t)
        change = np.eye(4)
        change[:3, :3] = Rotation.from_rotvec(spin * share).as_matrix()
        change[:3, 3] = about - change[:3, :3] @ about + move * share
        arm, held = pose["arm_lower_L"], pose.clip.names.index("object_hand_L")
        unscaled = arm.copy()
        unscaled[:3, :3] /= np.linalg.norm(arm[:3, :3], axis=0)
        pose.m[held] = unscaled @ change @ np.linalg.inv(unscaled) @ pose.m[held]
        hand = pose.clip.names.index("hand_L")
        local = np.linalg.inv(pose.m[hand]) @ pose.m[held]
        clip.turn[t, held], clip.at[t, held] = quaternion(local[:3, :3]), local[:3, 3]


def signature(clip, parents):
    """Hero select, loading and MVP: pistol up beside his cheek, chest out, head tilted, one brow raised."""
    p = Pose(clip, parents)
    left = -p.right
    p.turn("spine_1", p.right, -5)                                   # chest out
    p.turn("spine_2", p.toward, 3)
    p.turn("neck_0", p.right, 4)
    p.turn("head", p.toward, -9)                                     # tilt towards the pistol
    p.turn("head", p.up, 9)
    grip = np.linalg.inv(p["hand_R"]) @ p.m                          # the pistol hangs from the root, not from his hand
    # the pistol: muzzle up and a little out, its side to the player
    muzzle = p["muzzle_fx"][:3, 3] - p["weapon"][:3, 3]
    top = np.cross(p.right, muzzle)
    top = top if top[2] > 0 else -top
    want = frame_of(p.up + .02 * left + .98 * p.toward, p.right * .75 - p.toward * .6)
    p.spin("hand_R", want @ frame_of(muzzle, top).T)
    shoulder = p["arm_upper_R"][:3, 3]
    p.reach("arm_upper_R", "arm_lower_R", "hand_R", shoulder + left * 12 + p.toward * 10 - p.up * 11, -p.up + left * .5)
    for i in p.below("weaponPivot"):
        p.m[i] = p["hand_R"] @ grip[i]
    # the book: closer to his side
    shoulder = p["arm_upper_L"][:3, 3]
    p.reach("arm_upper_L", "arm_lower_L", "hand_L", p["hand_L"][:3, 3] + left * 6 - p.up * 9, -p.up + p.right * .6)
    # a knowing look
    for side, brow, lid in ("L", 2.9, -1.0), ("R", -1.6, -2.4):
        p.move(f"aboveeye_mid_{side}", p.up * brow)
        p.move(f"forehead_mid_{side}", p.up * brow)
        p.move(f"lid_upper_mid_{side}", p.up * lid)
    p.save()


def build(load):
    """{path: bytes} of the changed clips. `load` returns a stock file's bytes, so a live game works too."""
    names, parents = skeleton(load(SKELETON))
    out = {}
    for name, ramp in [*TUCK.items(), ("ui_hero_select", None)]:
        path = f"{CLIPS}{name}.vnmclip_c"
        clip = Clip(load(path), names)
        signature(clip, parents) if name == "ui_hero_select" else tuck_book(clip, parents, ramp)
        out[path] = clip.raw()
        moved = sorted({names[i] for i, _ in clip.changed()})
        print(f"  {name}: changed {len(moved)} bones, {', '.join(moved[:8])}")
    return out


def check(folder):
    """Every stock clip must survive a round trip, and its packed rotations must come back bit for bit."""
    home = Path(folder) / "models/heroes_wip/abrams"
    names, _ = skeleton((home / "abrams.vnmskel_c").read_bytes())
    clips = sorted((home / "clips").glob("*.vnmclip_c"))
    turns = same = 0
    for path in clips:
        clip = Clip(path.read_bytes(), names)
        again = Clip(clip.raw(), names)
        if clip.data != again.data | {"m_compressedPoseData": clip.data["m_compressedPoseData"]} or (clip.words != again.words).any():
            raise SystemExit(f"{path.name} did not survive")
        for (i, part), k in clip.where.items():
            if part == "turn":
                stock, mine = clip.words[:, k:k + 3], pack_turns(clip.turn[:, i])
                turns += len(stock)
                same += (np.abs(unpack_turns(mine) - clip.turn[:, i]).max(1) < 1e-4).sum()
                if (np.abs(np.linalg.norm(clip.turn[:, i], axis=1) - 1) > 1e-3).any():
                    raise SystemExit(f"{path.name}: {names[i]} does not hold rotations as expected")
    print(f"{len(clips)} clips survive a round trip; {same} of {turns} packed rotations come back the same")


if __name__ == "__main__":
    if sys.argv[1] == "check":
        check(sys.argv[2])
    else:
        OUT = ROOT / "model_work/v2/poses.vpk"
        OUT.parent.mkdir(parents=True, exist_ok=True)
        B.write_vpk(OUT, build(lambda name: (Path(sys.argv[1]) / name).read_bytes()))
