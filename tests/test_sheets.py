"""The numbers of a study in Excel, in the PDF and for other programs, with every choice that an
engineer can make."""
import shutil
import subprocess
import zipfile
from io import BytesIO

import numpy as np
import openpyxl
import pytest
from pypdf import PdfReader

from stepclock.app import export
from stepclock.app.pdf import report
from stepclock.app.work import Work
from stepclock.metrics.timing import like_before, t_for, trend, uneven, unusual
from stepclock.practice import parse
from stepclock.recordings import described, hints
from stepclock.repeats import Repeat, to_path
from stepclock.sheet import SheetError
from stepclock.sheet import parse as sheet_from
from stepclock.times import Case, Study, compare, step_statistics, study, whole_repeat

SHEET = sheet_from({"job": "press", "version": 1, "repeat_starts": "x", "steps": [
    {"id": 1, "name": "Load", "ends": "x"},
    {"id": 2, "name": "Press runs", "ends": "x"},
    {"id": 3, "name": "Change the box", "ends": "x", "may_skip": True},
    {"id": 4, "name": "Drive the screws", "ends": "x", "times": 4, "short": "Screws"}]})
PLAIN = {"steps": {"1": {"rating": 1.1, "allowance": .15, "value": "needed"},
                   "2": {"by": "machine", "allowance": 0, "value": "adds value"},
                   "3": {"rating": .9, "allowance": .15, "by": "walking", "value": "waste"},
                   "4": {"rating": 1.05, "allowance": .12}}}
FULL = PLAIN | {
    "pieces": 2.5, "unit": "metres", "unsure": .05, "confidence": .9, "within": .1,
    "time_unit": "TMU", "takt": 30, "videos": {"1": {"1": 1.3, "4": 1.2}, "2": {"1": .8}},
    "extra": [{"job": "new_box", "pieces": 50, "seconds": 90., "range": 5.}]}
ERRORS = {"offs": [{1: .2, 2: -.1, 4: .1}, {1: .3, 2: -.2, 3: .5, 4: -.1},
                   {1: .1, 2: -.1, 3: .4, 4: .2}],
          "share": {1: 1., 2: .5, 3: 1., 4: 0.}, "why": None, "hand": {1: .1, 3: -.2, 4: .05}}


def rows(n=14, seed=1):
    rng, out, t = np.random.default_rng(seed), [], 0.
    for i in range(n):
        start, ends = t, {}
        for k, long in ((1, 4.), (2, 10.), (3, 15.), (4, 6.)):
            if k == 3 and i % 5:
                continue
            t += long * float(np.exp(rng.normal(0, .15)))
            ends[k] = t
        out.append(Case(i + 1, Repeat(start, ends), f"w{1 + i // 7}", 1 + i // 7))
        t += 2
    return out


def through_office(tmp_path, book):
    """Without the stored results, so that LibreOffice has to work every formula out."""
    book.known, known = {}, book.known
    book.save(tmp_path / "s.xlsx")
    book.known = known
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/office", "--headless",
                    "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir",
                    str(tmp_path / "out"), str(tmp_path / "s.xlsx")], check=True,
                   capture_output=True, timeout=120)
    return openpyxl.load_workbook(tmp_path / "out" / "s.xlsx", data_only=True)


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice to compute formulas")
@pytest.mark.parametrize("entered", [PLAIN, FULL, PLAIN | {"middle": "median"},
                                     PLAIN | {"middle": "trimmed", "confidence": .99}])
