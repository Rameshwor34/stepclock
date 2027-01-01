"""The commands of research and repair, each run once as a person would, with small numbers."""
import csv
import io
import json
import sys
import types
import xml.etree.ElementTree as ET

import pytest

from stepclock import cli
from stepclock.app import window
from stepclock.demo import draw
from stepclock.metrics.curve import chart
from stepclock.sheet import load
from stepclock.steps import model


def run(*words, code=0):
    assert cli.main([str(w) for w in words]) == code


def test_the_whole_demo_ends_with_a_sheet_and_does_not_run_twice(tmp_path, capsys,
                                                                    monkeypatch):
    """With little learning. The container on GitHub runs it as a person gets it."""
    real = model._fit
    monkeypatch.setattr(model, "_fit", lambda net, rate, a, b, rounds, *more: real(
        net, rate, a, b, 5, *more))
    run("demo", "--data", tmp_path / "d")
    said = capsys.readouterr().out
    assert "5 of 5" in said and (tmp_path / "d" / "runs" / "made_up_box.xlsx").stat().st_size > 5000
    run("ready", "made_up_box", "--data", tmp_path / "d", "--encoder", "tiny", code=1)
    assert "made_up_box" in capsys.readouterr().out
    run("demo", "--data", tmp_path / "d", code=2)
    assert "earlier demo" in capsys.readouterr().err


def test_a_folder_with_letters_that_the_window_cannot_show_stops_nothing(tmp_path, monkeypatch):
    """Output that goes into a file or another program has only the letters of Western Europe."""
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    run("parts", "--out", tmp_path / "\u09b8\u09ae\u09df")
    out.flush()
    assert b"THIRD_PARTY.txt" in out.buffer.getvalue()


def test_the_label_curve_prints_a_table_and_draws_a_picture(tmp_path, capsys):
    run("curve", "--jobs", 1, "--rounds", 2, "--dev", "cpu", "--plot", tmp_path / "c.svg")
    table = capsys.readouterr().out
    assert "| Labelled repeats |" in table and table.count("\n|") >= 5
    ET.parse(tmp_path / "c.svg")
    run("curve", "--jobs", 0, code=2)


def test_the_picture_of_the_curve_shows_means_ranges_and_what_is_missing():
    rows = [[{"labels": n, "a<b": v, "other": .1} for n, v in ((3, 1.), (5, .5), (10, x))]
            for x in (.2, float("inf"))]
    svg = ET.fromstring(chart(rows))
    text = "".join(svg.itertext())
    assert "a<b" in text and "over 2 jobs" in text and text.count("x") >= 1
    circles = [e for e in svg.iter() if e.tag.endswith("circle")]
    assert len(circles) == 5                    # the sixth has no measurable error
    y = [float(c.get("cy")) for c in circles[:2]]
    assert y[0] < y[1]                          # a larger error is drawn higher


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    d = tmp_path_factory.mktemp("commands") / "d"
    run("job", "configs/jobs/made_up_box.yaml", "--data", d)
    truth = draw(d / "raw" / "a.mp4", repeats=4)
    run("add", "raw/a.mp4", "--consent", "C-1", "--camera", "fixed", "--factory", "f", "--worker",
        "w1", "--data", d, "--encoder", "tiny", "--sure", "--who", "AA")
    from stepclock.app.db import Store
    s = Store(d / "labels" / "stepclock.sqlite")
    for r in truth:
        s.add_repeat(1, load("configs/jobs/made_up_box.yaml").job, r, split="learn", who="AA")
    s.close()
    return d


def test_labels_of_a_private_study_are_never_packed_for_others(data, capsys):
    run("labels", "made_up_box", "--dataset", "C-1", "--data", data, "--encoder", "tiny", code=2)
    assert "registered public research clips" in capsys.readouterr().err
    assert not list((data / "runs").glob("*.labels.json"))


