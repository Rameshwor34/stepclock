"""Cross-job experiments. Fit only on learning jobs, then freeze both networks."""
from dataclasses import dataclass

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .. import HZ
from ..repeats import Repeat, row
from .dtw import dtw_edges, find
from .period import period

RADIUS = int(HZ)  # 15 candidate positions, about two seconds


def discover(x, seconds=None):
    """Unlabelled windows. Their phase is arbitrary until someone labels a start."""
    if seconds is None:
        seconds = period(x)
    if seconds is None:
        return []
    z = np.asarray(x, np.float32)
    z = z - z.mean(0)
    n = row(seconds)
    return find(z[n:2 * n], z)


def _pairs(x, limit=16):
    """Line up adjacent matches. Resample to bound the cost per training pair."""
    windows = discover(x)
    for i in np.linspace(1, len(windows) - 1, min(limit, max(0, len(windows) - 1)), dtype=int):
        a, b = windows[i - 1]
        c, d = windows[i]
        first, second = x[a:b], x[c:d]
        idx = np.linspace(0, len(first) - 1, 48, dtype=int)
        yield np.stack([first[idx], second[dtw_edges(first, idx, second)]])


def _changes(x):
    """Size of the change across each boundary at several time scales."""
    z = np.asarray(x, np.float32)
    cumulative = np.vstack([np.zeros(z.shape[1]), np.cumsum(z, axis=0, dtype=float)])
    t = np.arange(1, len(z))
    columns = []
    for length in (1, 2, 4, 7):
        a, b = np.maximum(0, t - length), np.minimum(len(z), t + length)
        left = (cumulative[t] - cumulative[a]) / (t - a)[:, None]
        right = (cumulative[b] - cumulative[t]) / (b - t)[:, None]
        columns.append(np.linalg.norm(right - left, axis=1))
    out = np.stack(columns, axis=1)
    return np.vstack([np.zeros(4), out / (out.mean(0) + 1e-6)]).astype(np.float32)


def _examples(x, labels, rng):
    changes = _changes(x)
    for r in labels:
        if r.kind != "normal":
            continue
        for k, seconds in r.ends.items():
            if k == max(r.ends):
                continue
            target = row(seconds)
            for jitter in rng.integers(-4, 5, 3):
                start = target + jitter - RADIUS
                if start > 0 and start + 2 * RADIUS < len(x):
                    yield changes[start:start + 2 * RADIUS + 1], target - start


def _fit(net, data, objective, rounds, dev):
    net.to(dev).train()
    opt = torch.optim.Adam(net.parameters(), lr=.003)
    for _ in range(rounds):
        order = torch.randint(len(data[0]), (min(32, len(data[0])),))
        opt.zero_grad()
        objective(net, *(v[order].to(dev) for v in data)).backward()
        opt.step()
    return net.eval().requires_grad_(False)


def _alignment(net, pairs):
    # Each row should prefer the aligned moment to other moments in the second repeat.
    embedded = net(pairs.transpose(-1, -2).flatten(0, 1))
    a, b = F.normalize(embedded, dim=1).unflatten(0, (-1, 2)).unbind(1)
    logits = a.transpose(1, 2) @ b / .1
    target = torch.arange(logits.size(1), device=a.device).expand(len(a), -1)
    return F.cross_entropy(logits.transpose(1, 2), target)


@dataclass
class Transfer:
    lower: nn.Module
    detector: nn.Module

    @classmethod
    def train(cls, jobs, rounds=100, dev="cpu", seed=0):
        """jobs contains (features, approved repeats) from learning factories only."""
        torch.manual_seed(seed)
        rng = np.random.default_rng(seed)
        pairs, examples = [], []
        for x, labels in jobs:
            z = np.asarray(x, np.float32)
            z = (z - z.mean(0)) / (z.std(0) + .001)
            pairs.extend(_pairs(z))
            examples.extend(_examples(x, labels, rng))
        if not pairs or not examples:
            raise ValueError("shared training needs recurring windows and labelled internal edges")
        batch = torch.from_numpy(np.stack(pairs))
        lower = nn.Sequential(nn.Conv1d(batch.size(-1), 64, 3, padding=1), nn.ReLU(),
                              nn.Conv1d(64, 32, 3, padding=1))
        detector = nn.Sequential(nn.Linear(4, 16), nn.ReLU(), nn.Linear(16, 1))
        windows, targets = zip(*examples)
        data = (torch.from_numpy(np.stack(windows)), torch.tensor(targets, dtype=torch.long))
        _fit(lower, (batch,), _alignment, rounds, dev)
        _fit(detector, data, lambda net, w, t: F.cross_entropy(net(w).squeeze(-1), t), rounds, dev)
        return cls(lower, detector)

    @torch.inference_mode()
    def transform(self, x):
        z = np.asarray(x, np.float32)
        z = (z - z.mean(0)) / (z.std(0) + .001)
        inputs = torch.from_numpy(z.T[None]).to(next(self.lower.parameters()).device)
        return self.lower(inputs)[0].T.cpu().numpy()

    @torch.inference_mode()
    def refine(self, x, guesses):
        changes = torch.from_numpy(_changes(x)).to(next(self.detector.parameters()).device)
        scores = self.detector(changes).squeeze(-1).cpu().numpy()
        out = []
        for r in guesses:
            copy = Repeat(r.start, dict(r.ends), r.kind, dict(r.doubt))
            previous = r.start
            keys = sorted(r.ends)
            for k, following in zip(keys, keys[1:]):
                t = row(r.ends[k])
                low = max(1, t - RADIUS, int(previous * HZ) + 1)
                high = min(len(x), t + RADIUS + 1, int(np.ceil(r.ends[following] * HZ)))
                if low < high:
                    indices = np.arange(low, high)
                    logits = scores[indices] - .5 * ((indices - t) / 4) ** 2
                    weights = np.exp(logits - logits.max())
                    weights /= weights.sum()
                    copy.ends[k] = float(indices[weights.argmax()] / HZ)
                    variance = weights @ (indices - weights @ indices) ** 2
                    copy.doubt[k] = float(np.sqrt(variance) / HZ)
                previous = copy.ends[k]
            out.append(copy)
        return out
