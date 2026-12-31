"""One repeat of a job: when it starts and when each step ends, in seconds.

A step begins where the one before it ends. A pause
inside a repeat belongs to no step. `to_path` and `from_path` translate between repeats
and the model's view: one step number for each row of features, 0 for "none of the steps".
"""
from dataclasses import dataclass, field

import numpy as np

from . import HZ

UNKNOWN = -100      # nobody labelled this moment
PAUSE = -1          # a person marked it: nobody worked, in the middle of a repeat


@dataclass
class Repeat:
    start: float
    ends: dict[int, float]              # step number -> second where it ends
    kind: str = "normal"                # normal, odd or unfinished
    doubt: dict[int, float] = field(default_factory=dict)   # 0 is the start
    pauses: tuple[tuple[float, float], ...] = ()            # nobody worked. Not in any step time

    @property
    def end(self) -> float:
        return max(self.ends.values())

    def step_times(self) -> dict[int, float]:
        out, t = {}, self.start
        for k in sorted(self.ends):
            out[k] = self.ends[k] - t - sum(
                max(0., min(b, self.ends[k]) - max(a, t)) for a, b in self.pauses)
            t = self.ends[k]
        return out


def row(seconds: float) -> int:
    return round(seconds * HZ)


def spans(repeats: list[Repeat]) -> list[list[Repeat]]:
    """Group repeats that follow each other. A short rest belongs to a group, a long one ends it."""
    rs = sorted(repeats, key=lambda r: r.start)
    if not rs:
        return []
    rest = .5 * float(np.median([r.end - r.start for r in rs]))
    out = [[rs[0]]]
    for r in rs[1:]:
        if r.start - out[-1][-1].end <= rest:
            out[-1].append(r)
        else:
            out.append([r])
    return out


def to_path(repeats: list[Repeat], n: int, pause=UNKNOWN) -> np.ndarray:
    """pause: what the marked pauses inside a repeat become.

    A rest between two repeats is background if no whole repeat fits in it. In a longer one a
    repeat may hide."""
    y = np.full(n, UNKNOWN)
    whole = min((r.end - r.start for r in repeats if r.kind == "normal"), default=0)
    rs = sorted(repeats, key=lambda r: r.start)
    for a, b in zip(rs, rs[1:]):
        if 0 < b.start - a.end < whole:
            y[row(a.end):row(b.start)] = 0
    for group in spans(repeats):
        y[row(group[0].start):row(group[-1].end)] = 0
        for r in group:
            if r.kind != "normal":          # an odd repeat teaches nothing about the usual one
                y[row(r.start):row(r.end)] = UNKNOWN
                continue
            t = r.start
            for k in sorted(r.ends):
                y[row(t):row(r.ends[k])] = k
                t = r.ends[k]
            for since, until in r.pauses:           # a pause does not look like the step around it
                y[row(since):row(until)] = pause
    return y


def segments(path) -> list[tuple[int, int, int]]:
    """[(step, first row, row after the last)] without the background."""
    path = np.asarray(path)
    b = np.r_[0, np.flatnonzero(np.diff(path)) + 1, len(path)]
    return [(int(path[s]), int(s), int(e)) for s, e in zip(b[:-1], b[1:]) if path[s] > 0]


def from_path(path, required: set[int]) -> list[Repeat]:
    """A new repeat begins whenever the step number does not go up."""
    out, last = [], None
    for k, s, e in segments(path):
        if last is None or k <= last:
            out.append(Repeat(s / HZ, {}))
        out[-1].ends[k] = e / HZ
        last = k
    for r in out:
        if not required <= set(r.ends):
            r.kind = "unfinished"
    return out
