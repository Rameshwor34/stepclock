"""The first test on real people, with labels that other people made. One command, best at night.

    python scripts/public_labels.py night                 fetch, make features, test, compare
    python scripts/public_labels.py night --most 6        a try with the first six people

A video data set of the assembly of a wooden box, by Jiayun Zhang, Petr Byvshev and Yu Xiao,
under CC BY 4.0: https://zenodo.org/records/4047982. 17 people put the same box together in nine
steps, with gloves and without, before two fixed cameras. Its makers wrote down when each step
starts and ends.

The plan stands in docs/EVIDENCE.md and was written before anybody saw a result. The people who
teach the program and the people who test it are never the same. The numbers go into
docs/public-labels.json, good or bad. The videos stay in the folder that you name, are never part
of a study, and can be deleted afterwards. A stop loses nothing: start it again.
"""
import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np

from stepclock import HZ, __version__
from stepclock.exam import _rank, run, wrong_steps
from stepclock.repeats import Repeat
from stepclock.sheet import JobSheet, Step

ROOT = Path(__file__).resolve().parent.parent
SAVED = ROOT / "docs" / "public-labels.json"
RECORD = "https://zenodo.org/api/records/4047982"
NAME = re.compile(r"(\d+)_(glove|noglove)(?:_(cam\d)_720\.mp4|\.csv)$")
STEPS = 9
LEARN, TUNE = 5, 3      # people who teach the program, and people who choose the method
# One weak lamp and a noisy camera. No model looks at more than 384 rows, and with its noise the
# full size takes up to 8 GB.
DARK = "eq=gamma=.45:contrast=.8,noise=alls=12:allf=t,scale=-2:384"


def sheet() -> JobSheet:
    return JobSheet("wooden_box", 1, "the hands begin the first step",
                    tuple(Step(k, f"Step {k}", f"the data set says that step {k} ends")
                     for k in range(1, STEPS + 1)))


def labels(text: str) -> Repeat:
    """One repeat from the lines "step, start, end". The gap before a step belongs to that step, as
    in a time study, where nothing between two pieces is lost."""
    rows = [(int(float(a)), float(b), float(c)) for a, b, c in
            (r[:3] for r in csv.reader(text.replace("\ufeff", "").replace(";", ",").splitlines())
             if len(r) >= 3 and re.match(r"\s*\d", r[0]))]
    if [k for k, *_ in rows] != list(range(1, STEPS + 1)):
        raise ValueError(f"steps {[k for k, *_ in rows]}, not 1 to {STEPS}")
    ends = [rows[0][1], *(end for *_, end in rows)]
    if any(b <= a for a, b in zip(ends, ends[1:])):
        raise ValueError("the ends of the steps do not follow each other")
    return Repeat(rows[0][1], {k: end for k, _, end in rows})


def listing(record: dict) -> dict:
    """{(person, gloves, camera or "labels"): (name, address, md5)}"""
    out = {}
    for f in record["files"]:
        if m := NAME.match(f["key"]):
            out[int(m[1]), m[2], m[3] or "labels"] = (f["key"], f["links"]["self"],
                                                      f["checksum"].removeprefix("md5:"))
    return out


def fetch(web, get, folder: Path, name, address, md5) -> Path:
    path = folder / name
    if not path.exists():
        get(web, address, path)
        if hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest() != md5:
            path.unlink()
            raise ValueError(f"{name} did not arrive whole. Start again.")
    return path


