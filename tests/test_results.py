"""What the page and the command line offer for a finished study: files, comparisons, lanes, lines,
pauses, settings and the first steps. All of it through the same calls that the page makes."""
import csv
import io
import json
import re
import zipfile

import openpyxl
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from stepclock import cli
from stepclock.app import export, pdf
from stepclock.app.api import make_app
from stepclock.app.work import Work
from stepclock.repeats import Repeat
from stepclock.sheet import parse

RATED = {"steps": {k: {"rating": 1.0, "allowance": .1} for k in "12"}, "pieces": 2}


def sheet(job, version=1, names=("Get", "Do"), **more):
    return parse({"job": job, "version": version, "repeat_starts": "touch", "steps": [
        {"id": i, "name": n, "ends": "x"} for i, n in enumerate(names, 1)]} | more)


def repeats(w, video, job, long, n=6, start=0.):
    for i in range(n):
        t = start + 10 * i
        w.store.add_repeat(video, job, Repeat(t, {1: t + long + .1 * (i % 3), 2: t + 2 * long}),
                           who="AA")


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path / "data", encoder="tiny")
    for n, (job, long) in enumerate((("cut", 2.), ("press", 3.)), 1):
        w.store.save_job(sheet(job))
        w.store.add_video(path=f"raw/{n}.mp4", sha256=str(n) * 64, fps=30, seconds=900,
                          camera="fixed", factory="F1", worker=f"W{n}", consent="C-001")
        repeats(w, n, job, long)
        w.rate(job, RATED, "QA")
    yield w
    w.store.close()


@pytest.fixture
def web(work):
    return TestClient(make_app(work), base_url="http://127.0.0.1")


def ok(r):
    assert r.status_code == 200, r.text
    return r.json() if "json" in r.headers["content-type"] else r


# ---- files for other programs ----
def test_the_csv_and_the_json_say_the_same_as_the_sheet(work, web):
    one = ok(web.get("/jobs/cut/times.json"))
    r = web.get("/jobs/cut/times.csv")
    assert re.fullmatch(r'attachment; filename="cut_v1_draft_\d{4}-\d\d-\d\d\.csv"',
                        r.headers["content-disposition"])
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert one["format"] == "stepclock-times/1" and one["approved_by"] is None
    assert [x["name"] for x in rows] == ["Get", "Do", "whole repeat"]
    assert float(rows[-1]["standard_s"]) == pytest.approx(one["standard_s"]) == pytest.approx(4.4)
    assert one["minutes_per_piece"] == pytest.approx(4.4 / 60 / 2)


def test_a_name_cannot_become_a_formula_in_a_spreadsheet(work, web):
    work.store.save_job(sheet("trap", names=("=1+1", "Do")))
    repeats(work, 1, "trap", 1., start=100)
    assert '" =1+1"' in work.as_csv("trap") or " =1+1," in work.as_csv("trap")


def test_the_sheet_for_a_screen_reader_has_headings_for_rows_and_columns(work, web):
    r = web.get("/jobs/cut/sheet.html", headers={"cookie": "language=de"})
    page = r.text
    assert '<html lang="de">' in page and "<h1>Vorgabezeiten - cut</h1>" in page
    assert page.count('scope="col"') > 10 and 'Get</th>' in page and 'scope="row"' in page
    assert "4,40" in page and "script" not in page
    work.store.save_job(sheet("mark", names=("<b>bold</b>", "Do")))
    repeats(work, 1, "mark", 1., start=100)
    assert "<b>" not in work.readable("mark") and "&lt;b&gt;" in work.readable("mark")


def test_a_look_at_the_sheet_opens_in_the_page_and_is_no_export(work, web):
    r = web.get("/jobs/cut/preview.pdf")
    assert r.headers["content-disposition"] == "inline"
    assert "frame-ancestors 'self'" in r.headers["content-security-policy"]
    assert "DRAFT" in PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert not work.store.notes("export")


