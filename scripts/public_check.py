"""Do the public clips give the same numbers on your computer as on ours? One command.

    python scripts/public_check.py                 fetch the clips, run everything, compare
    python scripts/public_check.py --save          write the numbers of this computer into the file

It fetches the clips in CLIPS, blurs the faces, makes the features and looks for a rhythm in them.
Then it compares with docs/public-check.json. Graphics cards round differently, so the features may
differ by a thousandth and the rhythm by one row. It says nothing about accuracy: that needs labels
from a person, see docs/EVIDENCE.md.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

from stepclock import __version__
from stepclock.features.bench import device
from stepclock.features.extract import HZ, encoder, extract_video
from stepclock.features.weights import find
from stepclock.ingest.probe import probe
from stepclock.scout import inspect_features

ROOT = Path(__file__).resolve().parent.parent
SAVED = ROOT / "docs" / "public-check.json"
CLIPS = [(1, 10), (2, 10), (2, 11)]          # worker, number of the clip
# How far a number may be off. The rest has to be the same.
MAY_DIFFER = {"seconds": .05, "size_of_a_row": .001, "change_between_rows": .001,
              "period_s": 1.01 / HZ}


def _scout():
    spec = importlib.util.spec_from_file_location("scout_public",
                                                  ROOT / "scripts" / "scout_public.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def numbers(file: Path, net, name: str, folder: Path) -> dict:
    x = np.load(extract_video(net, name, file, folder)).astype(np.float32)
    v = probe(file)
    found = inspect_features(x, v.seconds, name)
    return {"seconds": round(v.seconds, 3), "fps": round(v.fps, 2), "rows": len(x),
            "width": x.shape[1], "size_of_a_row": round(float(np.linalg.norm(x, axis=1).mean()), 5),
            "change_between_rows": round(float(np.linalg.norm(np.diff(x, axis=0), axis=1).mean()),
                                         5), "period_s": found["period_s"]}


def differences(now: dict, saved: dict) -> list[str]:
    out = []
    for clip, want in saved.items():
        for what, value in want.items():
            have = now.get(clip, {}).get(what)
            free = MAY_DIFFER.get(what, 0)
            if what in ("size_of_a_row", "change_between_rows") and value:
                free *= abs(value)
            same = have == value if have is None or value is None else abs(have - value) <= free
            if not same:
                out.append(f"{clip}, {what}: {have} here, {value} saved")
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", type=Path, default=Path("data-public"))
    p.add_argument("--encoder", default="vitl")
    p.add_argument("--save", action="store_true")
    a = p.parse_args(argv)
    scout, now = _scout(), {}
    net = encoder(a.encoder, None if a.encoder == "tiny" else find(a.encoder), device())
    with scout.client() as web:
        for worker, clip in CLIPS:
            scout.fetch(worker, clip, a.data, web)
            stem = f"factory051_worker{worker:03d}_{clip:05d}"
            now[stem] = numbers(a.data / "raw" / f"{stem}.blurred.mp4", net, a.encoder,
                                a.data / "feat")
            print(stem, now[stem], flush=True)
    book = json.loads(SAVED.read_text(encoding="utf-8")) if SAVED.exists() else {}
    if a.save:
        book[a.encoder] = {"version": __version__, "clips": now}
        SAVED.write_text(json.dumps(book, indent=1) + "\n", encoding="utf-8")
        print(f"written to {SAVED}")
        return 0
    if a.encoder not in book:
        print(f"Nobody has saved numbers for {a.encoder} yet, so there is nothing to compare with.")
        return 2
    off = differences(now, book[a.encoder]["clips"])
    print("\n".join(off) or "Every number is the one that was saved.")
    return 1 if off else 0


if __name__ == "__main__":
    sys.exit(main())