@pytest.mark.parametrize("errors", [None, ERRORS])
def test_each_formula_carries_its_result_and_gives_it_again(tmp_path, entered, errors):
    """A phone and a mail preview show the stored results. Excel works them out once more."""
    method = {"practice": parse(entered, SHEET), **({"errors": errors} if errors else {})}
    book = export.workbook(SHEET, rows(), method, "RP on 2026-12-31")
    worked_out = through_office(tmp_path, book)
    book.save(tmp_path / "s.xlsx")
    formulas = openpyxl.load_workbook(tmp_path / "s.xlsx")
    stored = openpyxl.load_workbook(tmp_path / "s.xlsx", data_only=True)
    n = 0
    for ws in formulas:
        for cell in (c for row in ws for c in row):
            if not (isinstance(cell.value, str) and cell.value.startswith("=")):
                continue
            a, b = (w[ws.title][cell.coordinate].value for w in (stored, worked_out))
            where = f"{ws.title} {cell.coordinate} {cell.value}"
            if isinstance(b, int | float):
                assert a == pytest.approx(b, rel=1e-4, abs=1e-6), where
            else:
                assert (a or "") == (b or ""), where
            n += 1
    assert n > 60


def test_the_line_about_the_approval_goes_when_somebody_changes_a_blue_cell(tmp_path):
    if not shutil.which("soffice"):
        pytest.skip("needs LibreOffice to compute formulas")
    for n, (cell, value, ok) in enumerate((("H8", 1.1, True), ("H8", 1.2, False),
                                           ("I11", .2, False), ("O10", .5, False),
                                           ("J13", 9, False))):
        (tmp_path / str(n)).mkdir()
        book = export.workbook(SHEET, rows(), {"practice": parse(PLAIN, SHEET)}, "RP")
        book.worksheets[0][cell] = value
        said = through_office(tmp_path / str(n), book).worksheets[0]["A2"].value
        assert ("Approved by RP" == said) is ok and ("CHANGED" in said) is not ok, cell


def test_only_the_blue_cells_can_be_changed_by_accident():
    book = export.workbook(SHEET, rows(), {"practice": parse(PLAIN, SHEET)}, None)
    one = book.worksheets[0]
    assert all(ws.protection.sheet and not ws.protection.password for ws in book)
    assert not one["H8"].protection.locked and not one["Q8"].protection.locked
    assert one["J8"].protection.locked and one["D8"].protection.locked
    lists = [v.formula1 for v in one.data_validations.dataValidation]
    assert len(lists) == 2 and "walking" in lists[0]


def test_a_printed_sheet_has_headings_pages_a_date_and_an_owner():
    book = export.workbook(SHEET, rows(), {"mark": "AB12C-D34EF", "company": "Himal Works",
                                           "paper": "letter"}, None)
    two = book.worksheets[1]
    assert two.print_title_rows == "$1:$1" and "&P" in two.oddFooter.right.text
    assert "AB12C-D34EF" in two.oddFooter.left.text and two.page_setup.paperSize == 1
    assert book.properties.creator == "Himal Works" and "press" in book.properties.title
    assert book.worksheets[0]["M7"].comment.text.startswith("The true standard time lies")
    pdf = PdfReader(BytesIO(report(SHEET, rows(), {"mark": "AB12C-D34EF", "company": "Himal Works",
                                                   "paper": "letter"}, None, "de")))
    assert pdf.metadata.author == "Himal Works" and pdf.trailer["/Root"]["/Lang"] == "de"
    assert float(pdf.pages[0].mediabox.width) == 612
    assert "HIMAL" not in pdf.pages[0].extract_text() and "Himal Works" in (
        pdf.pages[0].extract_text())


def test_the_pdf_shows_every_repeat_and_the_choices():
    method = {"practice": parse(FULL, SHEET), "hints": ["Look here"], "exam_text":
              "# Exam\n\n| step | off |\n|---|---|\n| Load | 0.1 |\n\nDone"}
    text = " ".join("\n".join(p.extract_text() for p in PdfReader(BytesIO(
        report(SHEET, rows(), method, "RP"))).pages).split())
    for want in ("Every repeat", "TMU", "metres", "90% confidence", "lies between", "Look here",
                 "once in 50 pieces", "may be off by 5%", "Screws", "off"):
        assert want in text, want
    assert "|" not in text


