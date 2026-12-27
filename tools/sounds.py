"""Synthesise Sully's gun, step and charge-impact sounds and pack them like the stock ones.

    python tools/sounds.py STOCK_FOLDER

Writes model_work/v2/sounds.vpk, then prints each file's length and loudness against stock.
Every sample is made here from sines and seeded noise. Only the small stock header of each file
is reused; its sample count, duration, audio size and envelope curve are rewritten.
"""
import struct
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import signal

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/SpliceHost")]
import build_skin as B
from resource_io import Block, kv3_read_block, kv3_write_block, read_resource, write_resource

OUT = ROOT / "model_work/v2/sounds.vpk"
SR = 44100
PEAK = 10 ** (-1 / 20)
WPN, ABILITY = "sounds/weapons/abrams/", "sounds/abilities/abrams/"


def numbered(stem, count):
    return {f"{stem}_{i:02}": i for i in range(1, count + 1)}


# --- building blocks -------------------------------------------------------------------------

def times(length):
    return np.arange(int(length * SR)) / SR


def band(x, low=None, high=None, order=2):
    kind, edge = ("bandpass", [low, high]) if low and high else ("highpass", low) if low else ("lowpass", high)
    return signal.sosfilt(signal.butter(order, edge, kind, fs=SR, output="sos"), x)


def decay(length, fall, attack=.001):
    t = times(length)
    return np.minimum(t / attack, 1) * np.exp(-t / fall)


def noise(rng, length, low=None, high=None, fall=None, attack=.001):
    x = band(rng.standard_normal(len(times(length))), low, high)
    x = np.clip(x / (2.5 * x.std() + 1e-9), -1, 1)        # dense, not one stray peak and the rest faint
    return x * decay(length, fall or length / 4, attack)


def held(rng, length, low, high, until, fall):
    """Noise that stays up until `until` seconds and then dies away: the weight of a shot or hit."""
    x = noise(rng, length, low, high, 100)
    return x * np.exp(-np.maximum(times(length) - until, 0) / fall)


def sweep(length, start, end, glide, fall, attack=.001):
    """Sine whose pitch slides from start to end."""
    t = times(length)
    phase = 2 * np.pi * np.cumsum(end + (start - end) * np.exp(-t / glide)) / SR
    return np.sin(phase) * decay(length, fall, attack)


def metal(rng, base, fall, length=None):
    """A struck steel part: inharmonic partials and the knock that excites them."""
    length = length or fall * 5
    t = times(length)
    out = noise(rng, length, 1500, 9000, .003) * .6
    for ratio, level in ((1, 1), (1.73, .7), (2.41, .55), (3.9, .4), (5.3, .22)):
        f = base * ratio * rng.uniform(.96, 1.04)
        out += level * np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * decay(length, fall / ratio ** .5, .0004)
    return out / 2.5


def sparks(rng, length, rate, fall, low=2000, high=11000):
    """Electric crackle: random tiny discharges that thin out."""
    n = len(times(length))
    x = np.zeros(n)
    for start in np.flatnonzero(rng.random(n) < rate / SR * np.exp(-times(length) / fall)):
        grain = rng.standard_normal(int(rng.uniform(.0004, .004) * SR))
        grain *= np.linspace(1, 0, len(grain)) ** 2 * rng.uniform(.2, 1) ** 2
        x[start:start + len(grain)] += grain[:n - start]
    x = band(x, low, high)
    return x / (np.abs(x).max() + 1e-9)


