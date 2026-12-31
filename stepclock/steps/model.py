"""The step model: about 200,000 numbers that learn one job from a few labelled repeats."""
import copy
import math
from itertools import count

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .. import HZ
from ..repeats import PAUSE, UNKNOWN, Repeat, from_path, row, segments
from ..words import say
from .decode import edge_moments, transitions, viterbi
from .skips import MARGIN, doubtful

LAYERS = 8          # one row then sees 68 seconds on each side. Each layer more doubles that
SIZES = ((64, 5e-4), (32, 1e-3), (96, 3e-4))    # width and learning speed. The first is the usual


def reach(layers: int) -> int:
    """Rows that one row can see on each side."""
    return 2 ** (layers + 1) - 2


def layers_for(seconds: float) -> int:
    """More layers for long repeats, so that each moment can see a whole repeat to each side."""
    layers = LAYERS
    while reach(layers) / HZ < min(seconds, 1200):
        layers += 1
    return layers


class Layer(nn.Module):
    def __init__(self, d, k):
        super().__init__()
        self.a = nn.Conv1d(d, d, 3, padding=k, dilation=k)
        self.b, self.p = nn.Conv1d(d, d, 1), nn.Dropout(.5)

    def forward(self, x):
        return x + self.p(self.b(F.relu(self.a(x))))


class Head(nn.Module):
    """One stage of MS-TCN. x is [batch, width, time]. Each layer looks twice as far as the last."""
    def __init__(self, width, classes, d=64, layers=LAYERS):
        super().__init__()
        self.width, self.layers = d, layers
        self.net = nn.Sequential(nn.Dropout(.5), nn.Conv1d(width, d, 1),
                                 *[Layer(d, 2 ** k) for k in range(layers)],
                                 nn.Conv1d(d, classes, 1))

    def forward(self, x):
        return self.net(x)


def loss(logit, y, lam=.15):
    """Be right on labelled rows, and do not flicker from one row to the next."""
    lp = F.log_softmax(logit, 1)
    jump = (lp[:, :, 1:] - lp[:, :, :-1].detach()).clamp(-4, 4) ** 2
    return F.nll_loss(lp, y, ignore_index=UNKNOWN) + lam * jump.mean()


def _crop(x, y, far):
    """Only the labelled stretch and what it can see. The rest would cost time and teach nothing."""
    i = np.flatnonzero(np.asarray(y) != UNKNOWN)
    a, b = max(0, i[0] - far), i[-1] + 1 + far
    return x[a:b], y[a:b]


def _worked(y) -> np.ndarray:
    """A pause counts as the step that it interrupts, so that it begins no new repeat."""
    y = np.asarray(y).copy()
    for i in np.flatnonzero(y == PAUSE):
        y[i] = y[i - 1] if i else UNKNOWN
    return y


def _usual_length(paths) -> float:
    """Seconds of a usual repeat, from the first row of the first step to the next first row."""
    out = []
    for y in paths:
        y = _worked(y)
        known = y[y != UNKNOWN]
        starts = np.flatnonzero((known[1:] > 0) & ((known[:-1] <= 0) | (known[1:] < known[:-1])))
        out += list(np.diff(starts))
    return float(np.median(out)) / HZ if out else 0.


