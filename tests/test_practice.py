"""What an engineer adds to the observed times, as work study does it."""
import shutil
import subprocess
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from stepclock import cli
from stepclock.app.api import make_app
from stepclock.app.db import Store
from stepclock.app.export import step_statistics, whole_repeat, workbook
from stepclock.app.pdf import report
from stepclock.app.work import Work
from stepclock.metrics.timing import time_error
from stepclock.practice import NOBODY, parse
from stepclock.repeats import Repeat
from stepclock.sheet import parse as sheet_from

SHEET = sheet_from({"job": "press", "version": 1, "repeat_starts": "x", "steps": [
    {"id": 1, "name": "Load", "ends": "x"},
    {"id": 2, "name": "Press runs", "ends": "x"},
    {"id": 3, "name": "Change the box", "ends": "x", "may_skip": True},
    {"id": 4, "name": "Unload", "ends": "x"}]})
# The box is changed in one repeat of five.
TIMES = [(4.0, 10, None, 3.0), (4.4, 10, None, 3.2), (4.2, 10, 15.0, 3.1), (4.1, 10, None, 2.9),
         (4.3, 10, None, 3.3)]
ENTERED = {"steps": {"1": {"rating": 1.1, "allowance": .15, "value": "needed"},
                     "2": {"by": "machine", "allowance": 0, "value": "adds value"},
                     "3": {"rating": .9, "allowance": .15, "value": "waste"},
                     "4": {"rating": 1.1, "allowance": .15}},
           "pieces": 2, "facts": {"operation": "Press a bracket", "workplace": "Press 4"}}


def repeats(times=TIMES):
    out = []
    for n, one in enumerate(times):
        t, ends = 60. * n, {}
        for k, long in enumerate(one, 1):
            if long is not None:
                t += long
                ends[k] = t
        out.append(Repeat(60. * n, ends))
    return out


def rows(times=TIMES):
    return [(i, r, "w1") for i, r in enumerate(repeats(times), 1)]


def by_hand(entered=ENTERED):
    p = parse(entered, SHEET)
    return p, {s["id"]: s for s in step_statistics(SHEET, repeats(), practice=p)}


def test_a_step_that_happens_now_and_then_counts_for_its_share_only():
    """15 s once in five repeats is 3 s for each repeat and not 15."""
    steps = {s["id"]: s for s in step_statistics(SHEET, repeats())}
    assert steps[3]["mean"] == pytest.approx(15) and steps[3]["per"] == pytest.approx(.2)
    assert steps[3]["standard"] == pytest.approx(15 / 5 * 1.12)
    assert whole_repeat(SHEET, repeats())["standard"] == pytest.approx(
        1.12 * sum(t or 0 for one in TIMES for t in one) / 5)


def test_how_often_it_happens_is_part_of_the_range():
    """Seen once in five repeats, nobody knows whether it is one in five or one in ten."""
    steps = {s["id"]: s for s in step_statistics(SHEET, repeats())}
    want = time_error([0, 0, 15, 0, 0])["range"]
    assert steps[3]["range"] == pytest.approx(1.12 * want)
    total = whole_repeat(SHEET, repeats())["range"]
    assert total == pytest.approx(1.12 * time_error([sum(t or 0 for t in one) for one in TIMES]
                                                    )["range"])


def test_an_engineer_can_say_how_often_it_happens():
    entered = ENTERED | {"steps": ENTERED["steps"] | {"3": {"every": 20}}}
    _, steps = by_hand(entered)
    assert steps[3]["standard"] == pytest.approx(15 / 20 * 1.12)


def test_a_time_seen_once_has_no_range():
    p = parse({"steps": {"3": {"every": 20}}}, SHEET)
    assert step_statistics(SHEET, repeats(), practice=p)[2]["range"] is None
    assert whole_repeat(SHEET, repeats(), practice=p)["range"] is None
    one = workbook(SHEET, rows(), {"practice": p}, None)["Standard times"]
    assert one["M12"].value == "too few"


