"""Made-up jobs, where the true times are known because we chose them.

They prove that the code works. They say nothing about real factories.
"""
import numpy as np

from . import HZ
from .repeats import Repeat


def made_up_times(repeats, steps, seed, spread=.12, lead=1.0) -> list[Repeat]:
    r = np.random.default_rng(seed)
    usual = r.uniform(1.6, 4, steps)
    out, t = [], lead
    for _ in range(repeats):
        ends, now = {}, t
        for k in range(steps):
            now += float(usual[k] * r.lognormal(0, spread))
            ends[k + 1] = now
        out.append(Repeat(t, ends))
        t = now
    return out


def made_up_features(repeats=20, steps=5, noise=1.0, seed=0, width=32, spread=.12):
    """Rows of numbers that drift from one step's pattern to the next, plus smooth noise."""
    truth = made_up_times(repeats, steps, seed, spread)
    r = np.random.default_rng([seed, 1])
    shape = r.normal(size=(steps + 1, width))           # row 0 is the background
    n = int((truth[-1].end + 1) * HZ)
    t = np.arange(n) / HZ + .5 / HZ                     # the middle of each row
    at, look = [0.0], [shape[0]]
    for rep in truth:
        begin = rep.start
        for k in sorted(rep.ends):
            for share in (.12, .88):                    # still inside a step, quick at the edge
                at.append(begin + share * (rep.ends[k] - begin))
                look.append(shape[k] + (share - .5) * .6 * shape[(k + 1) % (steps + 1)])
            begin = rep.ends[k]
    looks = np.array(look)
    x = np.stack([np.interp(t, at, looks[:, d]) for d in range(width)], 1)
    e = np.random.default_rng([seed, 2]).normal(size=x.shape)
    for i in range(1, n):
        e[i] = .6 * e[i - 1] + .8 * e[i]
    return (x + noise * e).astype(np.float32), truth