def parts(people: list[int]) -> dict[int, str]:
    """The first people teach, the next ones choose, and all others test. Fixed beforehand."""
    people = sorted(people)
    if len(people) < LEARN + TUNE + 1:          # only for a try
        a, b = max(1, len(people) // 3), max(2, 2 * len(people) // 3)
    else:
        a, b = LEARN, LEARN + TUNE
    return {p: "learn" if i < a else "tune" if i < b else "exam" for i, p in enumerate(people)}


def video(x, part: str, r: Repeat) -> dict:
    return {"x": x, "learn": [], "tune": [], "exam": [], "alone": True} | {part: [r]}


FIRST = ("matching", "step model")      # the methods of the first run of this test


def numbers(result: dict) -> dict:
    """What the plan asks for, and the same with the choice that the first run had."""
    known = [m for m in FIRST if m in result["tune"]]
    return of_method(result, result["chosen"]) | {"first_methods": of_method(
        result, min(known, key=lambda m: _rank(result["tune"][m])))}


def of_method(result: dict, chosen: str) -> dict:
    """The time of a repeat is known here from its start and its end."""
    s = result["exam"][chosen]
    plain = result["exam"]["plain average"]
    whole = [abs(sum(o.values())) for o in s["step_offs"]]
    return {"method": chosen, "learned_from": result["learned_from"],
            "found": s["found"], "of": s["of"], "false": s["false"],
            "missed_steps": s["missed_steps"], "invented_steps": s["invented_steps"],
            "edge_median_s": s["edge_median"], "edge_worst_tenth_s": s["edge_worst_tenth"],
            "inner_edge_median_s": s["inner_median"], "plain_average_s": plain["inner_median"],
            "whole_repeat_off_s": float(np.median(whole)) if whole else math.nan,
            "step_error_pct": s["step_error_pct"], "step_error_s": s["step_error_s"],
            "steps_off_by_more_than_10_pct": sorted(wrong_steps(s)),
            "time_on_the_wrong_step_pct": s["misbooked_pct"]}


def without_nan(x):
    """JSON has no word for a number that does not exist, except null."""
    if isinstance(x, dict):
        return {k: without_nan(v) for k, v in x.items()}
    return None if isinstance(x, float) and not math.isfinite(x) else x


def tests(files: dict, x, repeats, rounds=300, dev="cpu", tell=print) -> dict:
    """x(person, gloves, camera, dark) gives features. repeats: {(person, gloves): labels}"""
    part = parts(sorted({p for p, _ in repeats}))
    cameras = sorted({c for *_, c in files if c != "labels"})
    out = {}

    def one(name, learn_with, ask_with):
        """Each argument says which (gloves, camera, dark) to take for learning and for the test."""
        videos = []
        for (p, g), r in sorted(repeats.items()):
            gloves, camera, dark = ask_with if part[p] == "exam" else learn_with
            if g in gloves and (p, g, camera) in files:
                videos.append(video(x(p, g, camera, dark), part[p], r))
        if {k for v in videos for k in ("learn", "tune", "exam") if v[k]} != {
                "learn", "tune", "exam"}:
            tell(f"{name}: too few videos")
            return
        out[name] = numbers(run(videos, sheet(), rounds, dev))
        for n in (out[name], out[name]["first_methods"]):
            tell(f"{name}, {n['method']}: {n['found']} of {n['of']} found, edges inside "
                 f"{n['inner_edge_median_s']:.2f} s off in the median, plain average "
                 f"{n['plain_average_s']:.2f} s")
    both, first = ("glove", "noglove"), cameras[0]
    one("the main test", (both, first, False), (both, first, False))
    if len(cameras) > 1:
        one("the other camera", (both, cameras[1], False), (both, cameras[1], False))
        one("learned on one camera, tested on the other", (both, first, False),
            (both, cameras[1], False))
    one("learned without gloves, tested with gloves", (("noglove",), first, False),
        (("glove",), first, False))
    one("learned in good light, tested in darkened pictures", (both, first, False),
        (both, first, True))
    return out


def darker(src: Path, dst: Path) -> Path:
    if not dst.exists():
        part = dst.with_suffix(".part.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-an", "-vf", DARK, "-c:v",
                        "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                        "-fps_mode", "passthrough", str(part)], check=True,
                       stdin=subprocess.DEVNULL)
        part.replace(dst)
    return dst


def read(folder: Path, files, web, get, most=0, tell=print) -> dict:
    """The labels that can be used, by person and gloves. What is left out is said, with why."""
    out = {}
    for (p, g, what), (name, *more) in sorted(files.items()):
        if what == "labels" and (not most or p <= most):
            try:
                out[p, g] = labels(fetch(web, get, folder, name, *more)
                                   .read_text(encoding="utf-8", errors="replace"))
            except ValueError as e:
                tell(f"{name} is left out: {e}")
    return out


def main(argv=None) -> int:
    from stepclock.features.bench import device
    from stepclock.features.extract import encoder, extract_video
    from stepclock.features.weights import find
    from stepclock.ingest import download
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--encoder", nargs="+", default=["vitl"],
                   help="one or more, such as vitl vitl2 vitl+fit vitl+areas vitl+384")
    p.add_argument("--most", type=int, default=0, help="only people up to this number, for a try")
    p.add_argument("--rounds", type=int, default=300)
    a = p.parse_args(argv)
    a.folder.mkdir(parents=True, exist_ok=True)
    dev = device()
    with download.client() as web:
        book = web.get(RECORD)
        book.raise_for_status()
        files = listing(book.json())
        repeats = read(a.folder, files, web, download.to_file, a.most)
        for name in a.encoder:
            net = None

            def x(person, gloves, camera, dark, name=name):
                nonlocal net
                file = files[person, gloves, camera]
                stem = Path(file[0]).stem + ("_dark" if dark else "")
                out = a.folder / "feat" / f"{stem}.{name}.npy"
                if not out.exists():
                    src = fetch(web, download.to_file, a.folder, *file)
                    if dark:
                        src = darker(src, a.folder / f"{stem}.mp4")
                    net = net or encoder(name, None if name == "tiny" else find(name), dev)
                    extract_video(net, name, src, out.parent, tell=print, stem=stem)
                    if dark:            # noise makes it large, and nobody needs it again
                        src.unlink()
                rows = np.load(out).astype(np.float32)
                if len(rows) < repeats[person, gloves].end * HZ - 2:
                    raise ValueError(f"{stem} is shorter than its labels")
                return rows
            found = tests(files, x, repeats, a.rounds, dev)
            saved = json.loads(SAVED.read_text(encoding="utf-8")) if SAVED.exists() else {}
            saved[name] = {"version": __version__, "source": "https://zenodo.org/records/4047982",
                           "people": len({q for q, _ in repeats}), "videos": len(repeats),
                           "only_a_try": bool(a.most), "tests": found}
            SAVED.write_text(json.dumps(without_nan(saved), indent=1, allow_nan=False) + "\n",
                             encoding="utf-8")
    print(f"written to {SAVED}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