# ---- the counting ----
def test_a_fast_and_a_slow_worker_can_be_rated_apart():
    slow = [Repeat(20. * i, {1: 20. * i + 12 + .1 * (i % 3)}) for i in range(6)]
    quick = [Repeat(20. * i, {1: 20. * i + 8 + .1 * (i % 3)}) for i in range(6)]
    one = sheet_from({"job": "a", "version": 1, "repeat_starts": "x",
                      "steps": [{"id": 1, "name": "A", "ends": "x"}]})
    plain = {"steps": {"1": {"rating": 1, "allowance": 0}}}
    apart = parse(plain | {"videos": {"1": {"1": 10 / 12.1}, "2": {"1": 10 / 8.1}}}, one)
    videos = [1] * 6 + [2] * 6
    a = step_statistics(one, slow + quick, practice=parse(plain, one), videos=videos)[0]
    b = step_statistics(one, slow + quick, practice=apart, videos=videos)[0]
    assert b["standard"] == pytest.approx(10) and a["standard"] == pytest.approx(10.1)
    assert b["range"] < a["range"] / 5      # the pace explains nearly all of the difference
    with pytest.raises(ValueError, match="mean only"):
        parse(plain | {"videos": {"1": {"1": 1.1}}, "middle": "median"}, one)


def test_repeats_of_two_videos_are_no_neighbours():
    quick, slow = [4., 4.1, 3.9, 4., 4.1], [6., 6.1, 5.9, 6., 6.1]
    assert like_before(quick + slow) > .6
    assert like_before(quick + slow, [1] * 5 + [2] * 5) == 0


def test_the_range_holds_for_a_step_that_is_sometimes_slow():
    rng = np.random.default_rng(4)
    held, before = [], []
    for _ in range(3000):
        t = rng.lognormal(0, .5, 10)
        r = t_for(9) * t.std(ddof=1) / 10 ** .5
        held.append(abs(t.mean() - np.exp(.125)) <= r * uneven(t))
        before.append(abs(t.mean() - np.exp(.125)) <= r)
    assert np.mean(before) < .93 and np.mean(held) > .94


def test_other_levels_than_95_percent():
    assert [round(t_for(df, .9), 3) for df in (1, 2, 9, 30)] == [6.314, 2.92, 1.833, 1.697]
    assert [round(t_for(df, .99), 3) for df in (1, 2, 9, 30)] == [63.657, 9.925, 3.25, 2.75]
    st = study(SHEET, rows(), {"practice": parse(PLAIN, SHEET)})
    wide = parse(PLAIN | {"confidence": .99, "within": .03}, SHEET)
    a, b = (whole_repeat(SHEET, st.normal, practice=p) for p in (st.practice, wide))
    assert b["range"] > a["range"] and b["needed"] > a["needed"] and b["standard"] == a["standard"]


def test_the_allowance_can_be_shown_in_its_parts():
    p = parse({"parts": {"personal": .05, "fatigue": .04, "delay": .02},
               "steps": {"1": {"rating": 1.}, "2": {"by": "machine", "allowance": 0},
                         "3": {"rating": 1.}, "4": {"rating": 1., "allowance": .2}}}, SHEET,
              everything=True)
    assert [p.rule(k).allowance for k in (1, 2, 3, 4)] == [.11, 0, .11, .2]
    said = dict((str(a), str(b)) for a, b in export.method_facts(SHEET, {"practice": p}, None))
    assert said["The allowance is made of"] == "personal needs 5%, fatigue 4%, delays 2%"
    with pytest.raises(ValueError, match="personal"):
        parse({"parts": {"luck": .1}}, SHEET)


def test_work_that_comes_once_in_many_pieces_is_added():
    p, more = parse(PLAIN, SHEET), parse(PLAIN | {"pieces": 2, "extra": FULL["extra"]}, SHEET)
    normal = study(SHEET, rows(), {}).normal
    a, b = whole_repeat(SHEET, normal, practice=p), whole_repeat(SHEET, normal, practice=more)
    assert b["standard"] == a["standard"] and b["added"] == pytest.approx(90 / 50 * 2)
    assert b["minutes_per_piece"] == pytest.approx((a["standard"] + 3.6) / 60 / 2)


