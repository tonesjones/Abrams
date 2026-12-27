"""Recolour Abrams' charge, leap and siphon effects to Sully's blue and violet.

    python tools/effects.py STOCK_FOLDER

Writes model_work/v2/effects.vpk. Only colour fields change, and each colour keeps its alpha and
(within 5%) its relative luminance, so size, timing and brightness read as in stock.
`recolour(load)` takes any loader of stock files by name, so it also works on a live game.
"""
import colorsys
import sys
import tempfile
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/fur"), str(ROOT / "tools/SpliceHost")]
import build_skin as B
from gun import GLOW
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

DIR = "particles/abilities/abrams/"
# Effects the game or the model starts by name; everything else is reached as a child of these.
ROOTS = """charge charge_dust_anime charge_edge charge_ground_streak charge_wall_impact
    anim_leap_inair anim_leap_inair_book_ring anim_leap_inair_book_ring_top anim_leap_inair_glow
    anim_leap_inair_ring_burst anim_leap_inair_ring_dissolve anim_leap_inair_streak
    leap_buff_trail leap_crash_trail leap_dive leap_hover leap_immunity_buff leap_impact
    leap_impact_hot_symbol_proj leap_start
    siphon_life_buff siphon_life_buff_aoe_cone siphon_life_buff_book_rings siphon_life_buff_book_sphere
    siphon_life_buff_book_symbol siphon_life_buff_book_trail siphon_life_buff_start_pages
    siphon_life_debuff siphon_life_debuff_beam_lv siphon_life_debuff_energy siphon_life_debuff_symbol_lv""".split()
# From shared_effects.txt of the September 2026 export, for loaders that have no such file.
SHARED = {DIR + "abrams_anim_leap_inair.vpcf"}
# Effects to leave stock although shared_effects.txt does not list them.
KEEP = set()
VIOLET = [110 / 255, 70 / 255, 200 / 255]
EDGE_NAMES = ("edge", "trail", "symbol", "ring", "rope", "streak", "trace", "aura", "wave")
MATTER_NAMES = ("dust", "smoke", "debris", "paper", "pages", "cards")


def linear(c):
    return [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in (x / 255 for x in c)]


def encode(v):
    v = min(max(v, 0.0), 1.0)
    return 255 * (v * 12.92 if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055)


def luminance(c):
    r, g, b = linear(c)
    return .2126 * r + .7152 * g + .0722 * b


def new_colour(rgb, name):
    """The new [r, g, b], or the stock one for white, neutral and matter colours."""
    hue, sat, val = colorsys.rgb_to_hsv(*(v / 255 for v in rgb))
    earth = .04 < hue < .14          # tan and brown: dust, even in a file named for its flash
    neutral = sat < (.45 if earth or any(w in name for w in MATTER_NAMES) else .2)
    if neutral or min(rgb) >= 170 or max(rgb) < 8:
        return list(rgb)
    edge = val < .5 or any(w in name for w in EDGE_NAMES)
    target = VIOLET if edge else GLOW
    t_hue, t_sat, _ = colorsys.rgb_to_hsv(*target)
    pure = linear([255 * v for v in colorsys.hsv_to_rgb(t_hue, min(sat, t_sat), 1)])
    want = luminance(rgb)
    scaled = [v * want / (.2126 * pure[0] + .7152 * pure[1] + .0722 * pure[2]) for v in pure]
    # too bright for this hue: move towards grey of the same luminance until every channel fits
    k = min([1.0] + [(1 - want) / (v - want) for v in scaled if v > 1])
    ideal = [encode(want + k * (v - want)) for v in scaled]
    # whole numbers: the nearest triple that keeps the luminance
    near = [[v for v in range(int(i) - 3, int(i) + 5) if 0 <= v <= 255] for i in ideal]
    fits = [c for c in product(*near) if abs(luminance(c) - want) <= .045 * want]
    return list(min(fits, key=lambda c: sum((a - b) ** 2 for a, b in zip(c, ideal)))) if fits else list(rgb)


