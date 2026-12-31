"""Run a frozen video model once and save one file of numbers for each video.

One row covers 2 frames, so there are 7.5 rows a second. The model looks at windows of 16 frames.
Windows overlap by half and only the middle rows of each are kept, because a row at the rim of a
window sees nothing on one side.
"""
import os
import subprocess
import tempfile
from itertools import chain
from pathlib import Path

import numpy as np
import torch

from .. import FPS, HZ
from ..ingest import cut
from ..ingest.probe import begins, probe
from ..words import say
from .weights import address, read

# The official code, at one fixed commit, so an update there cannot change your numbers.
HUB = "facebookresearch/vjepa2:204698b45b3712590f06245fbfba32d3be539812"
URL = "https://dl.fbaipublicfiles.com/vjepa2/"
HUGGING = ("https://huggingface.co/facebook/vjepa2-vitl-fpc64-256/resolve/"
           "b3c1679b7c34d3255ef3547f27c7b226aefab26f/")
# Short name: (hub name, weight file, width of a row). vitl2 is the older V-JEPA 2. Meta offers its
# file under the MIT licence, and says nothing about the terms of the 2.1 files.
MODELS = {
    "vitb": ("vjepa2_1_vit_base_384", "vjepa2_1_vitb_dist_vitG_384.pt", 768),
    "vitl": ("vjepa2_1_vit_large_384", "vjepa2_1_vitl_dist_vitG_384.pt", 1024),
    "vitl2": ("vjepa2_vit_large", HUGGING + "model.safetensors", 1024),
}
SIZE, CLIP, HOP, LEAD = 256, 16, 8, 4
MEAN, STD = (.485, .456, .406), (.229, .224, .225)