def test_the_rating_of_the_engineer_can_be_unsure():
    p = parse(PLAIN | {"unsure": .1}, SHEET)
    s = step_statistics(SHEET, study(SHEET, rows(), {}).normal, practice=p)
    assert s[1]["with_rating"] == pytest.approx(s[1]["range"])          # a machine is not rated
    assert s[0]["with_rating"] == pytest.approx(np.hypot(s[0]["range"], .1 * s[0]["standard"]))


def test_what_two_labellings_by_hand_differ_by_is_part_of_the_range():
    normal = study(SHEET, rows(), {}).normal
    a, b = (whole_repeat(SHEET, normal, errors=e, practice=parse(PLAIN, SHEET))["range"]
            for e in (ERRORS | {"hand": {}}, ERRORS | {"hand": {1: 3.}}))
    assert b > a + 1


# ---- what a careful reader would ask ----
def test_unusual_times_are_named_and_stay_in_the_mean():
    assert unusual([4, 4.1, 3.9, 4, 12, None, 4.05]) == [4]
    assert unusual([4, 4, 4, 4, 4, 4.05]) == [] and unusual([1, 9]) == []


def test_work_that_gets_slower_is_noticed():
    starts = [10. * i for i in range(20)]
    rng = np.random.default_rng(0)
    steady = [8 + rng.normal(0, .3) for _ in starts]
    tired = [t + i * .15 for i, t in enumerate(steady)]
    assert not trend(starts, steady, [1] * 20)["certain"]
    found = trend(starts, tired, [1] * 20)
    assert found["certain"] and found["change"] == pytest.approx(19 * .15, abs=.7)
    all_ = [Case(i, Repeat(s, {1: s + t}), "w1", 1) for i, (s, t) in enumerate(zip(starts, tired))]
    one = sheet_from({"job": "a", "version": 1, "repeat_starts": "x",
                      "steps": [{"id": 1, "name": "A", "ends": "x"}]})
    said = " ".join(hints(study(one, all_, {}), all_, {1: {"experience": "month"}}))
    for want in ("got slower", "one day", "less than a month"):
        assert want in said, want


def test_the_conditions_of_a_video_are_checked():
    assert described({"day": "2026-12-31", "tool": " drill ", "light": ""}) == {
        "day": "2026-12-31", "tool": "drill"}
    for bad in ({"day": "yesterday"}, {"experience": "guru"}, {"name": "Ram"}):
        with pytest.raises(ValueError):
            described(bad)


def test_a_pause_inside_a_repeat_belongs_to_no_step():
    r = Repeat(0, {1: 4, 2: 20}, pauses=((6., 14.),))
    assert r.step_times() == {1: 4, 2: 8}
    y = to_path([r, Repeat(20, {1: 24, 2: 30})], 300)
    assert set(y[50:100]) == {-100} and y[40] != 2 or y[31] == 2


def test_before_and_after_with_the_range_of_the_difference():
    plain = parse(PLAIN, SHEET)
    a = Study(SHEET, study(SHEET, rows(), {}).normal, practice=plain)
    faster = [Repeat(r.start, {k: r.start + (t - r.start) * .8 for k, t in r.ends.items()})
              for r in a.normal]
    c = compare(a, Study(SHEET, faster, practice=plain))
    assert c["whole"]["difference"] == pytest.approx(-.2 * c["whole"]["before"], rel=1e-3)
    assert [r["name"] for r in c["steps"]] == [s.name for s in SHEET.steps]
    same = compare(a, a)
    assert same["whole"]["difference"] == 0 and not same["certain"]


# ---- through the program ----
@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path / "data", encoder="tiny")
    w.store.save_job(SHEET)
    for v in (1, 2):
        w.store.add_video(path=f"{v}.mp4", sha256=str(v), fps=30, seconds=900, camera="fixed",
                          factory="f", worker=f"w{v}", consent="C", facts={
                              "day": f"2026-12-0{v}", "shift": "early" if v == 1 else "late"})
    for c in rows():
        w.store.add_repeat(c.video, "press", c.repeat, who="RP")
    w.rate("press", PLAIN, "RP")
    return w


