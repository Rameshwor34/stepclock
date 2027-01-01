"""For jobs with long repeats, where people differ: the order of the steps and their usual lengths.

The step model suits short jobs that one person repeats. When a repeat takes minutes and every
person does it in another way, three things help:

- each video is centred on itself, so that clothes, hands and light count less,
- four rows become one, so that a network sees minutes and not seconds,
- the order of the steps and how long each one usually takes decide together with the pictures.
"""
import math
from dataclasses import dataclass, field

import numpy as np
import torch
import torch.nn.functional as F

from .. import HZ
from ..repeats import Repeat
from ..words import say
from .model import Head, loss

LONG = 60.          # seconds. Below that the other methods see enough of a repeat
LEAST = 4           # labelled repeats. Fewer say nothing about the usual length of a step
POOL = 4            # rows that become one
RATE = HZ / POOL
SPREAD = .25        # the least spread of a step's length, as a logarithm. 0.25 is about a quarter
# How much a usual length counts. The rows of one step are much alike, so the networks are far too
# sure of them. On people who were not in the test, anything from 6 to 50 did nearly the same.
# The lowest of them leaves the most to the pictures.
WEIGHT = 6.
SKIP = 6.           # what it costs to leave out a step that may be missing


def suits(repeats) -> bool:
    normal = [r.end - r.start for r in repeats if r.kind == "normal"]
    return len(normal) >= LEAST and float(np.median(normal)) >= LONG


def _pool(x) -> np.ndarray:
    x = np.asarray(x, np.float32)
    n = len(x) // POOL * POOL
    return x[:n].reshape(-1, POOL, x.shape[1]).mean(1)


def _labels(repeats, n: int, alone: bool) -> np.ndarray:
    """One step for each pooled row. alone: whoever labelled says that nothing else is in there."""
    def at(seconds):
        return min(n, max(0, round(seconds * RATE)))
    y = np.full(n, 0 if alone else -100)
    rs = sorted(repeats, key=lambda r: r.start)
    whole = min((r.end - r.start for r in rs if r.kind == "normal"), default=0)
    for a, b in zip(rs, rs[1:]):
        if b.start - a.end < whole:         # no whole repeat fits in between
            y[at(a.end):at(b.start)] = 0
    for r in rs:
        y[at(r.start):at(r.end)] = -100
        if r.kind == "normal":
            t = r.start
            for k in sorted(r.ends):
                y[at(t):at(r.ends[k])] = k
                t = r.ends[k]
            for since, until in r.pauses:
                y[at(since):at(until)] = -100
    return y


def best_order(logp, usual, spread, needed, weight=WEIGHT) -> list[tuple[int, dict[int, int]]]:
    """[(first row, {step: row after its last})] for every repeat, chosen all together.

    logp: [time, step], with 0 for "none of the steps". done[k][t] is the best total for the first
    t rows if step k ends there, and done[0][t] if no step is under way. A step adds its rows and
    loses points for an unusual length.
    """
    T, steps = len(logp), logp.shape[1] - 1
    total = np.vstack([np.zeros(steps + 1), np.cumsum(logp, 0)])
    done, came = np.full((steps + 1, T + 1), -np.inf), np.zeros((steps + 1, T + 1, 2), int)
    done[0, 0] = 0
    costs = []
    for k in range(steps):
        most = min(T, max(2, math.ceil(math.exp(usual[k] + 4 * spread[k]) * RATE)))
        off = np.log(np.arange(1, most + 1) / RATE) - usual[k]      # a usual length costs nothing
        costs.append(weight * (.5 * (off / spread[k]) ** 2 + off))
    # before[k][s]: the best total when step k may begin at row s, and which step came before it.
    before, which = np.full((steps + 1, T + 1), -np.inf), np.zeros((steps + 1, T + 1), int)

    def opens(t):
        best, last = done[0, t], 0
        for k in range(1, steps + 1):
            before[k, t], which[k, t] = best, last
            best = best - SKIP if k not in needed else -np.inf
            if done[k, t] > best:
                best, last = done[k, t], k
        return best, last
    opens(0)
    for t in range(1, T + 1):
        for k in range(1, steps + 1):
            cost = costs[k - 1]
            s = np.arange(max(0, t - len(cost)), t)
            v = before[k, s] - total[s, k] - cost[t - s - 1]
            i = int(np.argmax(v))
            done[k, t], came[k, t] = v[i] + total[t, k], (s[i], which[k, s[i]])
        rest = done[0, t - 1] + logp[t - 1, 0]
        done[0, t], came[0, t] = rest, (t - 1, 0)
        end, last = opens(t)
        if last and end > rest:             # the repeat is over at row t
            done[0, t], came[0, t] = end, (t, last)
            opens(t)
    out, t, k = [], T, 0
    ends: dict[int, int] = {}
    while t > 0 or k:
        s, last = came[k, t]
        if k:
            ends[k] = t
            if not last:
                out.append((int(s), dict(sorted(ends.items()))))
                ends = {}
        t, k = int(s), int(last)
    return out[::-1]