def zap(rng, length, start, end, fall):
    """A short arc: a falling tone whose pitch jitters every millisecond."""
    t = times(length)
    step = int(.0012 * SR)
    jitter = np.repeat(rng.uniform(.5, 1.6, len(t) // step + 1), step)[:len(t)]
    f = (end + (start - end) * np.exp(-t / (fall / 2))) * jitter
    x = np.tanh(3 * np.sin(2 * np.pi * np.cumsum(f) / SR)) + .7 * rng.standard_normal(len(t))
    return band(x, 1200, 12000) * .5 * decay(length, fall)


def mix(length, *layers):
    """Sum (start seconds, gain, sound) layers into a clip of the given length."""
    out = np.zeros(int(round(length * SR)))
    for start, gain, sound in layers:
        at = int(start * SR)
        piece = sound[:max(0, len(out) - at)]
        out[at:at + len(piece)] += gain * piece
    return out


def room(rng, x, channels, size, wet):
    """Short room tail, different in each channel so it has some width."""
    out = []
    for _ in range(channels):
        ir = noise(rng, size * 3, 200, 5000, size, .004)
        ir /= np.sqrt((ir ** 2).sum())
        out.append(x + wet * signal.fftconvolve(x, ir)[:len(x)])
    return np.stack(out, 1)


# --- the sounds: each gets (rng, variation number, length) and returns a mono mix -----------

def shot_first(rng, i, length):
    p = 2 ** ((i - 3.5) / 14)
    return mix(length,
               (0, .8, noise(rng, .03, 1800, 14000, .006, .0002)),
               (.001, .7, zap(rng, .12, 6500 * p, 900 * p, .022 + .002 * i)),
               (.003, .7, sweep(.6, 210 * p, 52 * p, .035, .12, .002)),
               (.004, .65, noise(rng, .6, 140, 1100 * p, .14, .002)),
               (.003, .3, noise(rng, .25, 1000, 4500 * p, .045, .001)),
               (.004, .42, held(rng, .8, 180 * p, 2600 * p, .27 + .008 * i, .065)),
               (.02 + .004 * i, .5, sparks(rng, 1.0, 420, .22)),
               (.05, .12, sweep(.6, 70 * p, 38, .2, .16, .02)))


def shot_mid(rng, i, length):
    p = 2 ** ((i - 3.5) / 11)
    hit = .04                                        # stock's middle layer lands after the first crack
    return mix(length,
               (hit, .5, noise(rng, .02, 2500, 12000, .004, .0002)),
               (hit + .002, .65, sweep(.4, 170 * p, 58 * p, .045, .075, .003)),
               (hit + .006, .7, noise(rng, .5, 160 * p, 1200 * p, .08, .004)),
               (hit + .012 + .006 * i, .45, zap(rng, .1, 3800 / p, 700, .02)),
               (hit + .04, .45, sparks(rng, .9, 260 + 40 * i, .2, 1500, 9000)))


def shot_tail(rng, i, length):
    p = 2 ** ((i - 3.5) / 12)
    return mix(length,
               (0, .45, sweep(.9, 105 * p, 40 * p, .12, .17, .008)),
               (0, .6, noise(rng, 2.0, 120, 900 * p, .32, .012)),
               (.03 + .01 * i, .5, sparks(rng, length - .1, 190 + 25 * i, .55, 1800, 9000)),
               (.18 + .045 * i, .2, zap(rng, .09, 5000 * p, 1500, .018)),
               (.5 + .09 * ((i * 5) % 6), .14, zap(rng, .07, 4200 / p, 1200, .014)),
               (.02, .16, noise(rng, length - .05, 900, 3500, .5, .05)))


def last_shot(rng, i, length):
    return mix(length,
               (0, .7, noise(rng, .03, 1500, 12000, .006, .0002)),
               (0, .6, sweep(.4, 150, 46, .04, .07, .002)),
               (.004, .55, noise(rng, .4, 160, 1300, .06)),
               (.09, .55, metal(rng, 520, .06)),
               (.1, .13, sweep(.55, 2600, 320, .16, .17, .006)),       # the capacitor running dry
               (.14, .3, sparks(rng, .5, 200, .14)))


def reload_start(rng, i, length):
    p, late = 2 ** ((i - 2) / 7), .045 * (i - 1)
    return mix(length,
               (.01, .75, metal(rng, 780 * p, .035)),
               (.012, .5, sweep(.12, 220 * p, 90, .02, .03)),
               (.14 + late, .26, noise(rng, .24, 500 * p, 3200 * p, .09, .07)),       # slide drawing back
               (.36 + late, 1.0, metal(rng, 310 * p, .09)),
               (.36 + late, .8, sweep(.3, 150, 62, .03, .06)),
               (.56 + late * 2, .42, metal(rng, 1150 / p, .03)),
               (.62 + late, .1, sweep(.45, 1900 * p, 420, .14, .15, .02)),
               (.82 + late * 2, .33, metal(rng, 640 * p, .045)),
               (.83 + late * 2, .25, noise(rng, .2, 250, 1500, .04)))


def reload_round(rng, i, length):
    f = 850 * 1.2 ** (i - 1)          # the capacitor fills a step further with every round
    t = times(.19)
    whine = np.sin(2 * np.pi * np.cumsum(f * (1 + .7 * t / .19)) / SR) * np.minimum(t / .04, 1) * (1 - t / .19) ** .6
    return mix(length,
               (.004, .9, metal(rng, 900 * (1 + .09 * i), .018)),
               (.006, .6, sweep(.08, 260, 110 + 8 * i, .012, .022)),
               (.045 + .004 * i, .5, metal(rng, 1500 - 90 * i, .012)),
               (.05, .34, whine),
               (.05, .15, whine * signal.square(2 * np.pi * 60 * t)))


def reload_end(rng, i, length):
    p = 2 ** ((i - 2) / 8)
    return mix(length,
               (.004, .5, metal(rng, 980 * p, .025)),
               (.05 + .02 * i, 1.0, metal(rng, 270 * p, .1)),
               (.05 + .02 * i, .9, sweep(.35, 170 * p, 55, .025, .07)),
               (.05 + .02 * i, .4, noise(rng, .15, 300, 2500, .03)),
               (.17, .2, sweep(.4, 700 * p, 2900 * p, -.6, .12, .05)),
               (.24 + .03 * i, .3, sparks(rng, .3, 280, .08)),
               (.21 + .015 * i, .28, metal(rng, 1400 / p, .02)))


def claws(rng, start, count, gain, spread):
    at = start
    for k in range(count):
        yield at, gain * rng.uniform(.6, 1), metal(rng, rng.uniform(2700, 4600), .0035)
        at += spread * rng.uniform(.6, 1.6)


def footstep(rng, i, length):
    p = 2 ** (((i * 3) % 8 - 3.5) / 9)
    toes = (.052, .078, .061, .09, .056, .083, .048, .069)[i - 1]
    return mix(length,
               (.002, .8, sweep(.14, 140 * p, 66 * p, .018, .024, .007)),         # heel pad
               (.002, .7, noise(rng, .12, 80, 420 * p, .018, .008)),
               (toes, .75, sweep(.1, 180 * p, 90 * p, .012, .018, .004)),          # toe pads
               (toes, .65, noise(rng, .1, 180, 900 * p, .014, .004)),
               (.005, .2, held(rng, .22, 90 * p, 380 * p, .08 + toes, .012)),      # weight rolling over
               (.008, .07, noise(rng, .14, 1200, 4200 * p, .035, .02)),            # fur
               *claws(rng, toes + .012, 2 + i % 3, .26, .009 + .002 * (i % 4)))


def charge_step(rng, i, length):
    p = 2 ** (((i * 3) % 8 - 3.5) / 14)
    toes = .075 + .009 * ((i * 5) % 8)
    return mix(length,
               (.004, .6, sweep(.5, 105 * p, 38 * p, .04, .08, .006)),             # weight
               (.004, .65, noise(rng, .45, 80, 550 * p, .06, .008)),
               (toes, .65, sweep(.3, 130 * p, 55 * p, .02, .045, .004)),            # second pad
               (toes, .7, noise(rng, .3, 220, 1600 * p, .035, .004)),
               (.01, .28, noise(rng, .35, 900, 3800 * p, .08, .025)),
               (.02, .5, sparks(rng, min(length, .8) - .05, 520, .09 + .01 * i, 500, 4500)),   # grit
               (toes + .1 + .012 * i, .12, noise(rng, .3, 200, 1200, .07, .03)),
               *claws(rng, toes + .012, 2 + i % 3, .2, .012))


def body(rng, p, weight):
    """A furry mass landing: no hard edge on the low end, a soft rush of hair on top."""
    return ((0, .65 * weight, sweep(.6, 150 * p, 42 * p, .045, .1, .004)),
            (.002, .7, noise(rng, .6, 110, 750 * p, .09, .005)),
            (.012, .6, noise(rng, .4, 350, 2200 * p, .065, .008)),
            (.02, .2, noise(rng, .5, 1500, 6000, .1, .035)))


def hero_impact(rng, i, length):
    p = (1.0, .84, 1.19)[i - 1]
    return mix(length, *body(rng, p, 1.0),
               (0, .65, noise(rng, .04, 1500, 12000, .008, .0003)),
               (.006, .5, zap(rng, .18, 5200 / p, 800, .03 + .008 * i)),
               (.02, .42, sparks(rng, .9, 650 - 90 * i, .16 + .03 * i)),
               (.09 + .045 * i, .3, sweep(.4, 110 * p, 42, .03, .08)),
               (.2 + .07 * i, .18, zap(rng, .08, 4000 * p, 1400, .016)))


def trooper_impact(rng, i, length):
    p = (1.12, .92, 1.3)[i - 1]
    bits = [(rng.uniform(.09, .35 + .12 * i), rng.uniform(.18, .45), metal(rng, rng.uniform(600, 2200), .025))
            for _ in range(3 + 2 * i)]
    return mix(length, *body(rng, p, .7),
               (.11 + .02 * i, .5, sweep(.3, 190 * p, 60, .02, .05, .003)),         # it hits the ground
               (.11 + .02 * i, .4, noise(rng, .2, 300, 2500, .035)),
               (0, .7, metal(rng, 420 * p, .06)),                                  # the trooper's shell
               (.004, .45, zap(rng, .12, 6000 / p, 1100, .024)),
               (.015, .34, sparks(rng, 1.0, 420 + 80 * i, .18)),
               *bits)


def wall_impact(rng, i, length):
    stones = [(.04 + rng.uniform(.05, .9) ** 1.5, rng.uniform(.15, .55),
               noise(rng, .09, rng.uniform(200, 900), rng.uniform(1400, 4000), .012)) for _ in range(34)]
    return mix(length, *body(rng, .8, 1.1),
               (0, .9, noise(rng, .08, 600, 9000, .016, .0003)),
               (0, .45, sweep(.9, 85, 32, .12, .2, .006)),
               (.03, .5, noise(rng, 1.4, 150, 1800, .26, .02)),
               (.008, .45, zap(rng, .22, 4800, 700, .045)),
               (.04, .34, sparks(rng, 1.6, 480, .36)),
               *stones)


# file -> (maker, variation, room size in seconds, wet level)
MAKERS = {}
for files, maker, size, wet in (
        (numbered(WPN + "abrams_weapon_fire_first", 6), shot_first, .07, .25),
        (numbered(WPN + "abrams_weapon_fire_mid", 6), shot_mid, .08, .25),
        (numbered(WPN + "abrams_weapon_fire_tail", 6), shot_tail, .28, .5),
        ({WPN + "reload/abrams_wpn_last_shot_01": 1}, last_shot, .09, .25),
        (numbered(WPN + "reload/abram_wpn_reload_start", 3), reload_start, .06, .18),
        (numbered(WPN + "reload/abram_wpn_reload_bullet", 5), reload_round, .03, .12),
        (numbered(WPN + "reload/abram_wpn_reload_end", 3), reload_end, .06, .18),
        (numbered("sounds/player/footsteps/abrams/abrams_footstep", 8), footstep, .025, .14),
        (numbered(ABILITY + "abrams_a2_charge_step", 8), charge_step, .07, .22),
        (numbered(ABILITY + "a2_charge/abrams_charge_hero_impact", 3), hero_impact, .11, .3),
        (numbered(ABILITY + "a2_charge/abrams_charge_trooper_impact", 3), trooper_impact, .12, .3),
        ({ABILITY + "a2_charge/abrams_a2_charge_wall_impact": 1}, wall_impact, .2, .35)):
    MAKERS.update({f"{name}.vsnd_c": (maker, i, size, wet) for name, i in files.items()})


# --- levels, container ------------------------------------------------------------------------

def decode(mp3, channels):
    with tempfile.NamedTemporaryFile(suffix=".mp3") as f:      # a real file, so the gapless tag is read
        f.write(mp3)
        f.flush()
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", f.name, "-f", "f32le", "-"],
                             capture_output=True, check=True).stdout
    return np.frombuffer(raw, "f4").reshape(-1, channels)


def encode(x):
    with tempfile.NamedTemporaryFile(suffix=".mp3") as f:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", str(x.shape[1]),
                        "-i", "-", "-c:a", "libmp3lame", "-q:a", "0", "-id3v2_version", "0", "-f", "mp3", f.name],
                       input=x.astype("f4").tobytes(), check=True)
        return Path(f.name).read_bytes()