# ---- which state a printed sheet stands for ----
def test_the_mark_on_paper_leads_back_to_the_study(work, web):
    first = ok(web.get("/jobs/cut/summary"))["mark"]
    ok(web.get("/jobs/cut/sheet.pdf"))
    ok(web.post("/jobs/cut/approve", json={"who": "QA"}))
    found = " / ".join(ok(web.get(f"/find/{first.lower()}")))
    assert "in this very state now" in found and "approved by QA" in found
    assert "cut_v1_draft_" in found
    [row, *_] = work.store.rows(1, "cut")
    ok(web.put(f"/repeats/{row['id']}/pauses", json={"who": "AA", "pauses": [[.5, 1.]]}))
    assert ok(web.get("/jobs/cut/summary"))["mark"] != first
    assert "this very state" not in " ".join(ok(web.get(f"/find/{first}")))
    assert ok(web.get("/find/00000-00000")) == []


def test_a_second_person_checks_and_the_sheet_says_so(work, web):
    def check(who):
        return web.post("/jobs/cut/check", json={"who": who})
    assert "approved first" in check("BB").json()["detail"]
    ok(web.post("/jobs/cut/approve", json={"who": "QA"}))
    assert "somebody else" in check("qa").json()["detail"]
    assert ok(check("BB"))["checked_by"].startswith("BB on ")
    text = PdfReader(io.BytesIO(work.pdf("cut"))).pages[0].extract_text()
    assert "Checked by BB" in text


# ---- pauses and first pieces ----
def test_a_pause_leaves_the_time_of_its_step_and_ends_the_approval(work, web):
    ok(web.post("/jobs/cut/approve", json={"who": "QA"}))
    row = work.store.rows(1, "cut")[0]
    url = f"/repeats/{row['id']}/pauses"
    for wrong, why in (([[.5, 99]], "inside the repeat"), ([[.2, .6], [.5, .9]], "overlap"),
                       ([[0, 2.]], "whole step")):
        r = web.put(url, json={"who": "AA", "pauses": wrong})
        assert r.status_code == 400 and why in r.json()["detail"]
    ok(web.put(url, json={"who": "AA", "pauses": [[.5, 1.5]]}))
    [r] = [r for i, r in work.store.repeats(1, "cut") if i == row["id"]]
    assert r.step_times() == {1: pytest.approx(1.), 2: pytest.approx(2.)}
    assert not work.store.approval("cut")
    [first, *_] = ok(web.get("/videos/1/repeats", params={"job": "cut"}))
    assert first["pauses"] == [[.5, 1.5]]


def test_first_pieces_after_a_change_are_listed_apart(work, web):
    row = work.store.rows(1, "cut")[0]
    ok(web.patch(f"/repeats/{row['id']}", json={"setup": True, "who": "AA"}))
    s = ok(web.get("/jobs/cut/summary"))
    assert s["setup"] == 1 and s["normal"] == 5
    facts = {r[0].value: r[1].value for r in work.workbook("cut")["Method"].iter_rows()}
    assert facts["Setup and first pieces"].startswith("1 repeat of 4.0 s")


# ---- two studies side by side ----
def test_a_change_of_the_job_shows_what_it_brought_and_how_sure_that_is(work, web, capsys):
    work.store.save_job(sheet("cut", 2))
    repeats(work, 1, "cut", 1.5, start=200)
    work.rate("cut", RATED, "QA")
    c = ok(web.get("/compare", params={"before": "cut@1", "after": "cut"}))
    assert c["whole"]["before"] == pytest.approx(4.4) and c["whole"]["after"] == pytest.approx(3.3)
    assert c["whole"]["difference"] == pytest.approx(-1.1) and [s["name"] for s in c["steps"]] == [
        "Get", "Do"]
    assert cli.main(["compare", "cut@1", "cut", "--data", str(work.root)]) in (0, None)
    assert "-1.10" in capsys.readouterr().out
    assert web.get("/compare", params={"before": "cut@7", "after": "cut"}).status_code == 404


def test_the_same_job_under_two_conditions_can_be_compared(work, web):
    ok(web.patch("/videos/1", json={"who": "AA", "facts": {"shift": "early"}}))
    v = work.store.add_video(path="raw/3.mp4", sha256="3" * 64, fps=30, seconds=900,
                             camera="fixed", factory="F1", worker="W1", consent="C-001")
    repeats(work, v, "cut", 2.4)
    ok(web.patch(f"/videos/{v}", json={"who": "AA", "facts": {"shift": "night"}}))
    c = ok(web.get("/compare", params={"before": "cut#shift=early", "after": "cut#shift=Night"}))
    assert c["whole"]["difference"] == pytest.approx(.88)
    r = web.get("/compare", params={"before": "cut#mood=bad", "after": "cut"})
    assert r.status_code == 400 and "mood" in r.json()["detail"]
    facts = {r[0].value: r[1].value for r in work.workbook("cut")["Method"].iter_rows()}
    assert facts["Work shift"] == "early, night"


