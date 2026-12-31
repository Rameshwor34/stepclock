"""Which way of showing a picture to the video model finds the edges best, on your own labels?

    python scripts/views.py your_job --data data vitl vitl+fit vitl+areas vitl+384

Each view needs its own features, so this takes a graphics card and some time. The study itself is
only read: the features go to a folder of their own. The exam repeats are never touched. Each
repeat for tuning is found by a model that learned from the learning repeats alone.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

from stepclock.app.work import Work
from stepclock.exam import score
from stepclock.features.bench import device
from stepclock.features.extract import encoder, extract_video, view_of
from stepclock.features.weights import find
from stepclock.repeats import to_path
from stepclock.steps.model import StepModel


def compare(work, job, names, folder, dev="cpu", rounds=300, tell=print) -> list[dict]:
    sheet, out = work.store.job(job), []
    learn, tune = (work._labelled(job, *s) for s in (("learn", "work"), ("tune",)))
    if not learn or not tune:
        raise ValueError("this needs repeats to learn from and repeats for tuning")
    for name in names:
        view_of(name)
        net, x = None, {}
        for v in {*learn, *tune}:
            file = Path(folder) / f"v{v:04d}.{name}.npy"
            if not file.exists():
                net = net or encoder(name, None if name.startswith("tiny") else find(name), dev)
                extract_video(net, name, work.root / work.store.video(v)["path"], folder,
                              tell=tell, stem=f"v{v:04d}")
            x[v] = np.load(file).astype(np.float32)
        paths = [[(x[v], to_path(rs, len(x[v]))) for v, rs in part.items()] for part in
                 (learn, tune)]
        model = StepModel.train(paths[0], len(sheet.steps), sheet.required, paths[1], rounds,
                                dev=dev, tries=3)
        found = []
        for v, rs in tune.items():
            first, last = min(r.start for r in rs) - 1, max(r.end for r in rs) + 1
            found.append([r for r in model.repeats(x[v]) if first <= (r.start + r.end) / 2 <= last])
        s = score(found, list(tune.values()))
        out.append({"view": name, "repeats": sum(map(len, tune.values())),
                    "missed": s["missed"], "false": s["false"], "edge_s": s["inner_median"]})
    return out


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("job")
    p.add_argument("views", nargs="+")
    p.add_argument("--data", default="data")
    p.add_argument("--dev")
    p.add_argument("--rounds", type=int, default=300)
    a = p.parse_args(args)
    work = Work(a.data)
    folder = work.root / "views"
    print(f"{'view':<16}{'repeats':>9}{'missed':>9}{'false':>8}{'middle edge error, s':>24}")
    for r in compare(work, a.job, a.views, folder, device(a.dev), a.rounds,
                     lambda t: print(t, file=sys.stderr)):
        print(f"{r['view']:<16}{r['repeats']:>9}{r['missed']:>9}{r['false']:>8}"
              f"{r['edge_s']:>24.3f}")
    print(f"With few repeats, a small difference is chance. {folder} may be deleted.")


if __name__ == "__main__":
    main()
