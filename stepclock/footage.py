"""Do two files show the same footage? Then one of them must not teach what the other one tests.

Checksums do not see this: a blurred copy, a shorter cut or a second download is another file. So
this compares what the pictures show, moment by moment, at every shift of one against the other.
"""
import numpy as np

from . import HZ

LEAST = 20          # seconds that have to be the same
# 1 is the same picture. All but the worst tenth of the moments have to be above this. In our
# made-up videos, copies with strong compression reach .97, and other repeats of one job .44.
ALIKE = .9


def _unit(x, mean):
    x = x - mean
    return x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-9)


def shared(a, b) -> float:
    """Seconds that both show, or 0. a and b hold one row of features for each moment."""
    a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
    least = round(LEAST * HZ)
    if min(len(a), len(b)) < least:
        return 0.
    mean = (a.sum(0) + b.sum(0)) / (len(a) + len(b))
    a, b = _unit(a, mean), _unit(b, mean)
    size = 1 << (len(a) + len(b) - 1).bit_length()
    total = np.zeros(size)
    for c in range(0, a.shape[1], 32):              # every shift at once, a few columns at a time
        total += np.fft.irfft(np.fft.rfft(a[:, c:c + 32], size, axis=0)
                              * np.conj(np.fft.rfft(b[:, c:c + 32], size, axis=0)), size,
                              axis=0).sum(1)
    shift = np.arange(-len(b) + least, len(a) - least + 1)          # a[i + shift] meets b[i]
    long = np.minimum(len(a), len(b) + shift) - np.maximum(0, shift)
    s = int(shift[np.argmax(total[shift] / long)])
    first, last = max(0, s), min(len(a), len(b) + s)
    same = (a[first:last] * b[first - s:last - s]).sum(1)
    return (last - first) / HZ if float(np.quantile(same, .1)) > ALIKE else 0.