def test_times_from_a_stopwatch_come_in_and_never_mix_with_the_video(work, web, tmp_path, capsys):
    before = ok(web.get("/jobs/cut/summary"))["total"]
    order = {"who": "AA", "name": "old study", "text": "1;Do\n2,5;2,5\n2.7;2.4\n"}
    ok(web.post("/jobs/cut/stopwatch", json=order))
    assert "already" in web.post("/jobs/cut/stopwatch", json=order).json()["detail"]
    [w] = ok(web.get("/jobs/cut/stopwatch"))
    assert (w["name"], w["repeats"], w["who"]) == ("old study", 2, "AA")
    c = ok(web.get("/compare", params={"before": "cut~old study", "after": "cut"}))
    assert c["whole"]["before"] == pytest.approx(1.1 * (2.6 + 2.45))
    assert ok(web.get("/jobs/cut/summary"))["total"] == before
    for text, why in (("1,2\n2,x\n", "no time in seconds"), ("1\n2\n", "every step needs"),
                      ("1,2\n", "no row"), ("1,2\n2,-3\n", "no time in seconds")):
        r = web.post("/jobs/cut/stopwatch", json=order | {"name": "b", "text": text})
        assert r.status_code == 400 and why in r.json()["detail"], text
    (tmp_path / "w.csv").write_text("Get,Do\n1,2\n3,4\n", encoding="utf-8")
    cli.main(["stopwatch", "cut", str(tmp_path / "w.csv"), "--who", "AA", "--data",
              str(work.root)])
    assert "cut~w: 2 repeats, by AA" in capsys.readouterr().out


# ---- work at the same time ----
def test_a_machine_beside_the_person_is_a_lane_of_its_own(work, web):
    assert ok(web.get("/jobs/cut/lanes")) is None
    work.store.save_job(sheet("saw", beside="cut", lane="machine"))
    for i in range(4):
        work.store.add_repeat(1, "saw", Repeat(10. * i + 1, {1: 10. * i + 2, 2: 10. * i + 3}),
                              who="AA")
    c = ok(web.get("/jobs/saw/lanes"))
    assert [x["lane"] or x["job"] for x in c["lanes"]] == ["cut", "machine"]
    assert c["cycles"] == 4 and c["lanes"][1]["share"] < c["lanes"][0]["share"]


# ---- a whole line ----
def line(**more):
    return {"stations": [{"label": "A", "people": 1, "jobs": [{"job": "cut", "share": 1}]},
                         {"label": "B", "people": 1, "jobs": [{"job": "press", "share": .5},
                                                              {"job": "cut", "share": .5}]}]} | more


def test_a_line_is_worked_out_saved_approved_and_printed(work, web, tmp_path, capsys):
    b = ok(web.post("/lines/try", json=line(demand=900, shift=480, breaks=30, available=.9,
                                            good=.95)))
    assert b["takt"] == pytest.approx(60 * 450 * .9 * .95 / 900)
    assert b["slowest"] == "B" and b["stations"][1]["seconds"] == pytest.approx((3.3 + 2.2) / 2)
    ok(web.put("/lines/My line", json={"who": "AA", "content": line(takt=3.)}))
    ok(web.put("/lines/My line", json={"who": "AA", "content": line(takt=4.)}))
    [saved] = ok(web.get("/lines"))
    assert saved["name"] == "My line" and saved["content"]["takt"] == 4 and not saved["approved_by"]
    ok(web.post("/lines/My line/approve", json={"who": "QA"}))
    assert ok(web.get("/lines"))[0]["approved_by"] == "QA"
    ws = openpyxl.load_workbook(io.BytesIO(web.get("/lines/My line.xlsx").content)).active
    assert ws["A1"].value == "My line" and "QA" in ws["A2"].value
    text = PdfReader(io.BytesIO(web.get("/lines/My line.pdf").content)).pages[0].extract_text()
    assert "My line" in text and "QA" in text
    assert web.get("/lines/none.pdf").status_code == 404
    d = ["--data", str(work.root)]
    cli.main(["line", "--name", "My line", "--out", str(tmp_path / "l.pdf"), *d])
    assert "The slowest: B" in capsys.readouterr().out and (tmp_path / "l.pdf").exists()


