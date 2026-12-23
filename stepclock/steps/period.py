"""How long is one repeat? Answered without a single label."""
import numpy as np

from .. import HZ


def period(x, low=8, high=90) -> float | None:
    """Seconds for one repeat, or None. Compares the video with itself, shifted in time.

    A repeated job looks like itself again after one full repeat. We take the first strong match,
    because two and three repeats match as well.
    """
    x = np.asarray(x, np.float64)
    z = x - x.mean(0)
    z = z / (np.linalg.norm(z, axis=1, keepdims=True) + 1e-6)
    lags = np.arange(int(low * HZ), min(int(high * HZ), len(z) // 2))
    if len(lags) < 8:
        return None
    # The inverse transform of the summed power spectra gives the dot products
    # for every lag at once. Pad against wrap-around and tile wide GPU features.
    size = 1 << (len(z) + int(lags[-1]) - 1).bit_length()
    power = np.zeros(size // 2 + 1)
    for col in range(0, z.shape[1], 32):
        spectrum = np.fft.rfft(z[:, col:col + 32], n=size, axis=0)
        power += (np.abs(spectrum) ** 2).sum(1)
    r = np.fft.irfft(power, n=size)[lags] / (len(z) - lags)
    r = np.convolve(r, np.ones(7) / 7, "same")
    if r.max() < .02:
        return None
    top = [i for i in range(1, len(r) - 1)
           if r[i - 1] <= r[i] >= r[i + 1] and r[i] > .7 * r.max()]
    return float(lags[top[0]] / HZ) if top else None
