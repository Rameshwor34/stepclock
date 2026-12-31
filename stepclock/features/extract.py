"""Run a frozen video model once and save one file of numbers for each video.

One row covers 2 frames, so there are 7.5 rows a second. The model looks at windows of 16 frames.
Windows overlap by half and only the middle rows of each are kept, because a row at the rim of a
window sees nothing on one side.
"""
import json
import math
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from functools import partial
from itertools import chain
from pathlib import Path

import numpy as np
import torch

from .. import FPS, HZ
from ..ingest import cut, program
from ..ingest.probe import begins, probe
from ..words import say
from .weights import address, base, identity, read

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
VERSION = 1         # goes up when the same weights and the same video would give other numbers


@dataclass(frozen=True)
class View:
    """How a picture reaches the model. Which one is best has to be measured on labelled clips:
    `python scripts/views.py`. Until then the usual one stays the default."""
    size: int = SIZE        # points on each side. The files were trained with 384
    fit: bool = False       # keep the shape and fill the rest with grey, instead of squeezing
    areas: int = 1          # areas on each side whose averages are kept apart


VIEW = View()
VIEWS: dict[str, dict] = {"fit": {"fit": True}, "areas": {"areas": 2}, "384": {"size": 384}}


def view_of(name: str) -> View:
    """vitl is the usual view. vitl+fit, vitl+areas and vitl+384 differ in one thing each, and
    vitl+fit+areas in two."""
    first, *more = name.split("+")
    if first not in {*MODELS, "tiny"} or not set(more) <= set(VIEWS) or len(more) > len(set(more)):
        raise ValueError(say("there is no video model called {name}", name=name))
    return View(**{k: v for m in more for k, v in VIEWS[m].items()})


def width(name: str) -> int:
    """Numbers in one row of the features."""
    row = Tiny.WIDTH if base(name) == "tiny" else MODELS[base(name)][2]
    return row if base(name) == "tiny" else row * view_of(name).areas ** 2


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
    name = base(name)
    if name == "tiny":
        return Tiny()
    # skip_validation: torch only accepts a commit while it is the newest of a branch. Without
    # this, the loader would stop working on the day the authors push something new.
    net, _ = torch.hub.load(HUB, MODELS[name][0], pretrained=False, trust_repo=True,
                            skip_validation=True)
    return net


def encoder(name: str, weights=None, dev="cuda"):
    """The model with its trained weights, ready to use."""
    view_of(name)                       # refuses a name that does not exist
    if base(name) == "tiny":
        return Tiny().eval().to(dev)
    if weights is None or not Path(weights).exists():
        raise FileNotFoundError(say("no weights at {weights}. Get them from {address}",
                                    weights=weights, address=address(name)))
    net = network(name)
    net.load_state_dict(read(weights, name))
    net = net.eval().to(dev)
    net.made_from = identity(weights)
    return net.half() if str(dev).startswith("cuda") else net.float()


def precision(net):
    """Use this around every run of a model. The official code turns q and k with positions in
    full precision, and attention refuses a mix of full and half. With autocast, torch makes
    them equal. It does nothing for a model in full precision.
    """
    w = next(net.parameters())
    return torch.autocast(w.device.type, dtype=torch.half, enabled=w.dtype == torch.half)