def test_the_approval_of_a_line_ends_when_one_of_its_times_changes(work, web):
    ok(web.put("/lines/L", json={"who": "AA", "content": line()}))
    ok(web.post("/lines/L/approve", json={"who": "QA"}))
    work.rate("press", RATED | {"steps": {k: {"rating": 1.2, "allowance": .1} for k in "12"}}, "QA")
    assert ok(web.get("/lines"))[0]["approved_by"] is None
    assert "QA" not in (openpyxl.load_workbook(io.BytesIO(web.get("/lines/L.xlsx").content))
                        .active["A2"].value)


def test_a_step_can_try_another_station_on_paper(work, web):
    order = {"job": "press", "step": 2, "to": 0}
    was, b = (ok(web.post("/lines/try", json=line(moves=m))) for m in ([], [order]))
    gone = .5 * 3.3 / 2 * (3 / 3)
    moved = was["stations"][1]["seconds"] - b["stations"][1]["seconds"]
    assert 0 < moved == pytest.approx(b["stations"][0]["seconds"] - was["stations"][0]["seconds"])
    assert moved == pytest.approx(gone, abs=.1)
    assert sum(s["seconds"] for s in b["stations"]) == pytest.approx(
        sum(s["seconds"] for s in was["stations"]))
    work.store.save_job(sheet("press", 2, steps=[
        {"id": 1, "name": "Get", "ends": "x"}, {"id": 2, "name": "Do", "ends": "x", "after": [1]}]))
    repeats(work, 2, "press", 3., start=300)
    work.rate("press", RATED, "QA")
    r = web.post("/lines/try", json=line(moves=[order]))
    assert r.status_code == 400 and "has to come after step 1" in r.json()["detail"]


@pytest.mark.parametrize(("content", "why"), [
    ({}, "a line has stations"), ({"stations": [{"jobs": []}]}, "a line has stations"),
    (line(demand=10, shift=10, breaks=20), "longer than its breaks"),
    (line(available=2), "0.9 for 90%"),
    ({"stations": [{"jobs": [{"job": "cut", "share": .5}]}]}, "add up to 100%"),
    ({"stations": [{"people": 0, "jobs": [{"job": "cut"}]}]}, "above 0"),
    (line(moves=[{"job": "cut", "step": 9, "to": 0}]), "no step 9")])
def test_a_line_that_cannot_be_says_why(web, content, why):
    r = web.post("/lines/try", json=content)
    assert r.status_code == 400 and why in r.json()["detail"], r.text


# ---- settings, logo and the form of the firm ----
def picture():
    from PIL import Image
    f = io.BytesIO()
    Image.new("RGB", (40, 20), "red").save(f, "PNG")
    return f.getvalue()


def test_the_name_the_logo_and_the_paper_of_the_firm_are_on_the_sheet(work, web):
    plain = PdfReader(io.BytesIO(work.pdf("cut")))
    s = ok(web.put("/settings", json={"who": "AA", "company": "Example Ltd", "paper": "letter"}))
    assert s["company"] == "Example Ltd" and not s["logo"]
    assert ok(web.put("/settings/logo?who=AA", content=picture()))["logo"]
    r = web.put("/settings/logo?who=AA", content=b"no picture")
    assert r.status_code == 400 and "PNG" in r.json()["detail"]
    r = web.put("/settings/logo?who=AA", content=b"0" * 5_000_001)
    assert r.status_code == 400 and "5 MB" in r.json()["detail"]
    page = PdfReader(io.BytesIO(work.pdf("cut"))).pages[0]
    assert "Example Ltd" in page.extract_text() and len(page.images) == 1
    assert not plain.pages[0].images
    assert [round(float(x)) for x in page.mediabox[2:]] == [612, 792]
    assert not ok(web.put("/settings/logo?who=AA", content=b""))["logo"]