def colour_fields(node, path=()):
    """Yield (path, holder, key) for every colour in an effect."""
    if isinstance(node, dict):
        for key, value in node.items():
            if (key in ("m_ConstantColor", "m_ColorMin", "m_ColorMax", "m_ColorFade", "m_Color")
                    or key == "m_LiteralColor" and str(node.get("m_nType")) == "PVEC_TYPE_LITERAL_COLOR"):
                if isinstance(value, list) and len(value) in (3, 4):
                    yield path + (key,), node, key
                    continue
            yield from colour_fields(value, path + (key,))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from colour_fields(value, path + (i,))


def parse(raw):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "a"
        work.write_bytes(raw)
        _, version, blocks = read_resource(work)
    return version, blocks, kv3_read_block(next(b.data for b in blocks if b.typ == b"DATA")).value


def reachable(load):
    """{name: parsed effect} of every effect under DIR that the roots lead to."""
    found, todo = {}, [f"{DIR}abrams_{r}.vpcf" for r in ROOTS]
    while todo:
        name = todo.pop()
        if name in found or not name.startswith(DIR):
            continue
        found[name] = parse(load(name + "_c"))
        todo += [str(c["m_ChildRef"].value) for c in found[name][2].get("m_Children", [])]
    return dict(sorted(found.items()))


def left_alone(load):
    try:
        lines = load("shared_effects.txt").decode().splitlines()
        return {line.split("\t")[0] for line in lines} | KEEP
    except (OSError, KeyError):
        return SHARED | KEEP


def recolour(load):
    """{path: bytes} of the effects whose colours change."""
    out, keep = {}, left_alone(load)
    for name, (version, blocks, data) in reachable(load).items():
        if name in keep:
            continue
        changed = False
        for _, holder, key in colour_fields(data):
            old = [int(v) for v in holder[key]]
            new = new_colour(old[:3], name[len(DIR):]) + old[3:]
            if new != old:
                holder[key], changed = new, True
        if changed:
            new_data = kv3_write_block(data)
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp) / "a"
                write_resource(work, version, [Block(b.typ, new_data if b.typ == b"DATA" else b.data) for b in blocks])
                out[name + "_c"] = work.read_bytes()
    return out


def plain(node):
    """A KV3 value as plain Python, keeping value types and resource flags."""
    if isinstance(node, dict):
        return {k: plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [plain(v) for v in node]
    if hasattr(node, "flags"):
        return "flagged", str(node.flags), plain(node.value)
    return type(node).__name__, node


def check(load):
    """Exit with an error if anything but colour differs from stock."""
    files, count, worst = recolour(load), 0, 0.0
    for name, raw in files.items():
        (_, old_blocks, old), (_, new_blocks, new) = parse(load(name)), parse(raw)
        if [(b.typ, b.data) for b in old_blocks if b.typ != b"DATA"] != \
                [(b.typ, b.data) for b in new_blocks if b.typ != b"DATA"]:
            sys.exit(f"{name}: a block other than DATA changed")
        a, b = list(colour_fields(old)), list(colour_fields(new))
        if [p for p, _, _ in a] != [p for p, _, _ in b]:
            sys.exit(f"{name}: colour fields differ in number or place")
        for (path, one, key), (_, two, _) in zip(a, b):
            x, y = list(one[key]), list(two[key])
            if len(x) != len(y) or x[3:] != y[3:]:
                sys.exit(f"{name} {path}: alpha or length changed")
            if x != y:
                drift = abs(luminance(y[:3]) / luminance(x[:3]) - 1)
                if drift > .05:
                    sys.exit(f"{name} {path}: luminance off by {drift:.1%}")
                worst, count = max(worst, drift), count + 1
            one[key] = two[key] = None
        if plain(old) != plain(new):
            sys.exit(f"{name}: something other than colour differs")
    print(f"effects: {len(files)} files, {count} colours changed, nothing else; worst luminance drift {worst:.1%}")
    return files


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    files = check(lambda name: (folder / name).read_bytes())
    out = ROOT / "model_work/v2/effects.vpk"
    out.parent.mkdir(parents=True, exist_ok=True)
    B.write_vpk(out, files)
    if {n: load() for n, load in B.read_vpk(out).items()} != files:
        sys.exit("VPK did not read back correctly")
    print("wrote", out)


if __name__ == "__main__":
    main()
