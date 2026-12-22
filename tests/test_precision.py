"""The real model works out positions in full precision, also when its weights are in half."""
import numpy as np
import pytest
import torch

from stepclock.features import extract
from stepclock.features.bench import bench
from stepclock.features.extract import CLIP, SIZE, features


class Mixed(torch.nn.Module):
    """One attention layer that turns q and k with full-precision positions, as V-JEPA 2.1 does."""
    def __init__(self):
        super().__init__()
        self.qkv = torch.nn.Linear(3, 12)

    def forward(self, x):                                       # [B, 3, 16, S, S]
        z = torch.nn.functional.adaptive_avg_pool3d(x, (CLIP // 2, 2, 2)).flatten(2).mT
        q, k, v = self.qkv(z).chunk(3, -1)
        turn = torch.arange(z.shape[1], device=x.device, dtype=torch.float32)[:, None].cos()
        return torch.nn.functional.scaled_dot_product_attention(q * turn, k * turn, v)


def test_half_precision_gives_the_same_rows_as_full(monkeypatch):
    pics = [np.full((SIZE, SIZE, 3), 2 * k, np.uint8) for k in range(48)]
    monkeypatch.setattr(extract, "frames", lambda *a, **k: iter(pics))
    torch.manual_seed(0)
    net = Mixed().eval()
    full = features(net, "any", batch=2)
    half = features(net.half(), "any", batch=2)
    assert half.shape == full.shape == (24, 4)
    assert np.abs(half - full).max() < .02


@pytest.mark.skipif(not torch.cuda.is_available(), reason="needs a graphics card")
def test_bench_runs_such_a_model_on_the_gpu():
    r = bench(Mixed(), "mixed", batch=2, rounds=2)
    assert r["seconds_per_clip"] > 0 and r["peak_gb"] is not None