def test_a_split_of_factories_is_written_once(tmp_path, capsys):
    out = tmp_path / "s.json"
    run("split", *range(1, 19), "--out", out)
    found = json.loads(out.read_text())
    assert sum(len(v) for v in found.values() if isinstance(v, list)) >= 12
    run("split", *range(1, 19), "--out", out, code=2)


def test_the_margin_of_the_question_about_skipped_steps(data, capsys):
    where = ("--data", data, "--encoder", "tiny")
    run("skips", *where)
    assert "0 of these questions" in capsys.readouterr().out
    run("skips", "--use", 3, "--who", "AA", *where)
    assert "more than 3.0" in capsys.readouterr().out
    run("skips", "--use", 0, "--who", "AA", *where, code=2)


def test_the_limit_of_the_stopwatch_comparison_is_written_down_first(data, capsys):
    where = ("--data", data, "--encoder", "tiny")
    run("pilot", "made_up_box", 1, "--limit", 7, "--who", "AA", *where)
    assert "limit is 7%" in capsys.readouterr().out
    run("pilot", "made_up_box", 1, *where, code=2)
    assert "name the CSV file" in capsys.readouterr().err


def test_known_exam_repeats_can_be_given_back(data, capsys):
    run("retire-exam", "made_up_box", "--data", data, "--encoder", "tiny")
    assert "0 known exam repeats" in capsys.readouterr().out


def test_the_list_of_parts_is_written(tmp_path, capsys):
    run("parts", "--out", tmp_path)
    assert json.loads((tmp_path / "stepclock.cdx.json").read_text(encoding="utf-8"))["components"]
    assert "PyTorch" in (tmp_path / "THIRD_PARTY.txt").read_text(encoding="utf-8") or (
        "torch" in (tmp_path / "THIRD_PARTY.txt").read_text(encoding="utf-8"))


# ---- the window, with stand-ins for Windows ----
@pytest.fixture
def windows(monkeypatch):
    found = {}

    def open_key(root, path):
        if (root, path) not in found:
            raise OSError
        import contextlib
        return contextlib.nullcontext(found[root, path])
    reg = types.SimpleNamespace(HKEY_LOCAL_MACHINE="L", HKEY_CURRENT_USER="U", OpenKey=open_key,
                                QueryValueEx=lambda key, name: (key, 1))
    monkeypatch.setitem(sys.modules, "winreg", reg)
    monkeypatch.setattr(window.sys, "platform", "win32")
    monkeypatch.setattr(window.importlib.util, "find_spec", lambda name: object())
    return found


def test_a_window_needs_webview2(windows):
    place = rf"SOFTWARE\{window.WEBVIEW2}"
    assert not window.possible()
    windows["U", place] = "0.0.0.0"             # what an uninstalled one leaves behind
    assert not window.possible()
    windows["U", place] = "140.1"
    assert window.possible()


def test_every_command_has_a_test_or_a_reason():
    """These need a graphics card, the network, a camera data set or an open browser window."""
    later = {"app", "bench", "weights", "slim", "detector", "scout", "scan", "cameras", "selection",
             "benchmark", "features", "blur", "blur-again", "cover"}
    known = set(cli.parser()._subparsers._group_actions[0].choices)
    text = "\n".join(f.read_text(encoding="utf-8") for f in
                     __import__("pathlib").Path("tests").glob("test_*.py"))
    assert later <= known
    assert [c for c in sorted(known - later) if f'"{c}"' not in text] == []


def test_the_csv_of_a_pilot_is_an_ordinary_table(tmp_path):
    """The example in docs/PILOT.md can be read by any program."""
    from pathlib import Path
    block = Path("docs/PILOT.md").read_text(encoding="utf-8").split("```")[1::2]
    rows = [list(csv.reader(b.strip().splitlines()[1:])) for b in block if "," in b]
    assert all(len({len(r) for r in one}) == 1 for one in rows if one)
