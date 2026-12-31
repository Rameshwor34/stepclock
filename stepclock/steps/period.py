"""How long is one repeat? Answered without a single label."""
import numpy as np

from .. import HZ


def period(x, low=2, high=300) -> float | None:
    """Seconds for one repeat, or None. Compares the video with itself, shifted in time.

    A repeated job looks like itself again after one full repeat. We take the first strong match,
    because two and three repeats match as well. An answer at the edge of the range is none: the
    true length then lies outside.
    """
    x = np.asarray(x, np.float64)
    z = x - x.mean(0)
    z = z / (np.linalg.norm(z, axis=1, keepdims=True) + 1e-6)
    lags = np.arange(min(int(high * HZ), len(z) // 2))
    if len(lags) < low * HZ + 8:
        return None
    # The inverse transform of the summed power spectra gives the dot products
    # for every lag at once. Pad against wrap-around and tile wide GPU features.
    size = 1 << (len(z) + int(lags[-1]) - 1).bit_length()
    power = np.zeros(size // 2 + 1)
    for col in range(0, z.shape[1], 32):
        spectrum = np.fft.rfft(z[:, col:col + 32], n=size, axis=0)
        power += (np.abs(spectrum) ** 2).sum(1)
    r = np.fft.irfft(power, n=size)[lags] / (len(z) - lags)
    r = np.convolve(np.pad(r, 3, "edge"), np.ones(7) / 7, "valid")
    # Close by, every video looks like itself. Only a dip and then a new rise is a repeat.
    away = int(low * HZ)
    top = [i for i in range(away, len(r) - 1) if r[i - 1] <= r[i] >= r[i + 1]
           and r[i] >= .02 and r[:i].min() < .6 * r[i]]
    best = max((r[i] for i in top), default=0)
    return next((float(i / HZ) for i in top if r[i] > .7 * best), None)