def test_every_step_has_its_own_rating_and_allowance_and_a_machine_has_no_rating():
    p, steps = by_hand()
    assert steps[1]["standard"] == pytest.approx(4.2 * 1.1 * 1.15)
    assert steps[2]["standard"] == pytest.approx(10)
    assert steps[3]["standard"] == pytest.approx(3 * .9 * 1.15)
    total = whole_repeat(SHEET, repeats(), practice=p)
    assert total["standard"] == pytest.approx(sum(s["standard"] for s in steps.values()))
    assert total["minutes_per_piece"] == pytest.approx(total["standard"] / 60 / 2)
    assert total["pieces_per_hour"] == pytest.approx(3600 * 2 / total["standard"])
    split = total["value"]
    assert split["adds value"] == pytest.approx(10 / total["standard"])
    assert split["waste"] == pytest.approx(3 * .9 * 1.15 / total["standard"])
    assert sum(split.values()) == pytest.approx(1)
    assert split["not said"] == pytest.approx(steps[4]["standard"] / total["standard"])


@pytest.mark.parametrize("bad, words", [
    ({"steps": {"2": {"by": "machine", "rating": 1.2}}}, "nobody sets the pace"),
    ({"steps": {"1": {"rating": 110}}}, "1.10"),
    ({"steps": {"1": {"rating": "fast"}}}, "rating"),
    ({"steps": {"1": {"rating": float("nan")}}}, "rating"),
    ({"steps": {"1": {"allowance": 12}}}, "0.12"),
    ({"steps": {"1": {"allowance": -.1}}}, "allowance"),
    ({"steps": {"1": {"every": 5}}}, "every repeat"),
    ({"steps": {"3": {"every": .5}}}, "1 or more"),
    ({"steps": {"9": {}}}, "no step 9"),
    ({"steps": {"1": {"speed": 1}}}, "speed"),
    ({"steps": {"1": {"value": "nice"}}}, "adds value"),
    ({"steps": {"1": {"by": "robot"}}}, "one of: hand"),
    ({"pieces": 0}, "pieces"), ({"pieces": -1.5}, "pieces"), ({"pieces": True}, "pieces"),
    ({"facts": {"worker": "Ram"}}, "worker"), ([], "steps"), ({"steps": [1]}, "steps")])
def test_what_makes_no_sense_is_refused_in_words(bad, words):
    with pytest.raises(ValueError, match=words):
        parse(bad, SHEET)


def test_the_sheets_say_when_nobody_rated():
    pdf = PdfReader(BytesIO(report(SHEET, rows(), {}, None)))
    words = " ".join(" ".join(p.extract_text() for p in pdf.pages).split())
    book = workbook(SHEET, rows(), {}, None)
    text = " ".join(str(c.value) for ws in book for r in ws for c in r if c.value is not None)
    assert NOBODY in text and NOBODY in words


