"""Is this laptop ready, and how fast is it? Both answers come from a real run."""
import platform
import shutil
import time
from pathlib import Path

import torch

from ..ingest.probe import fingerprint
from .extract import CLIP, FPS, HOP, MODELS, SIZE, URL, precision

# The checksum that another open project lists for the ViT-L file. Meta publishes none.
KNOWN = {"vitl": "7ea9b7cb4a75d10644a8a8d42cff9e177b10dca8f02173f0eaf2b0bed82838c6"}


def minutes_per_hour(seconds_per_clip: float) -> float:
    return round(seconds_per_clip * 3600 * FPS / HOP / 60, 1)


@torch.inference_mode()
def bench(net, name, batch=8, rounds=10, dev="cuda") -> dict:
    """Time the model alone. Random weights are fine: they cost the same as trained ones."""
    gpu = str(dev).startswith("cuda")
    net = net.eval().to(dev)
    net = net.half() if gpu else net.float()
    x = torch.randn(batch, 3, CLIP, SIZE, SIZE, device=dev, dtype=torch.half if gpu else None)
    if gpu:
        torch.cuda.reset_peak_memory_stats()

    def go(n):
        with precision(net):
            for _ in range(n):
                net(x)
        if gpu:
            torch.cuda.synchronize()        # the GPU works in the background: wait for it
    go(2)                                   # warm up, not counted
    t = time.perf_counter()
    go(rounds)
    each = (time.perf_counter() - t) / rounds / batch
    return {"model": name, "batch": batch, "device": str(dev), "seconds_per_clip": round(each, 5),
            "minutes_per_hour_of_video": minutes_per_hour(round(each, 5)),
            "peak_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2) if gpu else None}


def doctor(weights, folder=".") -> list[tuple[str, bool, str]]:
    """(name, is it fine, what to know or do) for everything the program needs."""
    v = platform.python_version_tuple()
    gpu = torch.cuda.is_available()
    free = shutil.disk_usage(folder).free / 1e9
    weights = Path(weights)
    rows = [("python", (int(v[0]), int(v[1])) >= (3, 12), platform.python_version()),
            ("torch", True, torch.__version__)]
    if gpu:
        p = torch.cuda.get_device_properties(0)
        rows.append(("gpu", True, f"{p.name}, {p.total_memory / 1e9:.1f} GB"))
    else:
        rows.append(("gpu", False, "torch sees no GPU. A plain 'pip install torch' on Windows "
                     "gives the CPU version. Install it with the index address in docs/WINDOWS.md"))
    ff = shutil.which("ffmpeg") and shutil.which("ffprobe")
    rows.append(("ffmpeg", bool(ff), "found" if ff else
                 "not found: winget install ffmpeg, then open a new window"))
    rows.append(("disk", free > 100, f"{free:.0f} GB free, 100 GB is the comfortable limit"))
    if not weights.exists():
        rows.append(("weights", False, f"not there yet, download {URL}{MODELS['vitl'][1]}"))
    elif weights.name == "vitl.pt" and fingerprint(weights) != KNOWN["vitl"]:
        rows.append(("weights", False, "the checksum differs from the known one: download again"))
    else:
        rows.append(("weights", True, str(weights)))
    return rows
