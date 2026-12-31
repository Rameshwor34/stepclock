"""The step model: about 200,000 numbers that learn one job from a few labelled repeats."""
import copy

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from ..repeats import UNKNOWN, Repeat, from_path, row
from ..words import say
from .decode import edge_doubt, transitions, viterbi
from .skips import question

REACH = 510         # rows that one row can see on each side: 68 seconds


class Layer(nn.Module):
    def __init__(self, d, k):
        super().__init__()
        self.a = nn.Conv1d(d, d, 3, padding=k, dilation=k)
        self.b, self.p = nn.Conv1d(d, d, 1), nn.Dropout(.5)

    def forward(self, x):
        return x + self.p(self.b(F.relu(self.a(x))))


class Head(nn.Module):
    """One stage of MS-TCN. x is [batch, width, time]. Each layer looks twice as far as the last."""
    def __init__(self, width, classes, d=64, layers=8):
        super().__init__()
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


def _crop(x, y):
    """Only the labelled stretch and what it can see. The rest would cost time and teach nothing."""
    i = np.flatnonzero(np.asarray(y) != UNKNOWN)
    a, b = max(0, i[0] - REACH), i[-1] + 1 + REACH
    return x[a:b], y[a:b]


class StepModel:
    def __init__(self, net, mean, std, trans, required, trained_on=()):
        self.net, self.mean, self.std, self.trans = net, mean, std, trans
        self.required, self.trained_on = set(required), list(trained_on)

    @classmethod
    def train(cls, runs, steps: int, required=None, tune=(), rounds=300, seed=0, dev="cpu",
              trained_on=(), augment=False):
        """runs and tune are lists of (features, one label for each row)."""
        if steps < 2:       # one repeat after the other would look like a single long one
            raise ValueError(say("the step model needs at least two steps. Time this job by "
                                 "matching"))
        runs = [_crop(x, y) for x, y in runs if (np.asarray(y) != UNKNOWN).any()]
        tune = [_crop(x, y) for x, y in tune if (np.asarray(y) != UNKNOWN).any()]
        if not runs:
            raise ValueError(say("training needs at least one labelled repeat"))
        torch.manual_seed(seed)
        rows = np.concatenate([x for x, _ in runs]).astype(np.float32)
        mean, std = rows.mean(0), rows.std(0) + 1e-3
        net = Head(rows.shape[1], steps + 1).to(dev)
        me = cls(net, mean, std, transitions([y for _, y in runs], steps + 1),
                 required or range(1, steps + 1), trained_on)
        adam = torch.optim.Adam(net.parameters(), lr=5e-4)
        ready, check = ([(me._tensor(x), torch.as_tensor(np.asarray(y))[None].long().to(dev))
                         for x, y in part] for part in (runs, tune))
        best, keep = np.inf, None
        for i in range(rounds):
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
        net.eval()
        return me

    def _tensor(self, x):
        x = (np.asarray(x, np.float32) - self.mean) / self.std
        return torch.from_numpy(x.T.copy())[None].to(next(self.net.parameters()).device)

    @torch.inference_mode()
    def logp(self, x) -> np.ndarray:
        return F.log_softmax(self.net(self._tensor(x)), 1)[0].T.double().cpu().numpy()

    def repeats(self, x) -> list[Repeat]:
        """Every repeat in the video, with a doubt in seconds for each edge."""
        return self._decode(self.logp(x))

    def review(self, x):
        logp = self.logp(x)
        return [(r, question(logp, self.trans, r, self.required)) for r in self._decode(logp)]

    def _decode(self, logp):
        path = viterbi(logp, self.trans)
        found = from_path(path, self.required)
        edges = [(r, k, row(t)) for r in found for k, t in [(0, r.start), *r.ends.items()]]
        inside = [(r, k, t) for r, k, t in edges if 0 < t < len(path)]
        doubts = edge_doubt(logp, self.trans, [(path[t - 1], path[t], t) for _, _, t in inside])
        for (r, k, _), d in zip(inside, doubts):
            r.doubt[k] = d
        return found

    def save(self, path, trained_on):
        """trained_on names every data set behind these weights, so a licence can be checked."""
        self.trained_on = list(trained_on)
        torch.save({"net": self.net.state_dict(), "mean": torch.from_numpy(self.mean),
                    "std": torch.from_numpy(self.std), "trans": torch.from_numpy(self.trans),
                    "required": sorted(self.required), "trained_on": self.trained_on}, path)

    @classmethod
    def load(cls, path, dev="cpu"):
        d = torch.load(path, map_location=dev, weights_only=True)
        net = Head(len(d["mean"]), len(d["trans"])).to(dev)
        net.load_state_dict(d["net"])
        mean, std, trans = (d[k].cpu().numpy() for k in ("mean", "std", "trans"))
        return cls(net.eval(), mean, std, trans, d["required"], d["trained_on"])