def test_a_second_person_checks_what_the_first_one_approved(work):
    with pytest.raises(ValueError, match="approved first"):
        work.check("press", "QA")
    made = work.approve("press", "RP")
    with pytest.raises(ValueError, match="somebody else"):
        work.check("press", "rp ")
    assert "QA on 20" in work.check("press", "QA")
    assert "QA on 20" in work.summary("press")["checked_by"]
    kept = openpyxl.load_workbook(work.approved_file(made, "xlsx")).worksheets[0]
    assert "Checked by QA" in kept["C2"].value
    work.store.review(3, note="look", who="RP")
    assert work.summary("press")["checked_by"]              # a remark changes no time
    work.store.review(3, kind="odd", who="RP")
    assert work.summary("press")["checked_by"] is None


def test_a_printed_sheet_leads_back_to_its_data(work):
    mark = work.mark("press")
    work.approve("press", "RP")
    assert work.mark("press") == mark
    e = work.store.edges(1)[1]
    work.store.correct(e["id"], e["seconds"] + .1, "RP")
    assert work.mark("press") != mark
    found = work.find(mark.lower())
    assert len(found) == 1 and "approved by RP" in found[0] and work.find("XXXXX-XXXXX") == []
    assert work.file_name("press", "pdf").startswith("press_v1_draft_20")


def test_the_result_for_other_programs(work):
    work.approve("press", "RP")
    d = work.as_data("press")
    assert d["format"] == "stepclock-times/1" and d["approved_by"] == "RP"
    assert d["standard_s"] == pytest.approx(sum(s["standard_s"] for s in d["steps"]))
    table = work.as_csv("press").splitlines()
    assert len(table) == 6 and table[1].startswith("press,1,RP,1,Load,14,")


def test_the_form_of_a_firm_is_filled(work, tmp_path):
    book = openpyxl.Workbook()
    ws = book.active
    ws.append(["{mean_1}", "Job {job}, v{version}", "=A1*2", "{mean_9}"])
    book.save(tmp_path / "form.xlsx")
    out = work.fill_form("press", tmp_path / "form.xlsx").active
    assert out["A1"].value == pytest.approx(work.as_data("press")["steps"][0]["mean_s"])
    assert out["B1"].value == "Job press, v1" and out["C1"].value == "=A1*2"
    assert out["D1"].value is None
    ws["A2"] = "{means_1}"
    book.save(tmp_path / "form.xlsx")
    with pytest.raises(ValueError, match="means_1"):
        work.fill_form("press", tmp_path / "form.xlsx")


def test_times_from_a_stopwatch_stand_beside_and_never_mix(work):
    text = "repeat;1;2;change the box;drive the screws\n1;5,1;10;;6\n2;5,3;10;15;6,2\n"
    work.add_stopwatch("press", "old study", text, "RP")
    assert work.summary("press")["normal"] == 14
    c = work.compare("press~old study", "press")
    assert c["steps"][0]["before"] == pytest.approx(5.2 * 1.1 * 1.15)
    for bad, words in (("1,2\n5,x\n", "no time"), ("1\n5\n", "every step"), ("1,2,4\n", "no row")):
        with pytest.raises(ValueError, match=words):
            work.add_stopwatch("press", "b", bad, "RP")
    with pytest.raises(ValueError, match="name already"):
        work.add_stopwatch("press", "old study", text, "RP")


def test_two_shifts_and_two_versions_can_be_compared(work):
    assert work.compare("press#shift=early", "press#shift=late")["whole"]["range"] > 0
    new = SHEET.as_dict() | {"version": 2}
    work.store.save_job(sheet_from(new))
    r = rows(3)[0].repeat
    work.store.add_repeat(1, "press", r, who="RP")
    c = work.compare("press@1", "press")
    assert c["whole"]["before"] > 0 and c["whole"]["range"] is None     # one repeat has no spread


