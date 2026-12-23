"""Draw a made-up video of a block that is slid, lifted, painted, lowered and pushed out.

The true times are known, because we choose them. The whole program can then be tried from video to
Excel sheet without a GPU, without the weights and without filming anybody.
"""
import subprocess
from pathlib import Path

import numpy as np

from .repeats import Repeat
from .sheet import load
from .synthetic import made_up_times

W, H, RATE = 320, 180, 15


def _block(step: int, share: float):
    """Where the block is and how red, a share of the way through a step."""
    x, y, red = {1: (20 + 120 * share, 140, 0), 2: (140, 140 - 90 * share, 0),
                 3: (140, 50, share), 4: (140, 50 + 90 * share, 1),
                 5: (140 + 150 * share, 140, 1)}[step]
    return int(x), int(y), red


def draw(path, repeats=40, seed=0) -> list[Repeat]:
    truth = made_up_times(repeats, 5, seed)
    r = np.random.default_rng([seed, 3])
    room = r.integers(90, 130, (H, W, 1)).repeat(3, 2).astype(np.int16)
    room[160:] -= 40                                                # the bench
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(RATE), "-i", "-", "-c:v", "libx264",
                          "-preset", "veryfast", "-pix_fmt", "yuv420p", str(path)],
                         stdin=subprocess.PIPE)
    assert p.stdin is not None          # noqa: S101, for the type checker: we asked for a pipe
    marks = [(a, b, k) for t in truth for k, a, b in
             zip(t.ends, [t.start, *t.ends.values()], t.ends.values())]
    i = 0
    for f in range(int((truth[-1].end + 1) * RATE)):
        t, pic = f / RATE, room.copy()
        while i < len(marks) - 1 and t >= marks[i][1]:
            i += 1
        a, b, k = marks[i]
        if a <= t < b:
            x, y, red = _block(k, (t - a) / (b - a))
            pic[y - 20:y + 20, x:x + 30] = (60 + 170 * red, 60, 230 - 170 * red)
        pic += r.integers(-8, 9, (H, W, 1), dtype=np.int16)         # a noisy camera
        pic += int(6 * np.sin(t / 7))                               # and slowly changing light
        p.stdin.write(pic.clip(0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg could not write the made-up video")
    return truth


def by_hand(r: Repeat, rng, wobble=.06) -> Repeat:
    """A person is never exact: their edges are off by a few hundredths of a second."""
    return Repeat(r.start + rng.normal(0, wobble),
                  {k: t + rng.normal(0, wobble) for k, t in r.ends.items()}, r.kind)


def demo(root, sheet_path, tell=print) -> str:
    from .app.work import Work
    root = Path(root)
    if (root / "labels").exists():
        raise ValueError(f"{root} holds an earlier demo. Delete that folder or name another one")
    (root / "raw").mkdir(parents=True, exist_ok=True)
    tell("1 of 5  drawing a made-up video of 40 repeats")
    truth = draw(root / "raw" / "made_up.mp4")
    work, sheet = Work(root, encoder="tiny"), load(sheet_path)
    work.store.save_job(sheet)
    tell("2 of 5  adding it and turning it into features")
    v = work.add("raw/made_up.mp4", consent="made up", camera="fixed", factory="none", worker="w1")
    work.make_features(v)
    tell("3 of 5  labelling 35 repeats, some of them twice")
    rng = np.random.default_rng(9)
    for i, t in enumerate(truth):
        split = "learn" if i < 10 else "tune" if i < 15 else "exam" if i >= 20 else None
        if split:
            work.store.add_repeat(v, sheet.job, by_hand(t, rng), split=split, who="demo")
        if i >= 30:
            work.store.add_repeat(v, sheet.job, by_hand(t, rng), split=split, who="demo", round=2)
    tell("4 of 5  the exam")
    text = work.exam(sheet.job)
    tell("5 of 5  timing the rest of the video and writing the sheet")
    work.learn(sheet.job)
    for id_, r in work.store.repeats(v, sheet.job, source="model"):
        if r.kind == "normal":
            work.store.review(id_, approved=1)
    out = work.runs / "made_up_box.xlsx"
    work.workbook(sheet.job).save(out)
    tell(f"\n{text}\nThe sheet: {out}\nOpen it all in the browser: stepclock app --data {root}")
    return text