class Tiny(torch.nn.Module):
    """A stand-in without any learning: the colours on an 8 x 8 grid, and how much they move.

    It lets you run the whole program before the real weights are downloaded. It also is an
    honest weak opponent: a real model has to beat it.
    """
    WIDTH = 256

    def __init__(self):
        super().__init__()
        self.w = torch.nn.Parameter(torch.zeros(1), requires_grad=False)

    def forward(self, x):                                       # [B, 3, 16, S, S]
        b, c, t = x.shape[:3]
        small = torch.nn.functional.adaptive_avg_pool2d(x.transpose(1, 2).flatten(0, 1).float(), 8)
        small = small.view(b, t, c, 64)
        move = (small[:, 1:] - small[:, :-1]).abs().mean(2)     # [B, 15, 64]
        move = torch.cat([move[:, :1], move], 1)
        rows = torch.cat([small.flatten(2), move * 4], 2)       # [B, 16, 256]
        return rows.unflatten(1, (t // 2, 2)).mean(2)


def network(name: str):
    """The model with random weights. Enough to measure speed and memory."""
    if name == "tiny":
        return Tiny()
    # skip_validation: torch only accepts a commit while it is the newest of a branch. Without
    # this, the loader would stop working on the day the authors push something new.
    net, _ = torch.hub.load(HUB, MODELS[name][0], pretrained=False, trust_repo=True,
                            skip_validation=True)
    return net


def encoder(name: str, weights=None, dev="cuda"):
    """The model with its trained weights, ready to use."""
    if name == "tiny":
        return Tiny().eval().to(dev)
    if weights is None or not Path(weights).exists():
        raise FileNotFoundError(say("no weights at {weights}. Get them from {address}",
                                    weights=weights, address=address(name)))
    net = network(name)
    net.load_state_dict(read(weights, name))
    net = net.eval().to(dev)
    return net.half() if str(dev).startswith("cuda") else net.float()


def precision(net):
    """Use this around every run of a model. The official code turns q and k with positions in
    full precision, and attention refuses a mix of full and half. With autocast, torch makes
    them equal. It does nothing for a model in full precision.
    """
    w = next(net.parameters())
    return torch.autocast(w.device.type, dtype=torch.half, enabled=w.dtype == torch.half)


def frames(path, start=0.0, seconds=None):
    """Pictures at a constant 15 a second, taken from the time stamps and not by counting.

    `start` counts from the first picture. A millisecond less, so that rounding never skips one.
    """
    late = begins(path)
    if late:
        start += late - .001
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.6f}", "-i", str(path), "-map", "0:v:0", "-vf",
           f"fps={FPS}:start_time=0,scale={SIZE}:{SIZE}", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    if seconds is not None:
        cmd += ["-frames:v", str(round(seconds * FPS))]
    # Warnings go to a file. A pipe that nobody reads fills up, and then ffmpeg stands still.
    log = tempfile.TemporaryFile()      # noqa: SIM115, it is closed below in every case
    p = subprocess.Popen([*cmd, "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=log)
    assert p.stdout is not None         # noqa: S101, for the type checker: we asked for a pipe
    done = False
    try:
        size = SIZE * SIZE * 3
        while len(b := p.stdout.read(size)) == size:
            yield np.frombuffer(b, np.uint8).reshape(SIZE, SIZE, 3)
        done = True
    finally:
        if not done:                    # the reader stopped early, so ffmpeg may stop too
            p.kill()
        p.stdout.close()
        failed = p.wait() and done
        log.seek(0)
        said = log.read(300).decode(errors="replace").strip()
        log.close()
    if failed:
        raise RuntimeError(say("ffmpeg failed on {path}: {said}", path=path, said=said))


def _windows(stream, limit):
    """Yield (window, rows it answers for). Only 16 pictures are held in memory at a time.

    The stream starts LEAD frames before the part. `limit` is the length of the part in frames.
    """
    hold, got, i, last = [], -LEAD, 0, None
    for f in stream:
        hold.append(f)
        last, got = f, got + 1
        if len(hold) == CLIP and (limit is None or i * HOP < limit):
            left = HOP // 2 if limit is None else limit // 2 - i * HOP // 2
            yield np.stack(hold), min(HOP // 2, left)
            hold, i = hold[HOP:], i + 1
    rows = (got if limit is None else min(got, limit)) // 2
    while last is not None and i * HOP // 2 < rows:         # the end: repeat the last picture
        hold += [last] * (CLIP - len(hold))
        yield np.stack(hold), min(HOP // 2, rows - i * HOP // 2)
        hold, i = hold[HOP:], i + 1


@torch.inference_mode()
def features(net, path, start=0.0, seconds=None, batch=8) -> np.ndarray:
    """One row for every 2 frames of this part of the video."""
    w = next(net.parameters())
    m, s = (torch.tensor(v, device=w.device).view(1, 3, 1, 1, 1) for v in (MEAN, STD))
    limit = None if seconds is None else round(seconds * FPS)
    if start > 0:       # begin one second early, so that the first rows see what came before
        stream = frames(path, start - 1, None if limit is None else 1 + seconds + 1)
        for _ in range(FPS - LEAD):
            next(stream)
    else:
        stream = frames(path, 0, None if limit is None else seconds + 1)
        first = next(stream, None)
        if first is None:
            raise RuntimeError(say("no pictures in {path}", path=path))
        stream = chain([first] * (LEAD + 1), stream)

    out: list[np.ndarray] = []
    xs: list[np.ndarray] = []
    keep: list[int] = []

    def run():
        x = torch.from_numpy(np.stack(xs)).to(w.device).permute(0, 4, 1, 2, 3).float() / 255
        with precision(net):
            z = net(((x - m) / s).to(w.dtype))
        z = z.unflatten(1, (CLIP // 2, -1)).mean(2)
        for row, n in zip(z[:, LEAD // 2:LEAD // 2 + HOP // 2].float().cpu().numpy(), keep):
            out.append(row[:n].astype(np.float16))
        xs.clear()
        keep.clear()

    for x, n in _windows(stream, limit):
        xs.append(x)
        keep.append(n)
        if len(xs) == batch:
            run()
    if xs:
        run()
    return np.concatenate(out)


def _save(path: Path, a):
    """Write next to the target first. A crash then never leaves half a file with a good name."""
    tmp = path.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        np.save(f, a)
    os.replace(tmp, path)


def extract_video(net, name, path, folder, batch=8, tell=lambda text: None, stem=None) -> Path:
    """Features of one whole video. Finished parts are kept, so a crash costs one part."""
    path, folder = Path(path), Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = stem or path.stem
    out = folder / f"{stem}.{name}.npy"
    if out.exists():
        return out
    seconds = probe(path).seconds
    todo = cut.parts(seconds)
    files = [folder / f"{stem}.{name}.part{i:03d}.npy" for i in range(len(todo))]
    for i, ((start, long), file) in enumerate(zip(todo, files)):
        if not file.exists():
            _save(file, features(net, path, start, long, batch))
        tell(f"{path.name}: part {i + 1} of {len(todo)}")
    whole = np.concatenate([np.load(f) for f in files])
    if len(whole) < seconds * HZ - max(2, .01 * seconds * HZ):
        raise ValueError(say("{name} is damaged: only the first {there:.0f} of {seconds:.0f} "
                             "seconds can be read",
                             name=path.name, there=len(whole) / HZ, seconds=seconds))
    _save(out, whole)
    for f in files:
        f.unlink()
    return out
