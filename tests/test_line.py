"""Several jobs as the stations of one line, against the time that the customer allows."""
import shutil
import subprocess

import openpyxl
import pytest

from stepclock import cli
from stepclock.app.work import Work
from stepclock.line import balance, book, station
from stepclock.repeats import Repeat
from stepclock.sheet import parse


def one(job, seconds, within=.5, people=1, approved="RP", value=None):
    return {"job": job, "seconds": seconds, "range": within, "people": people,
            "approved": approved, "value": value or {"not said": seconds}}


LINE = [one("cut", 40), one("press", 58, 3), one("weld", 90, 2, people=2), one("pack", 20)]


def test_the_slowest_station_sets_the_pace_of_the_line():
    b = balance(LINE)
    assert b["slowest"] == "press" and b["pieces_per_hour"] == pytest.approx(3600 / 58)
    assert b["people"] == 5
    # 208 s of work, and five people who each have 58 s
    assert b["balance"] == pytest.approx((40 + 58 + 90 + 20) / (5 * 58))
    assert b["maybe"] == []


def test_with_ranges_the_slowest_station_can_be_unsure():
    assert balance([one("a", 50, 4), one("b", 48, 1), one("c", 40, 1)])["maybe"] == ["b"]


def test_against_the_takt_each_station_fits_or_not_or_nobody_can_say():
    b = balance(LINE, takt=60)
    assert {s["job"]: s["fits"] for s in b["stations"]} == {
        "cut": "yes", "press": "cannot say", "weld": "yes", "pack": "yes"}
    assert balance(LINE, takt=54)["stations"][1]["fits"] == "no"
    assert b["least_people"] == 4                       # 208 / 60 = 3.5
    unknown = balance([one("cut", 40, None)], takt=60)
    assert unknown["stations"][0]["fits"] == "cannot say"


def test_nonsense_is_refused():
    for takt in (0, -1, float("nan")):
        with pytest.raises(ValueError, match="takt"):
            balance(LINE, takt=takt)
    with pytest.raises(ValueError, match="one station"):
        balance([])


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path / "data", encoder="tiny")
    for n, (job, long) in enumerate((("cut", 4), ("press", 6)), 1):
        w.store.save_job(parse({"job": job, "version": 1, "repeat_starts": "x", "steps": [
            {"id": 1, "name": "Get", "ends": "x"}, {"id": 2, "name": "Do", "ends": "x"}]}))
        v = w.store.add_video(path=f"{n}.mp4", sha256=str(n), fps=30, seconds=900, camera="fixed",
                              factory="f", worker="w1", consent="C")
        for i in range(4):
            t = 20. * i
            w.store.add_repeat(v, job, Repeat(t, {1: t + 1, 2: t + 1 + long + .1 * i}), who="RP")
    w.rate("press", {"pieces": 2, "steps": {"1": {"rating": 1, "allowance": .12},
                                           "2": {"by": "machine", "allowance": 0,
                                                 "value": "adds value"}}}, "RP")
    w.approve("press", "RP")
    return w


def test_a_station_counts_seconds_for_one_piece(work):
    s = station(work, "press", 1)
    assert s["seconds"] == pytest.approx((1.12 + 6.15) / 2)
    assert s["value"]["adds value"] == pytest.approx(6.15 / 2)
    assert s["approved"].startswith("RP on 20") and station(work, "cut", 1)["approved"] is None
    with pytest.raises(KeyError, match="weld"):
        station(work, "weld", 1)


def test_the_command_tells_it_and_says_what_is_only_a_draft(work, tmp_path, capsys):
    out = tmp_path / "line.xlsx"
    assert cli.main(["line", "cut", "press:2", "--takt", "5", "--out", str(out),
                     "--data", str(work.root)]) == 0
    text = capsys.readouterr().out
    assert "slowest: cut" in text and "cut is a draft" in text and "press is a draft" not in text
    ws = openpyxl.load_workbook(out)["Line"]
    assert len(ws._charts) == 1
    assert cli.main(["line", "cut:0", "--data", str(work.root)]) == 2


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice to compute formulas")
def test_the_formulas_follow_a_new_takt(tmp_path):
    b = book(balance(LINE, takt=60))
    b["Line"]["C3"] = 50                                # the planner tries another takt
    b.known = {}                                        # so LibreOffice works everything out
    b.save(tmp_path / "l.xlsx")
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/office", "--headless",
                    "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir",
                    str(tmp_path / "out"), str(tmp_path / "l.xlsx")], check=True,
                   capture_output=True)
    ws = openpyxl.load_workbook(tmp_path / "out" / "l.xlsx", data_only=True)["Line"]
    want = balance(LINE, takt=50)
    head = next(r for r in range(1, 20) if ws.cell(r, 1).value == "Station")
    col = {c.value: c.column for c in ws[head]}
    for n, s in enumerate(want["stations"], head + 1):
        assert ws.cell(n, col["Fits the takt"]).value == s["fits"]
        assert ws.cell(n, col["Load, %"]).value == pytest.approx(s["load"] * 100)
    named = {ws.cell(r, 1).value: ws.cell(r, 3).value for r in range(1, head)}
    assert named["Pieces per hour"] == pytest.approx(want["pieces_per_hour"])
    assert named["Balance of the line, %"] == pytest.approx(100 * want["balance"])
    assert named["People needed at least"] == want["least_people"]
