"""How many faces does the blur miss on pictures in which other people marked the faces?

    python scripts/blur_public.py faces-public --detector weights/yunet.onnx

It takes the validation part of Open Images. People drew a box around each human face there. The
boxes are under CC BY 4.0 and the pictures under CC BY 2.0: https://storage.googleapis.com/openimages
Drawn faces and boxes around whole crowds are left out. About 0.9 GB, a few minutes.

This is no factory. The pictures come from Flickr, each stands alone, and the half second before
and after a face, in which a video stays blurred, cannot help here. It says how good the search for
faces is. How good it is in your workshop, only marks in your own pictures tell: see blur_check.py.
"""
import argparse
import csv
import importlib.util
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAVED = ROOT / "docs" / "blur-public.json"
BOXES = "https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv"
PICTURE = "https://open-images-dataset.s3.amazonaws.com/validation/{}.jpg"
FACE = "/m/0dzct"
SIZES = ((0, "face below 5% of the picture's height"), (.05, "face 5 to 10%"),
         (.1, "face 10 to 20%"), (.2, "face 20 to 40%"), (.4, "face larger than 40%"))


def _check():
    spec = importlib.util.spec_from_file_location("blur_check", ROOT / "scripts" / "blur_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def faces(file: Path) -> dict[str, list[dict]]:
    """The boxes around single faces of real people, by picture."""
    out = defaultdict(list)
    with open(file, encoding="utf-8", newline="") as rows:
        for r in csv.DictReader(rows):
            if r["LabelName"] == FACE and r["IsDepiction"] != "1" and r["IsGroupOf"] != "1":
                x0, x1, y0, y1 = (float(r[k]) for k in ("XMin", "XMax", "YMin", "YMax"))
                out[r["ImageID"]].append({"x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "high": y1 - y0,
                                          "hidden": r["IsOccluded"] == "1",
                                          "cut": r["IsTruncated"] == "1"})
    return dict(out)


def fetch(folder: Path, names, web, get):
    (folder / "pictures").mkdir(parents=True, exist_ok=True)

    def one(name):
        file = folder / "pictures" / f"{name}.jpg"
        if not file.exists():
            get(web, PICTURE.format(name), file)
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(one, names))


def count(folder: Path, marked, detect) -> dict:
    """{which faces: [how many, how many stay visible]}"""
    import cv2
    check, out = _check(), defaultdict(lambda: [0, 0])
    for name, some in sorted(marked.items()):
        image = cv2.imread(str(folder / "pictures" / f"{name}.jpg"))
        if image is None:
            raise ValueError(f"{name}.jpg cannot be read")
        h, w = image.shape[:2]
        boxes = [(b[0] / w, b[1] / h, b[2] / w, b[3] / h) for b in detect(image)]
        for f in some:
            missed = not check.hidden(f["x"], f["y"], boxes)
            size = next(n for least, n in reversed(SIZES) if f["high"] >= least)
            kinds = ["all", size, "partly behind something" if f["hidden"] else
                     "cut off by the edge" if f["cut"] else "in full view"]
            for k in kinds:
                out[k][0] += 1
                out[k][1] += missed
    return dict(out)


def table(found: dict) -> str:
    between = _check().between
    rows = ["| Faces | Marked | Still visible | Share | Between |", "|---|---|---|---|---|"]
    order = ["all", "in full view", "partly behind something", "cut off by the edge",
             *(n for _, n in SIZES)]
    for k in order:
        if k in found:
            n, missed = found[k]
            low, high = between(missed, n)
            rows.append(f"| {k} | {n} | {missed} | {100 * missed / n:.1f}% "
                        f"| {low:.1f} to {high:.1f}% |")
    return "\n".join(rows)


def main(argv=None) -> int:
    from stepclock.ingest import blur, download
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--detector", default="weights/yunet.onnx")
    p.add_argument("--most", type=int, default=0, help="only so many pictures, for a try")
    p.add_argument("--save", action="store_true", help=f"write the numbers into {SAVED.name}")
    a = p.parse_args(argv)
    a.folder.mkdir(parents=True, exist_ok=True)
    book = {"version": blur.VERSION, "source": "Open Images V7, validation, human face"}
    with download.client() as web:
        boxes = a.folder / "boxes.csv"
        if not boxes.exists():
            download.to_file(web, BOXES, boxes)
        marked = faces(boxes)
        names = sorted(marked)[:a.most or None]
        fetch(a.folder, names, web, download.to_file)
    marked = {n: marked[n] for n in names}
    for what, sure in (("usual", blur.SURE), ("harder", blur.MORE)):
        found = count(a.folder, marked, blur.detector(a.detector, sure))
        book[what] = found
        print(f"\nSearch: {what}, {len(marked)} pictures\n\n{table(found)}")
    if a.save:
        SAVED.write_text(json.dumps(book, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
