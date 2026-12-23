"""Time a new repeat by lining it up with a labelled one. No training.

Dynamic time warping stretches one repeat over another so that moments that look alike meet.
The edges you labelled on the first are then carried across.
"""
from dataclasses import dataclass

import numpy as np

from .. import HZ
from ..repeats import Repeat, row


def _far(a, b):
    a = a / (np.linalg.norm(a, axis=1, keepdims=True) + 1e-9)
    b = b / (np.linalg.norm(b, axis=1, keepdims=True) + 1e-9)
    return 1 - a @ b.T


def accumulate(c, free=False) -> np.ndarray:
    """The cheapest way to reach each pair of moments.

    free: the match may begin anywhere in b. A diagonal step then counts double, because it uses
    up time on both sides. Without that, the cheapest match is always the shortest one.
    Cells on one diagonal do not need each other, so each diagonal is computed in one go.
    """
    n, m = c.shape
    D = np.full((n + 1, m + 1), np.inf)
    D[0, 0] = 0
    if free:
        D[0] = 0
    both = 2 if free else 1
    for k in range(2, n + m + 1):
        i = np.arange(max(1, k - m), min(n, k - 1) + 1)
        j = k - i
        w = c[i - 1, j - 1]
        D[i, j] = np.minimum(D[i - 1, j - 1] + both * w,
                             np.minimum(D[i - 1, j], D[i, j - 1]) + w)
    return D


def _walk_back(D, c, i, j, free=False):
    """The pairs of the best match, from its end to its start."""
    out, both = [], 2 if free else 1
    while i > 0 and j > 0:
        out.append((i - 1, j - 1))
        w = c[i - 1, j - 1]
        k = int(np.argmin([D[i - 1, j - 1] + both * w, D[i - 1, j] + w, D[i, j - 1] + w]))
        i, j = i - (k != 2), j - (k != 1)
    return out


def dtw_edges(tmpl, tmpl_edges, x) -> list[int]:
    c = _far(tmpl, x)
    first = {}
    for i, j in _walk_back(accumulate(c), c, *c.shape):
        first[i] = j                                    # going back, so the smallest j stays
    return [first[e] if e < len(tmpl) else len(x) for e in tmpl_edges]


def _along(c, pairs) -> float:
    """The mean distance between the moments that a match brings together."""
    i, j = np.array(pairs).T
    return float(c[i, j].mean())


def _usual_best(score, n) -> int:
    """The middle one of the three best places. The very best may be the template itself."""
    s, best = score.copy(), []
    for _ in range(3):
        j = int(np.argmin(s))
        if not np.isfinite(s[j]):
            break
        best.append(j)
        s[max(0, j - 2 * n):j + 2 * n + 1] = np.inf
    return best[len(best) // 2]


def find(tmpl, x, alike=None) -> list[tuple[int, int]]:
    """Every place in x that looks like tmpl: (first row, row after the last).

    `alike` is the usual distance between matching moments of two repeats. We subtract a value
    halfway between it and the distance of any two moments. Then a stretch that matches lowers the
    score and one that does not raises it, so a match grows to its natural length.

    All matches are chosen together: best[j] is the lowest total score for the first j rows of x.
    There, either nothing ends, or a match ends that began where another best total stopped.
    """
    n, c = len(tmpl), _far(tmpl, x)
    m = c.shape[1]
    if alike is None:
        D = accumulate(c, free=True)
        j = _usual_best(D[n, 1:], n)
        alike = _along(c, _walk_back(D, c, n, j + 1, free=True))
    toll = n * (c.mean() - alike) / 2           # a match must be half as good as a usual one
    c = c - (alike + c.mean()) / 2
    D, best = np.full((n + 1, m + 1), np.inf), np.zeros(m + 1)
    D[0, 0] = 0
    for j in range(1, m + 1):
        w = c[:, j - 1]
        step = np.minimum(D[:-1, j - 1] + 2 * w, D[1:, j - 1] + w)
        down = np.cumsum(w)                     # moving on in tmpl while x stands still
        D[1:, j] = down + np.minimum.accumulate(step - down)
        best[j] = D[0, j] = min(best[j - 1], D[n, j] + toll)
    out, j = [], m
    while j > 0:
        if best[j] == best[j - 1]:
            j -= 1
            continue
        i, e = n, j
        while i > 0:
            w = c[i - 1, j - 1]
            k = int(np.argmin([D[i - 1, j - 1] + 2 * w, D[i, j - 1] + w,
                               D[i - 1, j] + w if i > 1 else np.inf]))
            i, j = i - (k != 1), j - (k != 2)
        if .5 < (e - j) / n < 2:
            out.append((j, e))
    return out[::-1]


def _distances(cut):
    # Reuse this matrix across the leave-one-out fits. The DTW cost is symmetric,
    # though dividing by the length of the source makes the final score directional.
    costs = np.zeros((len(cut), len(cut)))
    for i, (a, _) in enumerate(cut):
        for j in range(i):
            costs[i, j] = costs[j, i] = accumulate(_far(a, cut[j][0]))[-1, -1]
    return costs / np.array([len(a) for a, _ in cut])[:, None]


def average(cut, turns=3, distances=None):
    """One clean example made of all labelled repeats and the index of its base."""
    if distances is None:
        distances = _distances(cut)
    base = int(np.argmin(np.sum(distances, 1)))
    tmpl = np.asarray(cut[base][0], np.float64)
    for _ in range(turns if len(cut) > 1 else 0):
        total, count = np.zeros_like(tmpl), np.zeros(len(tmpl))
        for x, _ in cut:
            c = _far(tmpl, x)
            for i, j in _walk_back(accumulate(c), c, *c.shape):
                total[i] += x[j]
                count[i] += 1
        tmpl = total / count[:, None]
    return tmpl, base


@dataclass
class Warp:
    tmpl: np.ndarray
    edges: dict[int, int]
    mean: np.ndarray
    alike: float | None

    @classmethod
    def train(cls, runs, blend=False):
        """runs is a list of (features, repeats). blend: use the average of all of them."""
        mean = np.concatenate([x for x, _ in runs]).astype(np.float64).mean(0)
        cut = [(x[row(r.start):row(r.end)] - mean, r)
               for x, rs in runs for r in rs if r.kind == "normal"]
        if not cut:
            raise ValueError("matching needs at least one labelled repeat")
        distances = _distances(cut)
        clean, base = average(cut, turns=3 if blend else 0, distances=distances)
        r = cut[base][1]
        edges = {k: row(t) - row(r.start) for k, t in r.ends.items()}
        if len(cut) == 1:
            return cls(clean, edges, mean, None)
        # How far is a repeat from an example that was made without it?
        tables = []
        for i in range(len(cut)):
            rest = cut[:i] + cut[i + 1:]
            subset = np.delete(np.delete(distances, i, axis=0), i, axis=1)
            template, _ = average(rest, turns=1 if blend else 0, distances=subset)
            tables.append(_far(template, cut[i][0]))
        alike = float(np.median([_along(c, _walk_back(accumulate(c), c, *c.shape))
                                 for c in tables]))
        return cls(clean, edges, mean, alike)

    def repeats(self, x) -> list[Repeat]:
        x = np.asarray(x, np.float64) - self.mean
        out = []
        for a, b in find(self.tmpl, x, self.alike):
            ends = dtw_edges(self.tmpl, list(self.edges.values()), x[a:b])
            out.append(Repeat(a / HZ, {k: (a + e) / HZ for k, e in zip(self.edges, ends)}))
        return out