def test_the_sheets_show_what_was_entered_and_by_whom():
    p, _ = by_hand()
    p = p.by("RP", "2026-12-31T05:00:00+00:00")
    pdf = PdfReader(BytesIO(report(SHEET, rows(), {"practice": p}, "RP")))
    words = " ".join(" ".join(q.extract_text() for q in pdf.pages).split())
    total = whole_repeat(SHEET, repeats(), practice=p)
    for want in ("RP on 31 December 2026", "Press a bracket", "Press 4", "1.10", "15%", "machine",
                 f"{total['minutes_per_piece']:.3f}", f"{total['pieces_per_hour']:.0f}"):
        assert want in words, want
    assert NOBODY not in words


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice to compute formulas")
@pytest.mark.parametrize("every", [None, 20])
@pytest.mark.parametrize("tested", [False, True])
def test_the_formulas_in_excel_give_the_same(tmp_path, every, tested):
    entered = ENTERED | {"steps": ENTERED["steps"] | {"3": {"every": every, "rating": .9}}}
    p = parse(entered, SHEET)
    errors = {"offs": [{1: .2, 2: -.1, 4: .1}, {1: .3, 2: -.2, 3: .5, 4: -.1},
                       {1: .1, 2: -.1, 3: .4, 4: .2}],
              "share": {1: 1., 2: .5, 3: 1., 4: 0.}, "why": None} if tested else None
    times = [*TIMES, (4.2, 10, 14.0, 3.1)]         # the box was changed twice
    workbook(SHEET, rows(times), {"practice": p} | ({"errors": errors} if tested else {}), None
             ).save(tmp_path / "s.xlsx")
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/office", "--headless",
                    "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir",
                    str(tmp_path / "out"), str(tmp_path / "s.xlsx")], check=True,
                   capture_output=True)
    ws = openpyxl.load_workbook(tmp_path / "out" / "s.xlsx", data_only=True)["Standard times"]
    head = next(r for r in range(1, 20) if ws.cell(r, 1).value == "Step")
    col = {c.value: c.column for c in ws[head]}
    steps = step_statistics(SHEET, repeats(times), errors, p)
    for n, s in enumerate(steps, head + 1):
        assert ws.cell(n, col["Standard time, s"]).value == pytest.approx(s["standard"])
        assert ws.cell(n, col["Known within, ± s"]).value == pytest.approx(
            s["range"], rel=1e-4)       # Excel has its own table of t
        assert ws.cell(n, col["Per repeat"]).value == pytest.approx(s["per"])
    total = whole_repeat(SHEET, repeats(times), errors, p)
    named = {ws.cell(r, 2).value: r for r in range(head, head + 20)}
    at = col["Standard time, s"]
    assert ws.cell(named["Whole repeat"], at).value == pytest.approx(total["standard"])
    assert ws.cell(named["Whole repeat"], col["Known within, ± s"]).value == pytest.approx(
        total["range"], rel=1e-4)
    assert ws.cell(named["Standard minutes per piece"], at).value == pytest.approx(
        total["minutes_per_piece"])
    assert ws.cell(named["Pieces per hour"], at).value == pytest.approx(total["pieces_per_hour"])
    assert ws.cell(named["Adds value"], at).value == pytest.approx(total["value"]["adds value"])


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path / "data", encoder="tiny")
    w.store.save_job(SHEET)
    v = w.store.add_video(path="a.mp4", sha256="1", fps=30, seconds=900, camera="fixed",
                          factory="f", worker="w1", consent="C")
    for r in repeats():
        w.store.add_repeat(v, "press", r, who="RP")
    return w


def test_what_was_entered_is_kept_and_every_change_makes_a_draft_again(work):
    with pytest.raises(ValueError, match="rating and the allowance"):
        work.approve("press", "RP")
    work.rate("press", ENTERED, "RP")
    work.approve("press", "RP")
    assert work.store.approved_by("press") == "RP"
    work.rate("press", ENTERED | {"pieces": 1}, "SK")
    assert work.store.approved_by("press") is None
    again = Store(work.root / "labels" / "stepclock.sqlite")
    assert [(r["who"], r["entered"]["pieces"]) for r in again.practices("press")] == [
        ("RP", 2), ("SK", 1)]
    assert work.practice("press").who == "SK"
    with pytest.raises(ValueError, match="initials"):
        work.rate("press", ENTERED, "  ")
    with pytest.raises(Exception, match="new row"):
        again.db.execute("UPDATE practice SET who = 'X'")


def test_new_steps_need_new_ratings(work):
    work.rate("press", ENTERED, "RP")
    work.store.save_job(sheet_from(SHEET.as_dict() | {"version": 2}))
    assert work.practice("press").who is None