def test_an_excel_form_of_the_firm_is_filled_in(work, web):
    assert web.get("/jobs/cut/form.xlsx").status_code == 404
    book, f = openpyxl.Workbook(), io.BytesIO()
    book.active.append(["{job} by {rated_by}", "{mean_1}", "{standard_2}", "{mean_7}",
                        "=B1*2"])
    book.save(f)
    assert ok(web.put("/settings/form?who=AA", content=f.getvalue()))["form"]
    ws = openpyxl.load_workbook(io.BytesIO(web.get("/jobs/cut/form.xlsx").content)).active
    a, b, c, d, e = (x.value for x in ws[1])
    assert a == "cut by QA" and b == pytest.approx(2.1) and isinstance(c, float)
    assert d is None and e == "=B1*2"
    book.active["A2"], f = "{nonsense}", io.BytesIO()
    book.save(f)
    ok(web.put("/settings/form?who=AA", content=f.getvalue()))
    r = web.get("/jobs/cut/form.xlsx")
    assert r.status_code == 400 and "nonsense" in r.json()["detail"]
    assert web.put("/settings/form?who=AA", content=b"x").status_code == 400


# ---- the first steps ----
def test_the_tour_brings_a_made_up_video_and_its_job_only_once(tmp_path):
    w = Work(tmp_path / "data", encoder="tiny")
    web = TestClient(make_app(w), base_url="http://127.0.0.1")
    v = ok(web.post("/tour"))["video"]
    assert ok(web.post("/tour"))["video"] == v and len(w.store.videos()) == 1
    assert w.store.jobs() == ["made_up_box"] and w.store.video(v)["consent"] == "made up"
    w.store.close()


# ---- pictures of the end cues ----
def test_pictures_of_the_cues_come_from_blurred_copies_only(tmp_path):
    w = Work(tmp_path / "data", encoder="tiny")
    v = w.tour()
    w.store.add_repeat(v, "made_up_box", Repeat(1., {1: 2, 2: 3, 3: 4, 4: 5, 5: 6}), who="AA")
    w.show_cues("made_up_box", True, "AA")
    assert w.cue_pictures("made_up_box") == [], "nobody blurred this file"
    from stepclock.ingest import blur
    real, blur.made_by = blur.made_by, lambda f: "stepclock-blur/9"
    try:
        found = w.cue_pictures("made_up_box")
        assert [n for n, *_ in found][0].startswith("1. ") and len(found) == 5
        pages = PdfReader(io.BytesIO(w.pdf("made_up_box"))).pages
        assert sum(len(p.images) for p in pages) >= 1
    finally:
        blur.made_by = real
    w.store.close()


# ---- letters of other scripts ----
def test_a_font_of_this_computer_helps_with_letters_that_ours_cannot_draw(monkeypatch, tmp_path):
    monkeypatch.setattr(pdf, "FACES", ["Vera", "Bengali", "Devanagari"])
    monkeypatch.setattr(pdf, "ELSEWHERE", [tmp_path])
    monkeypatch.setattr(pdf, "OTHERS", ("only-in-this-test.ttf",))      # no real one has this name
    pdf.find_fonts("步")
    assert pdf.FACES == ["Vera", "Bengali", "Devanagari"]
    from pathlib import Path
    ours = next((Path(pdf.__file__).parent.parent / "fonts").glob("*Bengali*.ttf"))
    (tmp_path / pdf.OTHERS[0]).write_bytes(ours.read_bytes())
    monkeypatch.setattr(pdf, "FACES", ["Vera"])
    pdf.find_fonts("ক")
    assert pdf.FACES == ["Vera", pdf.OTHERS[0]] and not pdf.without_shape("ক")


# ---- the command line writes every kind of file ----
def test_the_command_writes_every_kind_of_file(work, tmp_path):
    d = ["--data", str(work.root)]
    for kind in ("xlsx", "pdf", "csv", "json", "html"):
        assert not cli.main(["sheet", "cut", "--out", str(tmp_path / f"s.{kind}"), *d])
        assert (tmp_path / f"s.{kind}").stat().st_size > 100
    assert json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))["job"] == "cut"
    assert zipfile.ZipFile(tmp_path / "s.xlsx").testzip() is None
    assert len(export.SHEETS) == 6
    mark = work.mark("cut")
    assert cli.main(["find", mark, *d]) in (0, None) and cli.main(["find", "X", *d]) == 1