def loudness(x):
    """(value, unit): integrated loudness, or the RMS of the active part of a clip under 0.4 s."""
    if len(x) < .4 * SR:
        level = np.sqrt([(x[i:i + 441] ** 2).mean() for i in range(0, len(x), 441)])
        return 20 * np.log10(np.sqrt((level[level > level.max() * .1] ** 2).mean())), "dB RMS"
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(SR), "-ac", str(x.shape[1]),
                          "-i", "-", "-af", "ebur128", "-f", "null", "-"], input=x.astype("f4").tobytes(),
                         capture_output=True, check=True).stderr.decode()
    return float(log.rsplit("Integrated loudness:", 1)[1].split("I:")[1].split("LUFS")[0]), "LUFS"


def audible(x):
    """Level in dB as the ear weighs it (A curve). Two clips can match in loudness() while the brighter one stands out more."""
    f2 = np.fft.rfftfreq(len(x), 1 / SR) ** 2
    curve = 12194 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194 ** 2))
    return 10 * np.log10(((np.abs(np.fft.rfft(x, axis=0)) * curve[:, None]) ** 2).sum() / len(x) ** 2 / x.shape[1] + 1e-20)


def darken(x, cut):
    """Take `cut` dB off everything above about 500 Hz."""
    low = signal.sosfiltfilt(signal.butter(1, 500, "lowpass", fs=SR, output="sos"), x, axis=0)
    return low + (x - low) * 10 ** (-cut / 20)