def test_the_page_and_the_command_line_can_enter_it(work, tmp_path, capsys):
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    assert web.get("/jobs/press/practice").json()["who"] is None
    assert web.post("/jobs/press/approve", json={"who": "RP"}).status_code == 400
    r = web.put("/jobs/press/practice", json={"who": "RP", "entered": ENTERED})
    assert r.status_code == 200 and r.json()["steps"]["1"]["rating"] == 1.1
    assert web.put("/jobs/press/practice",
                   json={"who": "RP", "entered": {"steps": {"1": {"rating": 110}}}}
                   ).status_code == 400
    s = web.get("/jobs/press/summary").json()
    assert s["practice"]["who"] == "RP" and s["total"]["pieces_per_hour"] > 0
    assert web.post("/jobs/press/approve", json={"who": "RP"}).status_code == 200

    data = ["--data", str(work.root)]
    assert cli.main(["rate", "press", *data]) == 0
    text = capsys.readouterr().out
    assert "rating: 1.1" in text and "Press a bracket" in text
    f = tmp_path / "rate.yaml"
    f.write_text(text.replace("rating: 1.1", "rating: 1.05"), encoding="utf-8")
    assert cli.main(["rate", "press", str(f), "--who", "SK", *data]) == 0
    assert work.practice("press").steps[1].rating == 1.05


def test_silence_is_no_rating(work):
    """Pressing Save on untouched placeholders used to store 100% and 12% as a judgement."""
    with pytest.raises(ValueError, match="Still open: "):
        work.rate(SHEET.job, {}, "RP")
    some = {str(s.id): {"rating": 1, "allowance": .1} for s in SHEET.steps}
    first = SHEET.steps[0]
    with pytest.raises(ValueError, match=f"Still open: {first.name}"):
        work.rate(SHEET.job, {"steps": some | {str(first.id): {"rating": 1}}}, "RP")
    machine = some | {str(first.id): {"by": "machine", "allowance": 0}}
    assert work.rate(SHEET.job, {"steps": machine}, "RP").who == "RP"


def test_the_file_to_fill_in_has_empty_places_and_not_placeholders(work, tmp_path, capsys):
    data = ["--data", str(work.root)]
    assert cli.main(["rate", "press", *data]) == 0
    text = capsys.readouterr().out
    assert text.count("rating: null") == 4 and "0.12" not in text
    f = tmp_path / "rate.yaml"
    f.write_text(text, encoding="utf-8")
    assert cli.main(["rate", "press", str(f), "--who", "RP", *data]) == 2
    assert "Still open: Load, Press runs" in capsys.readouterr().err


def test_a_sheet_without_a_repeat_cannot_be_approved(tmp_path):
    w = Work(tmp_path / "data", encoder="tiny")
    w.store.save_job(SHEET)
    w.rate("press", ENTERED, "RP")
    with pytest.raises(ValueError, match="no normal repeat"):
        w.approve("press", "RP")
    assert w.store.approved_by("press") is None


def test_a_person_who_was_not_filmed_gets_a_range_of_their_own(tmp_path):
    slow = [tuple(t and 1.2 * t for t in one) for one in TIMES]
    both, filmed = repeats(TIMES + slow), ["w1"] * 5 + ["w2"] * 5
    assert whole_repeat(SHEET, repeats(), people=["w1"] * 5)["anyone"] is None
    total = whole_repeat(SHEET, both, people=filmed)
    assert total["anyone"] > 3 * total["range"]             # two people say little about a third
    book = workbook(SHEET, [(n, r, w) for n, (r, w) in enumerate(zip(both, filmed), 1)], {}, None)
    one = book["Standard times"]
    assert "Only 2 people" in one["A4"].value and one["R7"].value == "Any worker, ± s"
    assert one["R12"].value.endswith("*J12")                # follows the rating in the blue cells
    text = "\n".join(p.extract_text() for p in PdfReader(BytesIO(report(
        SHEET, [(n, r, w) for n, (r, w) in enumerate(zip(both, filmed), 1)], {}, None))).pages)
    assert f"±{total['anyone']:.2f}" in text and "w2" not in text
