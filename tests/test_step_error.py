"""The error of the program, carried into the standard time of each step and onto each sheet."""
import shutil
import subprocess
from io import BytesIO

import openpyxl
import pytest
from pypdf import PdfReader

from stepclock.app.export import step_statistics, whole_repeat, workbook
from stepclock.app.pdf import report
from stepclock.app.work import Work
from stepclock.metrics.timing import time_error
from stepclock.repeats import Repeat
from stepclock.sheet import parse

SHEET = parse({"job": "box", "version": 1, "repeat_starts": "x",
               "steps": [{"id": 1, "name": "A", "ends": "x"}, {"id": 2, "name": "B", "ends": "x"}]})
TIMES = [(4.0, 6.0), (5.0, 6.5), (4.5, 5.5), (5.5, 6.0)]
# In the exam, the edge between the steps came late. The ends of the repeat were nearly right.
OFFS = [{1: .4, 2: -.4}, {1: .6, 2: -.5}, {1: .5, 2: -.55}]
ERRORS = {"offs": OFFS, "share": {1: 1.0, 2: .5}, "why": None}


def rows(times=TIMES):
    return [(i + 1, Repeat(20 * i, {1: 20 * i + a} | ({2: 20 * i + a + b} if b else {})), "w")
            for i, (a, b) in enumerate(times)]


def normal():
    return [r for _, r, _ in rows()]


def test_each_step_gets_its_own_error_and_not_that_of_the_worst_edge():
    one, two = step_statistics(SHEET, normal(), ERRORS)
    assert one["constant"] == pytest.approx(.5)
    assert two["constant"] == pytest.approx(-.48333, abs=1e-4)
    want = time_error([a for a, _ in TIMES], [o[1] for o in OFFS], 1)["range"]
    assert one["range"] == pytest.approx(1.12 * want)
    assert one["by_program_pct"] == 100 and two["by_program_pct"] == 50


def test_errors_inside_a_repeat_cancel_in_its_total():
    steps = step_statistics(SHEET, normal(), ERRORS | {"share": {1: 1.0, 2: 1.0}})
    total = whole_repeat(SHEET, normal(), ERRORS | {"share": {1: 1.0, 2: 1.0}})
    assert abs(total["constant"]) < .06 < min(abs(s["constant"]) for s in steps)
    assert total["range"] < sum(s["range"] for s in steps)


def test_without_an_exam_the_error_is_unknown_and_not_zero():
    unknown = {"offs": None, "share": {1: 1.0, 2: 0.0}, "why": "no exam yet"}
    one, two = step_statistics(SHEET, normal(), unknown)
    assert one["range"] is None and two["range"] > 0        # step 2 was labelled by hand
    assert whole_repeat(SHEET, normal(), unknown)["range"] is None
    book = workbook(SHEET, rows(), {"errors": unknown}, None)
    text = " ".join(str(c.value) for r in book["Standard times"] for c in r if c.value is not None)
    assert "not tested" in text and "no exam yet" in text
    assert "not tested" in PdfReader(BytesIO(report(SHEET, rows(), {"errors": unknown}, None))
                                     ).pages[0].extract_text()


def test_a_left_out_step_took_no_time_in_that_repeat():
    some = [Repeat(0, {1: 4, 2: 9}), Repeat(10, {1: 14.5}), Repeat(20, {1: 24.2, 2: 29.5}),
            Repeat(30, {1: 34.1, 2: 39.4})]
    want = time_error([9, 4.5, 9.5, 9.4], [o[1] + .5 * o[2] for o in OFFS], 1)["range"]
    assert whole_repeat(SHEET, some, ERRORS)["range"] == pytest.approx(1.12 * want, rel=1e-3)


SLOWER = [(4.0, 5.1), (4.1, 5.3), (4.0, None), (4.9, 6.2), (5.2, 6.4), (5.1, 6.1)]


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice to compute formulas")
@pytest.mark.parametrize("times", [TIMES, SLOWER])
def test_the_formulas_give_the_same_ranges(tmp_path, times):
    some = rows(times)
    normal = [r for _, r, _ in some]
    book = workbook(SHEET, some, {"errors": ERRORS}, None)
    one = book["Standard times"]
    head = next(r for r in range(1, 20) if one.cell(r, 1).value == "Step")
    one.cell(head + 1, 8, 1.1)                          # the engineer rates step 1 at 110%
    book.known = {}                 # without the results that were known when it was made
    book.save(tmp_path / "s.xlsx")
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/office", "--headless",
                    "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir",
                    str(tmp_path / "out"), str(tmp_path / "s.xlsx")], check=True,
                   capture_output=True)
    ws = openpyxl.load_workbook(tmp_path / "out" / "s.xlsx", data_only=True)["Standard times"]
    col = {ws.cell(head, c).value: c for c in range(1, 15)}
    got = [ws.cell(head + n, col["Known within, ± s"]).value for n in (1, 2, 3)]
    a, b = step_statistics(SHEET, normal, ERRORS)
    for n, s in ((1, a), (2, b)):
        assert ws.cell(head + n, col["Like the one before"]).value == pytest.approx(
            s["like_before"], abs=1e-9)
    # Excel has its own table of t, which goes on after the fourth digit.
    assert got[0] == pytest.approx(1.1 * a["range"], rel=1e-4)
    assert got[1] == pytest.approx(b["range"], rel=1e-4)
    if times is SLOWER:
        assert a["like_before"] > .3
    weigh = {1: 1.1 * 1.12, 2: 1.12}
    total = time_error([weigh[1] * x + weigh[2] * (y or 0) for x, y in times],
                       [weigh[1] * o[1] + weigh[2] * .5 * o[2] for o in OFFS], 1)
    assert got[2] == pytest.approx(total["range"], rel=1e-4)
    assert ws.cell(head + 1, col["Constant error, s"]).value == pytest.approx(.5)


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path, encoder="tiny")
    w.store.save_job(SHEET)
    w.store.add_video(path="a.mp4", sha256="a", fps=30, seconds=300, camera="fixed", factory="f",
                      worker="w", consent="c")
    return w


