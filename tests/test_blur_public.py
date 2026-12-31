"""The count of missed faces on pictures that other people marked."""
import importlib.util
import json

import cv2
import numpy as np

spec = importlib.util.spec_from_file_location("blur_public", "scripts/blur_public.py")
public = importlib.util.module_from_spec(spec)
spec.loader.exec_module(public)

HEAD = "ImageID,LabelName,XMin,XMax,YMin,YMax,IsOccluded,IsTruncated,IsGroupOf,IsDepiction\n"


def test_missed_faces_are_counted_by_kind(tmp_path):
    f = public.FACE
    (tmp_path / "boxes.csv").write_text(HEAD + "".join(f"{r}\n" for r in (
        f"a,{f},.4,.6,.35,.65,0,0,0,0",         # found
        f"a,{f},0,.04,.1,.13,0,1,0,0",          # missed: small and cut off
        f"a,{f},.4,.6,.35,.65,0,0,0,1",         # a drawing
        f"a,{f},.4,.6,.35,.65,0,0,1,0",         # a crowd
        "a,/m/01g317,.1,.9,.1,.9,0,0,0,0",      # a person, not a face
        f"b,{f},.7,.9,.7,.9,1,0,0,0")))         # missed: behind something
    marked = public.faces(tmp_path / "boxes.csv")
    assert {k: len(v) for k, v in marked.items()} == {"a": 2, "b": 1}
    got = []

    def get(web, address, file):
        got.append(address)
        cv2.imwrite(str(file), np.zeros((100, 200, 3), np.uint8))
    public.fetch(tmp_path, marked, None, get)
    public.fetch(tmp_path, marked, None, get)       # nothing is fetched twice
    assert sorted(got) == [public.PICTURE.format(n) for n in "ab"]
    found = public.count(tmp_path, marked, lambda image: [(80, 35, 40, 30)])
    assert found == {"all": [3, 2], "in full view": [1, 0], "cut off by the edge": [1, 1],
                     "partly behind something": [1, 1], "face 20 to 40%": [2, 1],
                     "face below 5% of the picture's height": [1, 1]}
    assert "| all | 3 | 2 | 66.7% |" in public.table(found)


def test_the_saved_numbers_are_the_ones_on_the_pages():
    book = json.loads(public.SAVED.read_text(encoding="utf-8"))
    for what in ("usual", "harder"):
        n, missed = book[what]["all"]
        kinds = ("in full view", "partly behind something", "cut off by the edge")
        assert [sum(book[what][k][i] for k in kinds) for i in (0, 1)] == [n, missed]
        assert [sum(book[what][k][i] for _, k in public.SIZES) for i in (0, 1)] == [n, missed]
    usual, harder = (100 * book[w]["all"][1] / book[w]["all"][0] for w in ("usual", "harder"))
    with open("docs/EVIDENCE.md", encoding="utf-8") as f:
        evidence = f.read()
    assert public.table(book["usual"]) in evidence and public.table(book["harder"]) in evidence
    for page in ("docs/limits.html", "docs/answers.html", "docs/WORKERS.md"):
        with open(page, encoding="utf-8") as f:
            text = f.read()
        assert "4,757 faces" in text and f"{usual:.0f}%" in text and f"{harder:.0f}%" in text, page
