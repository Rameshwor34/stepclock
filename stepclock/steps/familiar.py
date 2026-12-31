"""Does a guess look like the job at all?

A step model has to put some step on every moment, so it also "finds" a job in a video of another
one. Here each guess is lined up with the repeats that a person labelled. If it is closer to any
two moments of the job than to a usual pair of repeats, it is probably something else.
"""
import numpy as np

from ..repeats import Repeat, row
from .dtw import _along, _far, _walk_back, accumulate

MOST = 12           # labelled repeats to compare with. More cost time and change little


def _apart(a, b) -> float:
    c = _far(a, b)
    return _along(c, _walk_back(accumulate(c), c, *c.shape))


class Familiar:
    def __init__(self, runs):
        """runs: [(features, labelled repeats)], the ones the model learned from."""
        self.mean = np.concatenate([x for x, _ in runs]).astype(np.float64).mean(0)
        cut = [self._cut(x, r) for x, rs in runs for r in rs if r.kind == "normal"]
        cut = [c for c in cut if len(c) > 1]
        self.examples = [cut[i] for i in
                         np.unique(np.linspace(0, len(cut) - 1, min(MOST, len(cut))).astype(int))]
        self.limit = None
        if len(self.examples) > 1:
            usual = np.median([min(_apart(a, b) for j, b in enumerate(self.examples) if j != i)
                               for i, a in enumerate(self.examples)])
            chance = np.mean([_far(self.examples[0], b).mean() for b in self.examples[1:]])
            self.limit = float(usual + chance) / 2

    def _cut(self, x, r: Repeat):
        return np.asarray(x[row(r.start):row(r.end)], np.float64) - self.mean

    def strange(self, x, r: Repeat) -> bool:
        """Is it too far from every example? With one example there is nothing to compare with."""
        mine = self._cut(x, r)
        if self.limit is None or len(mine) < 2:
            return False
        return min(_apart(e, mine) for e in self.examples) > self.limit


def another_job(strange: list[bool]) -> bool:
    """Most of what was found in a video looks strange, so the video shows something else."""
    return len(strange) > 0 and sum(strange) > len(strange) / 2