def guessed(work, method="matching", encoder="tiny"):
    """Four repeats that a model timed and a person accepted. In one, a person moved an edge."""
    run = work.store.add_run("box", "model", {"method": method, "encoder": encoder}, [])
    ids = [work.store.add_repeat(1, "box", r, source="model", run=run) for r in normal()]
    for i in ids:
        work.store.review(i, approved=1)
    middle = work.store.edges(ids[0])[1]
    end = work.store.edges(ids[0])[2]
    for e in (middle, end):
        work.store.correct(e["id"], e["seconds"] + .1, "me")


def exam(work, method="matching", encoder="tiny", **more):
    scores = {"method": method, "encoder": encoder, "step_offs": OFFS, "found": 3, "of": 3,
              "false": 0, "edge_median": .1, "bias": {}, "step_error_pct": {}} | more
    work.store.add_run("box", "exam", scores, [])


def test_only_times_of_the_program_carry_its_error(work):
    guessed(work)
    exam(work)
    one, two = work.summary("box")["steps"]
    assert one["by_program_pct"] == 100         # its start still comes from the program
    assert two["by_program_pct"] == 75          # both ends moved by a person in one of four
    assert one["range"] and two["range"] and work.summary("box")["error_unknown"] is None


@pytest.mark.parametrize("before, word", [
    (lambda w: None, "no exam"),
    (lambda w: exam(w, method="step model"), "step model"),
    (lambda w: exam(w, encoder="vitl"), "vitl"),
    (lambda w: exam(w, step_offs=None), "older"),
])
def test_an_exam_of_something_else_is_no_proof(work, before, word):
    guessed(work)
    before(work)
    s = work.summary("box")
    assert s["steps"][0]["range"] is None and word in s["error_unknown"]


def test_an_exam_of_an_older_step_sheet_does_not_count(work):
    exam(work)
    work.store.save_job(parse(SHEET.as_dict() | {"version": 2}))
    guessed(work)
    assert "no exam" in work.summary("box")["error_unknown"]


def test_times_that_a_person_labelled_need_no_exam(work):
    for r in normal():
        work.store.add_repeat(1, "box", r, who="me")
    s = work.summary("box")
    assert s["error_unknown"] is None and s["steps"][0]["range"] > 0
    assert s["total"]["range"] > 0


def test_learn_takes_the_method_that_the_exam_tested(work, monkeypatch):
    """The page always took the step model, also after an exam that had picked matching."""
    used = []
    monkeypatch.setattr("stepclock.app.work.Warp.train",
                        lambda *a, **k: used.append("matching") or 1/0)
    monkeypatch.setattr("stepclock.app.work.StepModel.train",
                        lambda *a, **k: used.append("step model") or 1/0)
    monkeypatch.setattr(work, "x", lambda v: __import__("numpy").zeros((3000, 4)))
    for r in normal():
        work.store.add_repeat(1, "box", r, split="learn", who="me")
    for before in (lambda: None, lambda: exam(work)):
        before()
        with pytest.raises(ZeroDivisionError):
            work.learn("box")
    assert used == ["step model", "matching"]


def test_a_job_with_long_repeats_gets_its_own_method_before_an_exam(work, monkeypatch):
    monkeypatch.setattr("stepclock.app.work.LongModel.train", lambda *a, **k: 1/0)
    monkeypatch.setattr(work, "x", lambda v: __import__("numpy").zeros((9000, 4)))
    for r in normal():
        work.store.add_repeat(1, "box", r, split="learn", who="me")
    with pytest.raises(ValueError, match="60 seconds"):
        work.learn("box", "long repeats")
    monkeypatch.setattr("stepclock.steps.long.LONG", 1.)
    with pytest.raises(ZeroDivisionError):
        work.learn("box")