def test_a_variant_with_another_order_counts_with_its_main_job(work):
    other = {"job": "press_b", "version": 1, "repeat_starts": "x", "variant_of": "press", "steps": [
        {"id": 1, "name": "Press runs", "ends": "x"}, {"id": 2, "name": "Load", "ends": "x"},
        {"id": 3, "name": "Drive the screws", "ends": "x"}]}
    work.store.save_job(sheet_from(other))
    work.approve("press", "RP")
    before = work.summary("press")["steps"][0]
    work.store.add_repeat(1, "press_b", Repeat(500, {1: 510, 2: 504 + 10, 3: 520}), who="RP")
    after = work.summary("press")
    assert after["approved_by"] is None and after["normal"] == 15
    assert after["steps"][0]["mean"] == pytest.approx((before["mean"] * 14 + 4) / 15, abs=1e-3)


def test_a_machine_beside_a_person_is_one_chart(work):
    lane = {"job": "press_oven", "version": 1, "repeat_starts": "x", "beside": "press",
            "lane": "oven", "steps": [{"id": 1, "name": "Heats", "ends": "x"}]}
    work.store.save_job(sheet_from(lane))
    assert work.side_by_side("press") is None
    for _, r in work.store.repeats(1, "press")[:3]:
        work.store.add_repeat(1, "press_oven", Repeat(r.start + 1, {1: r.start + 11}), who="RP")
    c = work.side_by_side("press")
    assert c == work.side_by_side("press_oven") and c["cycles"] == 3
    person, oven = c["lanes"]
    assert oven["bars"][0]["at"] == pytest.approx(1) and oven["busy"] == pytest.approx(10)
    assert person["share"] == pytest.approx(1) and 0 < oven["share"] < 1
    with pytest.raises(SheetError, match="lane needs a name"):
        sheet_from(lane | {"lane": ""})


def test_the_first_pieces_after_a_change_stand_apart(work):
    work.store.set_setup(1, True, "RP")
    s = work.summary("press")
    assert s["normal"] == 13 and s["setup"] == 1
    book = work.workbook("press")
    assert "setup" in [c.value for c in book.worksheets[1]["B"]]
    assert "Setup and first pieces" in [c.value for c in book.worksheets[3]["A"]]
    work.store.set_setup(1, False, "RP")
    assert work.summary("press")["normal"] == 14


def test_a_pause_leaves_the_time_of_its_step(work):
    r = work.store.repeats(1, "press")[1][1]
    id_ = work.store.repeats(1, "press")[1][0]
    long = r.step_times()[2]
    work.store.set_pauses(id_, [[r.ends[1] + 1, r.ends[1] + 4]], "RP")
    assert dict(work.store.repeats(1, "press"))[id_].step_times()[2] == pytest.approx(long - 3)
    with pytest.raises(ValueError, match="whole step"):
        work.store.set_pauses(id_, [[r.start, r.ends[1]]], "RP")
    with pytest.raises(ValueError, match="inside the repeat"):
        work.store.set_pauses(id_, [[r.start - 3, r.start + 1]], "RP")


def test_added_work_takes_the_time_of_that_day(work):
    box = {"job": "new_box", "version": 1, "repeat_starts": "x",
           "steps": [{"id": 1, "name": "Change", "ends": "x"}]}
    work.store.save_job(sheet_from(box))
    with pytest.raises(ValueError, match="no approved"):
        work.rate("press", PLAIN | {"extra": [{"job": "new_box", "pieces": 50}]}, "RP")
    work.store.add_repeat(1, "new_box", Repeat(700, {1: 790}), who="RP")
    p = work.rate("press", PLAIN | {"extra": [{"job": "new_box", "pieces": 50}]}, "RP")
    assert p.extra[0].seconds == pytest.approx(90 * 1.12) and p.extra[0].approved is None
    with pytest.raises(ValueError, match="itself"):
        work.rate("press", PLAIN | {"extra": [{"job": "press", "pieces": 50}]}, "RP")


def test_an_excel_file_is_still_a_sound_zip(work):
    f = BytesIO()
    work.workbook("press").save(f)
    with zipfile.ZipFile(f) as z:
        assert z.testzip() is None and "xl/charts/chart1.xml" in z.namelist()