def limit(x, ceiling):
    """Look-ahead limiter, then a soft knee that never passes the ceiling."""
    peak = np.abs(x).max(1)
    held = np.lib.stride_tricks.sliding_window_view(np.pad(peak, (0, 66)), 67).max(1)
    fall = np.exp(-1 / (.03 * SR))
    env = np.empty_like(held)
    level = 0.0
    for i, v in enumerate(held):
        env[i] = level = max(v, level * fall)
    x = x * np.minimum(1, 2.5 * ceiling / (env + 1e-9))[:, None]     # the rest is left for the knee
    knee = .6 * ceiling
    over = np.maximum(np.abs(x) - knee, 0)
    return np.where(over > 0, np.sign(x) * (knee + (ceiling - knee) * np.tanh(over / (ceiling - knee))), x)


def master(x, want):
    """Fade the ends and drive into the limiter until the encoded clip is as loud as stock."""
    x = band(x.T, 28).T
    fade_in, fade_out = int(.0007 * SR), min(int(.03 * SR), len(x) // 6)
    ends = np.ones(len(x))
    ends[:fade_in] = np.linspace(0, 1, fade_in)
    ends[-fade_out:] = np.linspace(1, 0, fade_out) ** 2
    x = x * ends[:, None] / np.abs(x).max()
    ceiling, low, high = PEAK * .96, -40.0, 45.0         # drive in dB
    for _ in range(30):
        drive = (low + high) / 2
        mp3 = encode(limit(x * 10 ** (drive / 20), ceiling))
        y = decode(mp3, x.shape[1])
        if np.abs(y).max() >= PEAK:                      # the encoder overshot
            ceiling *= .96 * PEAK / np.abs(y).max()
            low, high = -40.0, 45.0                      # the old bounds were for the higher ceiling
            continue
        error = loudness(y)[0] - want
        if abs(error) < .35:
            return mp3, y
        low, high = (drive, high) if error < 0 else (low, drive)
    sys.exit(f"could not reach {want:.1f}: {error:+.1f} dB off")


def unpack(raw):
    """(header version, blocks, CTRL value, mp3) of a vsnd_c; the audio follows the resource."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "a"
        work.write_bytes(raw)
        _, version, blocks = read_resource(work)
    ctrl = kv3_read_block(next(b.data for b in blocks if b.typ == b"CTRL")).value
    mp3 = raw[struct.unpack_from("<I", raw)[0]:]
    if ctrl["m_vSound"]["m_nStreamingSize"] != len(mp3) or str(ctrl["m_vSound"]["m_nFormat"]) != "MP3":
        sys.exit("this vsnd_c layout is new: the audio is not an MP3 of m_nStreamingSize bytes at the end")
    return version, blocks, ctrl, mp3


def envelope(curve, y, window, threshold):
    """Redraw the stock envelope analyser's curve: mono RMS per window, joined by straight lines."""
    mono, step, duration = y.mean(1), int(window * SR), float(np.float32(len(y) / SR))
    xs = [i * window for i in range(max(1, int(duration / window)))]
    ys = [float(np.sqrt((mono[i * step:(i + 1) * step] ** 2).mean())) for i in range(len(xs))]
    ys = [min(v, 1.0) if v >= threshold else 0.0 for v in ys]
    slopes = [0.0] + [(b - a) / window for a, b in zip(ys, ys[1:])] + [0.0]
    curve["m_spline"] = [{"x": x, "y": v, "m_flSlopeIncoming": slopes[i], "m_flSlopeOutgoing": slopes[i + 1]}
                         for i, (x, v) in enumerate(zip(xs, ys))]
    curve["m_tangents"] = [dict(curve["m_tangents"][0]) for _ in xs]
    curve["m_vDomainMaxs"] = [duration, curve["m_vDomainMaxs"][1]]


def pack(raw, mp3, y):
    """The stock file with mp3 (decoding to y) as its audio."""
    version, blocks, ctrl, _ = unpack(raw)
    ctrl["m_vSound"].update(m_nSampleCount=len(y), m_flDuration=float(np.float32(len(y) / SR)), m_nStreamingSize=len(mp3))
    analyser = ctrl.get("m_pEnvelopeAnalyzer")
    if analyser:
        envelope(analyser["m_curve"], y, float(analyser["m_fAnalysisWindowMs"]) / 1000,
                 float(analyser["m_flThreshold"]))
    data = kv3_write_block(ctrl)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "a"
        write_resource(work, version, [Block(b.typ, data if b.typ == b"CTRL" else b.data) for b in blocks])
        return work.read_bytes() + mp3


def prove(raw):
    """Rebuild a stock file around its own audio and read it back."""
    _, blocks, ctrl, mp3 = unpack(raw)
    channels = ctrl["m_vSound"]["m_nChannels"]
    _, again_blocks, again, again_mp3 = unpack(pack(raw, mp3, decode(mp3, channels)))
    same = [(b.typ, b.data) for b in blocks if b.typ != b"CTRL"] == \
           [(b.typ, b.data) for b in again_blocks if b.typ != b"CTRL"]
    if not same or again_mp3 != mp3 or str(dict(ctrl["m_vSound"])) != str(dict(again["m_vSound"])):
        sys.exit("container round trip failed")
    old = [p["y"] for p in ctrl["m_pEnvelopeAnalyzer"]["m_curve"]["m_spline"]]
    new = [p["y"] for p in again["m_pEnvelopeAnalyzer"]["m_curve"]["m_spline"]]
    print(f"container round trip: header, audio and {len(old)} -> {len(new)} envelope points read back; "
          f"largest envelope difference from stock {max(abs(a - b) for a, b in zip(old, new)):.3f}")


def make(job):
    """One new sound, shaped to its stock file. Never louder than stock to the ear, so that nobody gains by hearing it:
    first the highs come down, then, if that is not enough, the level."""
    name, raw = job
    maker, i, size, wet = MAKERS[name]
    _, _, ctrl, mp3 = unpack(raw)
    channels, count = ctrl["m_vSound"]["m_nChannels"], ctrl["m_vSound"]["m_nSampleCount"]
    if ctrl["m_vSound"]["m_nRate"] != SR:
        raise SystemExit(f"{name} is not {SR} Hz any more")
    rng, stock = np.random.default_rng(zlib.crc32(name.encode())), decode(mp3, channels)
    x = maker(rng, i, count / SR)
    x = np.tanh(2.2 * x / np.abs(x).max())                      # saturation: harmonics on the low end
    x = room(rng, np.pad(x, (0, max(0, count - len(x))))[:count], channels, size, wet)
    want, ear = loudness(stock)[0], audible(stock)
    for cut in 0, 4, 8, 12:
        new, y = master(darken(x, cut), want)
        if audible(y) - ear <= .5:
            break
    for _ in range(4):
        if audible(y) - ear <= .5:
            break
        want -= audible(y) - ear
        new, y = master(darken(x, cut), want)
    return name, pack(raw, new, y)


def synthesise(load):
    """{path: bytes} of the new sounds."""
    with ProcessPoolExecutor(4) as pool:
        return dict(pool.map(make, [(name, load(name)) for name in MAKERS]))


def check(folder):
    """Decode every packed file and compare it with its stock counterpart."""
    files = {n: load() for n, load in B.read_vpk(OUT).items()}
    if set(files) != set(MAKERS):
        sys.exit("the package does not hold exactly the sounds listed here")
    print(f"{'file':44} {'seconds':>7} {'stock':>7} {'loudness':>9} {'stock':>7} {'unit':6} {'peak dB':>7} {'to the ear':>10}")
    worst_length = worst_level = 0.0
    worst_peak, bad, heard, ears = -99.0, [], {}, []
    for name in MAKERS:
        _, _, ctrl, mp3 = unpack(files[name])
        _, _, stock, old = unpack((Path(folder) / name).read_bytes())
        sound, was = ctrl["m_vSound"], stock["m_vSound"]
        y, x = decode(mp3, sound["m_nChannels"]), decode(old, was["m_nChannels"])
        (level, unit), (want, _) = loudness(y), loudness(x)
        peak = 20 * np.log10(np.abs(y).max())
        length, ear = abs(len(y) / len(x) - 1), audible(y) - audible(x)
        same = all(sound[k] == was[k] for k in ("m_nRate", "m_nChannels", "m_nFormat", "m_nLoopStart", "m_nLoopEnd"))
        if not (same and len(y) == sound["m_nSampleCount"] and length <= .05 and level - want <= 1 and ear <= 1 and peak < -1):
            bad.append(name)
        if old[2000:2400] in mp3 or mp3 == old:
            bad.append(name + " holds stock audio")
        worst_length, worst_level = max(worst_length, length), max(worst_level, level - want)
        ears.append(ear)
        worst_peak, heard[name] = max(worst_peak, peak), y
        print(f"{name.rpartition('/')[2][:-7]:44} {len(y) / SR:7.3f} {len(x) / SR:7.3f} {level:9.1f} {want:7.1f} "
              f"{unit:6} {peak:7.2f} {ear:+10.1f}")
    # variations of one sound must not be near copies of each other
    closest = 1.0
    for a in heard:
        for b in heard:
            if a < b and MAKERS[a][0] is MAKERS[b][0]:
                m, n = (heard[k].mean(1)[:min(len(heard[a]), len(heard[b]))] for k in (a, b))
                closest = min(closest, 1 - abs(float(np.corrcoef(m, n)[0, 1])))
    print(f"{len(files)} files; worst length {worst_length:.2%}; against stock, loudness at most {worst_level:+.2f} dB "
          f"and level to the ear {min(ears):+.1f} to {max(ears):+.1f} dB; "
          f"peak {worst_peak:.2f} dBFS; most alike variations differ by {closest:.2f} (1 - correlation)")
    if bad:
        sys.exit(f"failed: {bad}")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    load = lambda name: (folder / name).read_bytes()
    prove(load(next(iter(MAKERS))))
    files = synthesise(load)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    B.write_vpk(OUT, files)
    check(folder)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
