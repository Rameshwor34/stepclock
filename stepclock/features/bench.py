"""Is this laptop ready, and how fast is it? Both answers come from a real run."""
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

import torch

from ..words import say
from .extract import CLIP, FPS, HOP, MODELS, SIZE, precision, view_of
from .weights import FROM, KNOWN, address, trusted


def device(wanted=None) -> str:
    """The fastest part of this computer that PyTorch can use: a card from NVIDIA, a chip from
    Apple, a card from Intel, or the processor."""
    if wanted:
        return wanted
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "xpu" if hasattr(torch, "xpu") and torch.xpu.is_available() else "cpu"


def minutes_per_hour(seconds_per_clip: float) -> float:
    return round(seconds_per_clip * 3600 * FPS / HOP / 60, 1)


@torch.inference_mode()
def bench(net, name, batch=8, rounds=10, dev="cuda") -> dict:
    """Time the model alone. Random weights are fine: they cost the same as trained ones."""
    gpu = str(dev).startswith("cuda")
    net = net.eval().to(dev)
    net = net.half() if gpu else net.float()
    side = view_of(name).size if name.split("+")[0] in {*MODELS, "tiny"} else SIZE
    x = torch.randn(batch, 3, CLIP, side, side, device=dev, dtype=torch.half if gpu else None)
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


def protected(folder) -> bool | None:
    """Is the disk of this folder encrypted? None where nobody can say without an administrator.

    Windows shows this in the properties of a disk, so no special rights are needed."""
    if sys.platform != "win32":
        return None
    drive = Path(folder).resolve().drive
    ask = ("(New-Object -ComObject Shell.Application).NameSpace($args[0]).Self."
           "ExtendedProperty('System.Volume.BitLockerProtection')")
    try:
        said = subprocess.run(["powershell", "-NoProfile", "-Command", f"& {{{ask}}} '{drive}'"],
                              capture_output=True, text=True, timeout=20, check=False,
                              stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    # 1, 3 and 5: on, being switched on, on and waiting. 2: off. Everything else: unknown.
    return {"1": True, "3": True, "5": True, "2": False}.get(said)


def doctor(weights, folder=".") -> list[tuple[str, bool, str]]:
    """(name, is it fine, what to know or do) for everything the program needs."""
    v = platform.python_version_tuple()
    gpu = torch.cuda.is_available()
    free = shutil.disk_usage(folder).free / 1e9
    weights = Path(weights)
    name = weights.name.split(".")[0]
    rows = [("python", (int(v[0]), int(v[1])) >= (3, 12), platform.python_version()),
            ("torch", True, torch.__version__)]
    if gpu:
        p = torch.cuda.get_device_properties(0)
        rows.append(("gpu", True, f"{p.name}, {p.total_memory / 1e9:.1f} GB"))
    elif (dev := device()) != "cpu":
        rows.append(("gpu", True, say("{dev}, through PyTorch", dev=dev)))
    else:
        rows.append(("gpu", False, say(
            "torch sees no GPU. A plain 'pip install torch' on Windows gives the CPU version. "
            "Install it with the index address in docs/WINDOWS.md")))
    ff = shutil.which("ffmpeg") and shutil.which("ffprobe")
    rows.append(("ffmpeg", bool(ff), say("found") if ff else
                 say("not found: winget install ffmpeg, then open a new window")))
    rows.append((say("disk"), free > 100,
                 say("{free:.0f} GB free, 100 GB is the comfortable limit", free=free)))
    if (shut := protected(folder)) is not None:
        rows.append((say("disk protection"), shut, say("BitLocker is on") if shut else say(
            "BitLocker is off for this disk. Whoever finds the laptop can see the workers and "
            "their times. Switch it on in the settings of Windows, or ask your IT department")))
    if not weights.exists():
        rows.append((say("weights"), False, say(
            "not there yet, {origin}: {address}", origin=FROM[name], address=address(name))
            if name in FROM else say("not there yet")))
    elif name in KNOWN and not trusted(weights, name):
        rows.append((say("weights"), False,
                     say("the checksum differs from the known one: download again")))
    else:
        rows.append((say("weights"), True, str(weights)))
    return rows