@dataclass
class LongModel:
    nets: list
    scale: np.ndarray
    usual: np.ndarray
    spread: np.ndarray
    required: set[int]
    rests: bool             # did anybody label moments without work?
    trained_on: list[str] = field(default_factory=list)

    @classmethod
    def train(cls, runs, steps: int, required=None, rounds=300, seed=0, dev="cpu", tries=1,
              tell=lambda share: None):
        """runs: [(features, repeats, alone)]. alone: nothing but these repeats is in the video."""
        normal = [r for _, rs, _ in runs for r in rs if r.kind == "normal"]
        if not normal:
            raise ValueError(say("training needs at least one labelled repeat"))
        needed = set(required or range(1, steps + 1))
        usual, spread = np.zeros(steps), np.full(steps, 1.)
        for k in range(1, steps + 1):
            long = np.log([max(.1, t[k]) for t in (r.step_times() for r in normal) if k in t] or
                          [1.])
            usual[k - 1], spread[k - 1] = long.mean(), max(SPREAD, long.std())
        data = []
        for x, rs, alone in runs:
            z = _pool(x)
            data.append((z - z.mean(0), _labels(rs, len(z), alone)))
        scale = np.concatenate([z for z, _ in data]).std(0) + 1e-3
        ready = [(torch.from_numpy((z / scale).T.copy())[None].to(dev),
                  torch.from_numpy(y)[None].long().to(dev)) for z, y in data]
        turns, nets = max(1, rounds // 5), []
        for n in range(tries):
            torch.manual_seed(seed + n)
            order = np.random.default_rng(seed + n)
            net = Head(len(scale), steps + 1).to(dev)
            adam = torch.optim.Adam(net.parameters(), lr=5e-4, weight_decay=1e-4)
            for i in range(turns):
                tell((n + i / turns) / tries)
                net.train()
                for j in order.permutation(len(ready)):
                    adam.zero_grad()
                    loss(net(ready[j][0]), ready[j][1]).backward()
                    adam.step()
            nets.append(net.eval())
        return cls(nets, scale, usual, spread, needed, any((y == 0).any() for _, y in data))

    @torch.inference_mode()
    def _each(self, x) -> list[np.ndarray]:
        z = _pool(x)
        dev = next(self.nets[0].parameters()).device
        rows = torch.from_numpy(((z - z.mean(0)) / self.scale).T.astype(np.float32).copy())
        out = [F.log_softmax(net(rows[None].to(dev)), 1)[0].T.cpu().double().numpy()
               for net in self.nets]
        if not self.rests:      # nobody showed it a rest. It is where no step is likelier than not
            for lp in out:
                lp[:, 0] = math.log(.5)
        return out

    def _decode(self, logp) -> list[Repeat]:
        return [Repeat(a / RATE, {k: e / RATE for k, e in ends.items()})
                for a, ends in best_order(logp, self.usual, self.spread, self.required)]

    def repeats(self, x) -> list[Repeat]:
        """Every repeat, with a doubt in seconds: how far apart the networks put each edge."""
        if len(x) < 2 * POOL:
            return []
        each = self._each(x)
        found = self._decode(np.mean(each, 0))
        others = [self._decode(lp) for lp in each] if len(each) > 1 else []
        for r in found:
            near = [min(o, key=lambda q: abs(q.start - r.start) + abs(q.end - r.end))
                    for o in others if o]
            for k, t in [(0, r.start), *r.ends.items()]:
                at = [q.start if not k else q.ends.get(k, t) for q in near]
                r.doubt[k] = math.hypot(float(np.std([t, *at])), 1 / RATE / math.sqrt(12))
        return found

    def save(self, path, trained_on):
        self.trained_on = list(trained_on)
        torch.save({"long": [n.state_dict() for n in self.nets],
                    "scale": torch.from_numpy(self.scale), "usual": torch.from_numpy(self.usual),
                    "spread": torch.from_numpy(self.spread), "required": sorted(self.required),
                    "rests": self.rests, "trained_on": self.trained_on}, path)

    @classmethod
    def load(cls, path, dev="cpu"):
        d = torch.load(path, map_location=dev, weights_only=True)
        scale, usual, spread = (d[k].cpu().numpy() for k in ("scale", "usual", "spread"))
        nets = []
        for state in d["long"]:
            net = Head(len(scale), len(usual) + 1).to(dev)
            net.load_state_dict(state)
            nets.append(net.eval())
        return cls(nets, scale, usual, spread, set(d["required"]), d["rests"], d["trained_on"])
