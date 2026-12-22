"""Seamless textures for the glow layers: blue rim, crackling veins, drifting smoke."""
import numpy as np
from scipy.ndimage import gaussian_filter

SIZE = 2048


def noise(seed, base, octaves=5, fall=.55, stretch=1.0):
    """Periodic fractal noise with zero mean and unit spread, built in frequency space."""
    rng = np.random.default_rng(seed)
    fy, fx = np.fft.fftfreq(SIZE)[:, None] * SIZE, np.fft.rfftfreq(SIZE)[None] * SIZE
    radius = np.hypot(fy, fx * stretch)
    band = np.zeros_like(radius)
    for o in range(octaves):
        c = base * 2 ** o
        band += fall ** o * np.exp(-((radius - c) / (c * .45)) ** 2) / c
    spectrum = np.fft.rfft2(rng.normal(size=(SIZE, SIZE))) * band
    a = np.fft.irfft2(spectrum, s=(SIZE, SIZE))
    return (a - a.mean()) / a.std()


def ramp(t, *stops):
    xs = [s[0] for s in stops]
    return np.stack([np.interp(t, xs, [s[1][c] for s in stops]) for c in range(3)], -1)


def rim():
    a = np.clip(.72 + .16 * noise(1, 4, 3), .35, 1)
    return np.dstack([np.broadcast_to([.16, .50, 1.0], a.shape + (3,)), a])


def arcs():
    a = np.zeros((SIZE, SIZE))
    for seed, width, weight in ((11, .026, 1.0), (12, .018, .8), (13, .012, .5)):
        n = noise(seed, 3 if seed != 13 else 6, 6, .62)
        slope = np.hypot(np.roll(n, -1, 0) - n, np.roll(n, -1, 1) - n) * 60 + .35
        line = np.exp(-(n / (width * slope)) ** 2)
        gate = np.clip(noise(seed + 20, 3, 3) * 1.4 + .15, 0, 1)      # veins start and stop
        a = np.maximum(a, line * gate * weight)
    halo = gaussian_filter(a, 9, mode="wrap") * 1.5 + gaussian_filter(a, 28, mode="wrap") * 1.2
    a = np.clip(a + .55 * halo, 0, 1)
    return np.dstack([ramp(a, (0, (.05, .28, 1)), (.45, (.22, .62, 1)), (1, (.88, .97, 1))), a])


def smoke():
    x, y = noise(31, 3, 4) * 46, noise(32, 3, 4) * 46                  # swirl the noise
    row, col = np.mgrid[:SIZE, :SIZE]
    n = noise(33, 4, 6, .6)[(row + y.astype(int)) % SIZE, (col + x.astype(int)) % SIZE]
    a = np.clip(gaussian_filter(n, 5, mode="wrap") * .42 + .34, 0, 1) ** 1.6
    return np.dstack([ramp(a, (0, (.05, .22, 1)), (1, (.30, .62, 1))), a])
