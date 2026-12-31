"""Find the best order of steps, and say how sure each edge is.

The step model gives a chance for each step at each moment. Taken alone, those flicker. The order
rules, counted from your labels, say which step may follow which.
"""
import numpy as np

from .. import HZ


def transitions(runs, classes: int, floor=1e-4) -> np.ndarray:
    """Log chance of going from one step to the next, counted from labelled rows only."""
    n = np.full((classes, classes), floor)
    for y in runs:
        a, b = np.asarray(y[:-1]), np.asarray(y[1:])
        ok = (a >= 0) & (b >= 0)
        np.add.at(n, (a[ok], b[ok]), 1)
    return np.log(n / n.sum(1, keepdims=True))


def viterbi(logp, trans) -> np.ndarray:
    """The single best path. logp is [time, step] and trans is [from, to], both logs."""
    T, C = logp.shape
    s, back = logp[0], np.zeros((T, C), int)
    for t in range(1, T):
        m = s[:, None] + trans
        back[t], s = m.argmax(0), m.max(0) + logp[t]
    path = [int(s.argmax())]
    for t in range(T - 1, 0, -1):
        path.append(int(back[t, path[-1]]))
    return np.array(path[::-1])


def _lse(a, axis):
    m = a.max(axis, keepdims=True)
    return (m + np.log(np.exp(a - m).sum(axis, keepdims=True))).squeeze(axis)


def edge_moments(logp, trans, edges, half=15, near=4) -> list[tuple[float, float]]:
    """[(second, doubt in seconds)] for each edge (step before, step after, row).

    A[t] adds up all paths that lead to row t, B[t] all that go on from there. Together they give
    a chance for every possible moment of the edge. Its spread is the doubt.

    Rows are 0.13 seconds apart. The chances of the rows close by say where between two rows the
    edge lies, so the second is their mean and not the row itself.
    """
    T, C = logp.shape
    A, B = np.zeros((T, C)), np.zeros((T, C))
    A[0] = logp[0]
    for t in range(1, T):
        A[t] = _lse(A[t - 1][:, None] + trans, 0) + logp[t]
    for t in range(T - 2, -1, -1):
        B[t] = _lse(trans + logp[t + 1] + B[t + 1], 1)
    out = []
    for a, b, t in edges:
        w = np.arange(max(1, t - half), min(T, t + half + 1))
        q = A[w - 1, a] + trans[a, b] + logp[w, b] + B[w, b]
        q = np.exp(q - q.max())
        q /= q.sum()
        close = np.abs(w - t) <= near
        at = float((q * w)[close].sum() / q[close].sum()) if q[close].sum() > 0 else float(t)
        out.append((at / HZ, float(np.sqrt((q * (w - (q * w).sum()) ** 2).sum()) / HZ)))
    return out


def edge_doubt(logp, trans, edges, half=15) -> list[float]:
    """Only the doubt of each edge."""
    return [d for _, d in edge_moments(logp, trans, edges, half)]
