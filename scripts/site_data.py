"""Make the numbers that the website shows, so that nobody types them by hand.

It draws the made-up video of `stepclock demo`, labels three repeats and lets matching find the
rest. The label curve is read from the plot in docs/. Needs numpy and ffmpeg, but no graphics card
and no torch: `tiny` is written out here once more, because its class lives next to the real models.

Run `python scripts/site_data.py` after a change in the demo, matching or the plot.
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from stepclock import FPS
from stepclock.app.export import step_statistics
from stepclock.demo import by_hand, draw
from stepclock.metrics.edges import score
from stepclock.sheet import load
from stepclock.steps.dtw import Warp

ROOT = Path(__file__).parent.parent
OUT = ROOT / "docs" / "assets" / "data.js"
LABELS = 3
MEAN, STD = np.array((.485, .456, .406)), np.array((.229, .224, .225))


def tiny(path) -> np.ndarray:
    """The colours on an 8 x 8 grid and how much they move, one row for every two pictures."""
    side = 256
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-vf",
                          f"fps={FPS}:start_time=0,scale={side}:{side}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    small = []
    while len(b := p.stdout.read(side * side * 3)) == side * side * 3:
        cells = np.frombuffer(b, np.uint8).reshape(8, side // 8, 8, side // 8, 3).mean((1, 3))
        small.append(((cells / 255 - MEAN) / STD).transpose(2, 0, 1).reshape(3, 64))
    if p.wait():
        raise RuntimeError("ffmpeg could not read the made-up video")
    small = np.stack(small)
    move = np.abs(np.diff(small, axis=0, prepend=small[:1])).mean(1)
    rows = np.concatenate([small.reshape(len(small), -1), move * 4], 1)
    half = len(rows) // 2
    return rows[:2 * half].reshape(half, 2, -1).mean(1)


def label_curve(text) -> dict:
    """Mean error in seconds at 1, 3, 5 and 10 labels, from the circles of the plot."""
    out = {}
    for part in text.split("<g transform")[1:]:
        name = re.search(r'font-weight="bold">([^<]+)', part)[1]
        out[name] = [round((145 - float(y)) / 240, 3)
                     for y in re.findall(r'<circle cx="[\d.]+" cy="([\d.]+)"', part)]
    return out


def flat(r) -> list[float]:
    return [round(t, 2) for t in (r.start, *(r.ends[k] for k in sorted(r.ends)))]


def study() -> dict:
    sheet = load(ROOT / "configs" / "jobs" / "made_up_box.yaml")
    with tempfile.TemporaryDirectory() as folder:
        video = Path(folder) / "made_up.mp4"
        truth = draw(video)
        x = tiny(video)
    rng = np.random.default_rng(9)
    labels = [by_hand(t, rng) for t in truth[:LABELS]]
    found = {}
    for n in (1, LABELS):
        guess = Warp.train([(x, labels[:n])]).repeats(x)
        found[n] = [r for r in guess if r.start > labels[n - 1].end - 2]
    scores = {n: score(found[n], truth[n:]) for n in found}
    every = labels + found[LABELS]
    return {
        "steps": [{"name": s.name, "ends": s.ends} for s in sheet.steps],
        "truth": [flat(t) for t in truth],
        "labels": [flat(r) for r in labels],
        "found": {n: [flat(r) for r in rs] for n, rs in found.items()},
        "scores": {n: {"found": s["found"], "of": s["of"], "false": s["false"],
                       "edge": round(s["edge_median"], 3),
                       "bias": [round(v, 2) + 0. for v in s["bias"].values()]}
                   for n, s in scores.items()},
        "sheet": [{k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()}
                  for row in step_statistics(sheet, every)],
        "curve": label_curve((ROOT / "docs" / "label-curve.svg").read_text(encoding="utf-8")),
    }


if __name__ == "__main__":
    data = study()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    lines = ",\n".join(f'  "{k}": {json.dumps(v)}' for k, v in data.items())
    text = f"// Made by scripts/site_data.py. Do not edit.\nconst STUDY = {{\n{lines}\n}};\n"
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps(data["scores"], indent=1), OUT)