def frames(path, start=0.0, seconds=None, view=VIEW):
    """Pictures at a constant 15 a second, taken from the time stamps and not by counting.

    `start` counts from the first picture. A millisecond less, so that rounding never skips one.
    """
    late = begins(path)
    if late:
        start += late - .001
    s = view.size
    scale = (f"scale={s}:{s}:force_original_aspect_ratio=decrease,"
             f"pad={s}:{s}:(ow-iw)/2:(oh-ih)/2:gray,setsar=1" if view.fit else f"scale={s}:{s}")
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.6f}", "-i", str(path), "-map", "0:v:0", "-vf",
           f"fps={FPS}:start_time=0,{scale}", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    if seconds is not None:
        cmd += ["-frames:v", str(round(seconds * FPS))]
    # Warnings go to a file. A pipe that nobody reads fills up, and then ffmpeg stands still.
    log = tempfile.TemporaryFile()      # noqa: SIM115, it is closed below in every case
    p = subprocess.Popen([*cmd, "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=log)
    assert p.stdout is not None         # noqa: S101, for the type checker: we asked for a pipe
    done, watch = False, program.Watch(p)
    try:
        size = s * s * 3
        while len(b := watch.read(p.stdout, size)) == size:
            yield np.frombuffer(b, np.uint8).reshape(s, s, 3)
        done = True
    finally:
        watch.end()
        if not done:                    # the reader stopped early, so ffmpeg may stop too
            p.kill()
        p.stdout.close()
        failed = p.wait() and done
        log.seek(0)
        said = program.last_line(log.read())
        log.close()
    if watch.stopped:
        raise ValueError(say("{program} did not finish with {name}, so it was stopped. The file "
                             "may be damaged. Copy it again", program="ffmpeg",
                             name=Path(path).name))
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


def _rows(z, areas: int):
    """[windows, tokens, width] to [windows, 8 moments, width]. With areas, the averages of each
    part of the picture stand side by side, so that the place is not lost."""
    z = z.unflatten(1, (CLIP // 2, -1))
    side = math.isqrt(z.shape[2])
    if areas == 1 or side < areas or side * side != z.shape[2]:
        return z.mean(2)
    b, t = z.shape[:2]
    z = z.reshape(b * t, side, side, -1).permute(0, 3, 1, 2)
    return torch.nn.functional.adaptive_avg_pool2d(z, areas).flatten(1).unflatten(0, (b, t))


def _no_room(e: Exception) -> bool:
    return isinstance(e, torch.OutOfMemoryError) or "out of memory" in str(e).lower()


def _as_many_as_fit(net, one, xs, batch) -> list[np.ndarray]:
    """Half as many windows at a time whenever the memory of the card is too small. The number
    that worked stays with the model, so that this happens once."""
    out, i = [], 0
    while i < len(xs):
        many = min(getattr(net, "fits", batch), batch)
        try:
            out.append(one(xs[i:i + many]))
        except RuntimeError as e:
            if many == 1 or not _no_room(e):
                raise
            net.fits = many // 2
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            continue
        i += many
    return out


@torch.inference_mode()
def features(net, path, start=0.0, seconds=None, batch=8, view=VIEW,
             done=lambda seconds: None) -> np.ndarray:
    """One row for every 2 frames of this part of the video. done hears how far it is."""
    w = next(net.parameters())
    m, s = (torch.tensor(v, device=w.device).view(1, 3, 1, 1, 1) for v in (MEAN, STD))
    limit = None if seconds is None else round(seconds * FPS)
    if start > 0:       # begin one second early, so that the first rows see what came before
        stream = frames(path, start - 1, None if limit is None else 1 + seconds + 1, view)
        for _ in range(FPS - LEAD):
            next(stream)
    else:
        stream = frames(path, 0, None if limit is None else seconds + 1, view)
        first = next(stream, None)
        if first is None:
            raise RuntimeError(say("no pictures in {path}", path=path))
        stream = chain([first] * (LEAD + 1), stream)

    out: list[np.ndarray] = []
    xs: list[np.ndarray] = []
    keep: list[int] = []

    def one(some):
        x = torch.from_numpy(np.stack(some)).to(w.device).permute(0, 4, 1, 2, 3).float() / 255
        with precision(net):
            z = net(((x - m) / s).to(w.dtype))
        return _rows(z, view.areas)[:, LEAD // 2:LEAD // 2 + HOP // 2].float().cpu().numpy()

    def run():
        z = np.concatenate(_as_many_as_fit(net, one, xs, batch))
        for row, n in zip(z, keep):
            out.append(row[:n].astype(np.float16))
        xs.clear()
        keep.clear()
        done(sum(map(len, out)) / HZ)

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


def about_file(file) -> Path:
    return Path(file).with_suffix(".json")


def made_with(file) -> tuple | None:
    """(checksum of the weights, version of this code), or None for a file from before 2027."""
    if not about_file(file).exists():
        return None
    about = json.loads(about_file(file).read_text("utf-8"))
    return about["weights"], about["version"]


def extract_video(net, name, path, folder, batch=8, tell=lambda text: None, stem=None,
                  pace=lambda done, total, spent: None) -> Path:
    """Features of one whole video. Finished parts are kept, so a crash costs one part.

    pace hears (seconds of video that are done, all of them, seconds of work since the start).
    """
    path, folder = Path(path), Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = stem or path.stem
    out = folder / f"{stem}.{name}.npy"
    if out.exists():
        return out
    seconds = probe(path).seconds
    todo = cut.parts(seconds)
    files = [folder / f"{stem}.{name}.part{i:03d}.npy" for i in range(len(todo))]
    ends = [start + (long or seconds - start) for start, long in todo]
    left = sum(e - p[0] for e, p, f in zip(ends, todo, files) if not f.exists())
    new, since = 0., time.monotonic()

    def far(before, now):
        pace(before + now, left, time.monotonic() - since)
    for i, ((start, long), file) in enumerate(zip(todo, files)):
        if not file.exists():
            _save(file, features(net, path, start, long, batch, view_of(name), partial(far, new)))
            new += ends[i] - start
        tell(f"{path.name}: part {i + 1} of {len(todo)}")
    whole = np.concatenate([np.load(f) for f in files])
    if len(whole) < seconds * HZ - max(2, .01 * seconds * HZ):
        for f in files:                 # another try would come to the same end
            f.unlink()
        raise ValueError(say("{name} is damaged: only the first {there:.0f} of {seconds:.0f} "
                             "seconds can be read",
                             name=path.name, there=len(whole) / HZ, seconds=seconds))
    tmp = about_file(out).with_suffix(".about.tmp")
    tmp.write_text(json.dumps({"model": name, "weights": getattr(net, "made_from", "none"),
                               "version": VERSION}), "utf-8")
    os.replace(tmp, about_file(out))
    _save(out, whole)
    for f in files:
        f.unlink()
    return out