def _hold_back(paths):
    """Without repeats for tuning, the last fifth of the labelled rows chooses when to stop.

    Else the training always runs to its end, and with few labels it learns them by heart. Below
    five repeats every label is needed for learning."""
    x, y = max(paths, key=lambda p: (np.asarray(p[1]) != UNKNOWN).sum())
    y = np.asarray(y).copy()
    known = np.flatnonzero(y != UNKNOWN)
    work = _worked(y)
    begins = [i for i in known[1:] if work[i] > 0 and work[i - 1] != UNKNOWN and (
        work[i - 1] <= 0 or work[i] < work[i - 1])]
    if len(begins) < 4:
        return paths, []
    cut = begins[-max(1, len(begins) // 5)]
    kept, held = y.copy(), y.copy()
    kept[cut:], held[:cut] = UNKNOWN, UNKNOWN
    return [*(p for p in paths if p[0] is not x), (x, kept)], [(x, held)]


class StepModel:
    """Some small networks that learned the same labels from different starting numbers.

    One network moves an edge by up to 0.3 seconds when it learns again. Here the mean of all
    decides, and how far they are apart is part of the doubt."""
    def __init__(self, nets, mean, std, trans, required, trained_on=(), pauses=False):
        self.nets = list(nets) if isinstance(nets, list | tuple) else [nets]
        self.mean, self.std, self.trans = mean, std, trans
        self.required, self.trained_on = set(required), list(trained_on)
        self.pauses = pauses        # the last class is then "nobody works", inside a repeat

    @classmethod
    def train(cls, runs, steps: int, required=None, tune=(), rounds=300, seed=0, dev="cpu",
              trained_on=(), augment=False, tries=1, sizes=SIZES[:1], tell=lambda share: None):
        """runs and tune are lists of (features, one label for each row).

        tries: networks that learn the same. sizes: what the repeats for tuning can choose from.
        tell: hears which share of the work is done. If it raises, the learning ends.
        """
        if steps < 2:       # one repeat after the other would look like a single long one
            raise ValueError(say("the step model needs at least two steps. Time this job by "
                                 "matching"))
        labelled = [y for _, y in runs if (np.asarray(y) != UNKNOWN).any()]
        layers = layers_for(_usual_length(labelled))
        runs, tune = ([_crop(x, y, reach(layers)) for x, y in part
                       if (np.asarray(y) != UNKNOWN).any()] for part in (runs, tune))
        if not runs:
            raise ValueError(say("training needs at least one labelled repeat"))
        classes = steps + 1
        if pauses := any((np.asarray(y) == PAUSE).any() for _, y in runs):
            classes += 1
        rows = np.concatenate([x for x, _ in runs]).astype(np.float32)
        mean, std = rows.mean(0), rows.std(0) + 1e-3
        if not tune:
            runs, tune = _hold_back(runs)
        else:
            tune = [(x, np.asarray(y)) for x, y in tune]
        # Without pauses to learn from, a pause for tuning is only a moment that nobody labelled.
        runs, tune = ([(x, np.where(np.asarray(y) == PAUSE, steps + 1 if pauses else UNKNOWN, y))
                       for x, y in part] for part in (runs, tune))
        trans = transitions([y for _, y in runs], classes)
        me = cls([], mean, std, trans, required or range(1, steps + 1), trained_on, pauses)
        ready, check = ([(me._tensor(x, dev), torch.as_tensor(np.array(y))[None].long().to(dev))
                         for x, y in part] for part in (runs, tune))

        few = sizes if check else sizes[:1]
        all_, begun = len(few) + tries - 1, count()

        def one(size, seed):
            before = next(begun)
            torch.manual_seed(seed)
            net = Head(rows.shape[1], classes, size[0], layers).to(dev)
            return _fit(net, size[1], ready, check, rounds, augment,
                        lambda i: tell((before + i / rounds) / all_)), size
        found = [one(size, seed) for size in few]
        (_, best), size = min(found, key=lambda f: f[0][0])
        me.nets = [best, *(one(size, seed + n)[0][1] for n in range(1, tries))]
        return me

    def _tensor(self, x, dev=None):
        x = (np.asarray(x, np.float32) - self.mean) / self.std
        return torch.from_numpy(x.T.copy())[None].to(
            dev or next(self.nets[0].parameters()).device)

    @torch.inference_mode()
    def _each(self, x) -> list[np.ndarray]:
        x = self._tensor(x)
        return [F.log_softmax(net(x), 1)[0].T.cpu().double().numpy() for net in self.nets]

    def logp(self, x) -> np.ndarray:
        """What all networks say together, as log chances of each step at each moment."""
        each = self._each(x)
        together = np.mean(each, 0)
        return together if len(each) == 1 else together - np.log(
            np.exp(together).sum(1, keepdims=True))

    def repeats(self, x) -> list[Repeat]:
        """Every repeat in the video, with a doubt in seconds for each edge."""
        return self._decode(self.logp(x), self._each(x))

    def review(self, x, margin=MARGIN):
        """[(repeat, (step that may have been skipped, how clear that is) or None)]"""
        logp = self.logp(x)
        return [(r, doubtful(logp, self.trans, r, self.required, margin))
                for r in self._decode(logp, self._each(x))]

    def _decode(self, logp, each=()):
        path = viterbi(logp, self.trans)
        found = from_path(self._without_pauses(path), self.required)
        edges = [(r, k, row(t)) for r in found for k, t in [(0, r.start), *r.ends.items()]]
        inside = [(r, k, t) for r, k, t in edges if 0 < t < len(path)]
        places = [(path[t - 1], path[t], t) for _, _, t in inside]
        one = edge_moments(logp, self.trans, places)
        apart = np.std([[at for at, _ in edge_moments(p, self.trans, places)] for p in each], 0
                       ) if len(each) > 1 and places else np.zeros(len(places))
        for (r, k, _), (at, doubt), gap in zip(inside, one, apart):
            r.doubt[k] = math.hypot(doubt, float(gap))
            if k:
                r.ends[k] = at
            else:
                r.start = at
        for r in found if self.pauses else ():
            r.pauses = tuple((a / HZ, b / HZ) for a, b in self._pauses_in(path)
                             if r.start < a / HZ and b / HZ < r.end)
        return found

    def _pauses_in(self, path) -> list[tuple[int, int]]:
        """Rows of the pauses. Below half a second it is a flicker and not a pause."""
        last = len(self.trans) - 1
        return [(a, b) for k, a, b in segments(path) if k == last and b - a >= HZ / 2]

    def _without_pauses(self, path):
        """The step that a pause interrupts goes on in it. After the last step it is a rest."""
        if not self.pauses:
            return path
        last, out = len(self.trans) - 1, path.copy()
        for k, a, b in segments(path):
            if k == last:
                goes_on = b < len(path) and path[b] > 0 and a and path[a - 1] > 0 and (
                    path[b] >= path[a - 1])
                out[a:b] = path[a - 1] if goes_on else 0
        return out

    def save(self, path, trained_on):
        """trained_on names every data set behind these weights, so a licence can be checked."""
        self.trained_on = list(trained_on)
        torch.save({"nets": [n.state_dict() for n in self.nets],
                    "size": [self.nets[0].width, self.nets[0].layers],
                    "mean": torch.from_numpy(self.mean),
                    "std": torch.from_numpy(self.std), "trans": torch.from_numpy(self.trans),
                    "pauses": self.pauses,
                    "required": sorted(self.required), "trained_on": self.trained_on}, path)

    @classmethod
    def load(cls, path, dev="cpu"):
        """Also files of version 0.2 from before 2027, which hold a single network."""
        d = torch.load(path, map_location=dev, weights_only=True)
        width, layers = d.get("size", (64, LAYERS))
        nets = []
        for state in d.get("nets") or [d["net"]]:
            net = Head(len(d["mean"]), len(d["trans"]), width, layers).to(dev)
            net.load_state_dict(state)
            nets.append(net.eval())
        mean, std, trans = (d[k].cpu().numpy() for k in ("mean", "std", "trans"))
        return cls(nets, mean, std, trans, d["required"], d["trained_on"],
                   d.get("pauses", False))


def _fit(net, speed, ready, check, rounds, augment, tell=lambda i: None) -> tuple[float, Head]:
    """Train one network. Returns its loss on the repeats for tuning, and the network."""
    adam = torch.optim.Adam(net.parameters(), lr=speed)
    best, keep = math.inf, None
    for i in range(rounds):
        tell(i)
        net.train()
        for x, y in ready:
            adam.zero_grad()
            if augment:
                # Keep the step targets aligned when changing the speed of a clip.
                size = max(2, round(x.size(-1) * float(torch.empty(1).uniform_(.9, 1.1))))
                x = F.interpolate(x, size=size, mode="linear", align_corners=False)
                x = x + .05 * torch.randn_like(x)
                y = F.interpolate(y[:, None].float(), size=size, mode="nearest")[:, 0].long()
            loss(net(x), y).backward()
            adam.step()
        if check and (i % 10 == 9 or i == rounds - 1):
            net.eval()
            with torch.inference_mode():
                now = float(sum(loss(net(x), y, lam=0) for x, y in check))
            if now < best:
                best, keep = now, copy.deepcopy(net.state_dict())
    if keep:
        net.load_state_dict(keep)
    return best, net.eval()
