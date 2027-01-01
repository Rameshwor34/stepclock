"""Finding a fault, the folder of the study, a PIN, and the rules for a new step sheet."""
import json
import sqlite3

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

import stepclock
from stepclock import cli, place
from stepclock.app import diary, house, pin
from stepclock.app.api import make_app
from stepclock.app.db import Store
from stepclock.app.export import _safe
from stepclock.app.trouble import KNOWN, explain, of_log
from stepclock.app.work import Work
from stepclock.repeats import Repeat
from stepclock.sheet import SheetError, load, new, parse
from stepclock.words import say

SHEET = {"job": "box", "version": 1, "repeat_starts": "a hand",
         "steps": [{"id": 1, "name": "Take", "ends": "it lies"},
                   {"id": 2, "name": "Close", "ends": "shut"}]}


def changed(step=None, **top):
    d = json.loads(json.dumps(SHEET)) | top
    d["steps"][1] |= step or {}
    return d


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path / "study", encoder="tiny")
    w.store.save_job(parse(SHEET))
    (w.raw / "a.mp4").write_bytes(b"video")
    w.store.add_video(path="raw/a.mp4", sha256="1" * 64, fps=30, seconds=900, camera="fixed",
                      factory="Fine Shirts", worker="Asha", consent="C-9")
    w.store.add_repeat(1, "box", Repeat(1, {1: 3, 2: 5}), who="AA")
    yield w
    w.close()


@pytest.fixture
def web(work):
    return TestClient(make_app(work), base_url="http://127.0.0.1", raise_server_exceptions=False)


# ---- a new step sheet ----
@pytest.mark.parametrize(("sheet", "said"), [
    (changed({"may_skp": True}), "Did you mean 'may_skip'"),
    (changed(odd_wen=["x"]), "Did you mean 'odd_when'"),
    (changed(colour="x"), "'colour' is not known"),
    (changed({"name": "take"}), "same name"),
    (changed({"may_skip": True}), "last step must mark the end"),
    (changed(job="con"), "Windows keeps the name con"),
    (changed(job="lpt3"), "Windows keeps"),
    (changed(job="a" * 61), "room for 60"),
    (changed({"name": "x" * 81}), "room for 80"),
    (changed({"ends": "x" * 301}), "room for 300"),
])
def test_a_new_sheet_is_refused_with_a_reason(sheet, said, web, tmp_path):
    with pytest.raises(SheetError, match=said):
        new(sheet)
    file = tmp_path / "s.yaml"
    file.write_text(yaml.safe_dump(sheet))
    with pytest.raises(SheetError, match=said):
        load(file)
    assert web.put(f"/jobs/{sheet['job']}", json=sheet).status_code == 400


def test_a_study_with_an_older_sheet_still_opens(work):
    """These rules are new. A sheet that was saved before them must not lock a study."""
    work.store.save_job(parse(changed({"name": "Take", "may_skip": True}, job="con")))
    assert work.store.job("con").steps[1].may_skip


# ---- text that Excel would run ----
@pytest.mark.parametrize("text", ["=1+1", "+1", "-1+1", "@SUM(A1)", "\t=1", "\r=1"])
def test_no_typed_text_becomes_a_formula(text):
    assert _safe(text) == " " + text and _safe("a" + text) == "a" + text


def test_initials_in_the_line_sheet_stay_text(work):
    from stepclock.line import balance, book, station
    work.store.approve_job("box", "=1+1")
    b = balance([station(work, "box", 1)])
    cells = [c.value for row in book(b).active.iter_rows() for c in row]
    named = [str(c) for c in cells if "=1+1" in str(c)]
    assert named and all(c.startswith(" ") or c[0].isalpha() for c in named), named


# ---- the diary and the report ----
def test_the_diary_and_the_report_hold_no_name(work, web):
    diary.begin(work.root)
    diary.error(ValueError(say("no file {name} in the data folder", name="Asha.mp4")), "test")
    try:
        raise RuntimeError("C:/Users/Asha/video.mp4")
    except RuntimeError as e:
        diary.error(e, "features")
    work.errors[1] = "Asha.mp4 is damaged"
    r = web.get("/report.txt")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    for private in ("Asha", "Fine Shirts", "C-9", str(work.root), "a.mp4"):
        assert private not in r.text, private
    for wanted in ("during=features", "RuntimeError", "test_house.py:", "torch", "videos: 1",
                   "no file {name}"):
        assert wanted in r.text, wanted


def test_an_error_inside_the_server_is_written_down_without_names(work, web, monkeypatch):
    diary.begin(work.root)
    monkeypatch.setattr(work, "summary", lambda job: 1 / 0)
    assert web.get("/jobs/box/summary").status_code == 500
    text = diary.file_of(work.root).read_text()
    assert "ZeroDivisionError" in text and "/jobs/{job}/summary" in text and "box" not in text


# ---- the errors that people meet most ----
@pytest.mark.parametrize(("text", "start"), [
    ("OSError: [Errno 28] No space left on device", "The disk is full"),
    ("sqlite3.OperationalError: database is locked", "Another program holds"),
    ("sqlite3.DatabaseError: database disk image is malformed", "The file with the labels"),
    ("PermissionError: [WinError 5] Access is denied: 'x'", "Stepclock may not write"),
    ("torch.OutOfMemoryError: CUDA out of memory. Tried", "There was too little memory"),
    ("OSError: [WinError 126] The specified module could not be found. Error loading c10.dll",
     "A part of PyTorch"),
    ("ModuleNotFoundError: No module named 'timm'", "A part of the installation"),
    ("FileNotFoundError: [Errno 2] No such file or directory: 'ffmpeg'", "ffmpeg is missing"),
    ("OSError: [WinError 10048] Only one usage of each socket address", "Another program uses"),
    ("httpx.ConnectError: [SSL: CERTIFICATE_VERIFY_FAILED]", "The connection did not work"),
    ("webview.errors.WebViewException", "Windows could not open the window"),
])
def test_a_common_error_gets_a_cause_and_a_next_step(text, start):
    said, last = of_log(f"Traceback (most recent call last):\n  File x\n{text}\n")
    assert said.startswith(start) and last == text


def test_an_unknown_error_is_not_explained_away():
    assert explain("something new") is None and len(KNOWN) >= 10
    assert of_log("") == (None, "")


# ---- the version ----
def test_a_build_names_its_commit_and_a_release_does_not(monkeypatch, capsys):
    stepclock.full_version.cache_clear()
    monkeypatch.setattr("stepclock.app.commit.git_commit", lambda: "abc1234+")
    assert stepclock.full_version() == f"{stepclock.__version__}+abc1234"
    stepclock.full_version.cache_clear()
    monkeypatch.setattr("stepclock.app.commit.git_commit", lambda: None)
    assert stepclock.full_version() == stepclock.__version__
    stepclock.full_version.cache_clear()
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0 and "torch" in capsys.readouterr().out


@pytest.mark.parametrize(("tag", "newer"), [("v0.10.0", True), ("v0.2.0", False),
                                            ("v0.1.9", False)])
def test_a_newer_version_is_looked_up_only_when_asked(tag, newer):
    asked = []

    def github(request):
        asked.append(request)
        return httpx.Response(200, json={"tag_name": tag})
    with httpx.Client(transport=httpx.MockTransport(github)) as c:
        found = house.newer(c)
    assert found["newer"] is newer and len(asked) == 1
    assert not asked[0].content and "stepclock/releases/latest" in str(asked[0].url)
    gone = httpx.MockTransport(lambda r: httpx.Response(404))
    with httpx.Client(transport=gone) as c:
        assert house.newer(c)["newer"] is False


# ---- where the study lies ----
@pytest.fixture
def elsewhere(tmp_path, monkeypatch):
    monkeypatch.setenv("STEPCLOCK_SETTINGS", str(tmp_path / "settings"))
    (tmp_path / "somewhere").mkdir()
    monkeypatch.chdir(tmp_path / "somewhere")
    return tmp_path


def test_a_command_from_another_folder_finds_the_last_study(elsewhere, capsys, work):
    assert cli.main(["list"]) == 2 and "no study" in capsys.readouterr().err
    assert not (elsewhere / "somewhere" / "data").exists()      # and none was begun
    assert cli.main(["list", "--data", str(work.root)]) == 0
    capsys.readouterr()
    assert cli.main(["list", "--json"]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)["jobs"][0]["repeats"] == 1 and str(work.root) in out.err


def test_the_study_in_the_present_folder_comes_first(elsewhere, work):
    place.remember(work.root)
    assert place.study(None, False) == work.root
    Store(elsewhere / "somewhere" / "data" / "labels" / "stepclock.sqlite").close()
    assert place.study(None, False) == place.Path("data")
    assert place.study("x", False) == place.Path("x")


def test_the_whole_study_moves_and_the_old_one_stays(elsewhere, work):
    (work.root / "open-8321.key").write_text("secret")
    new = house.move_to(work, str(elsewhere / "disk D" / "Stepclock"))
    assert place.chosen() == new and (new / "raw" / "a.mp4").read_bytes() == b"video"
    assert not list(new.glob("*.key"))                  # the key belongs to one start
    s = Store(new / "labels" / "stepclock.sqlite")
    assert len(s.repeats(1, "box")) == 1
    s.close()
    assert (work.root / "raw" / "a.mp4").exists()
    for wrong, said in ((work.root / "in", "outside"), ("relative", "whole path"),
                        (work.root.parent, "other files")):
        with pytest.raises(ValueError, match=said):
            house.move_to(work, str(wrong))


def test_the_window_opens_the_folder_that_was_chosen(elsewhere, monkeypatch):
    from stepclock.app import desktop
    place.choose(elsewhere)
    ran = []
    monkeypatch.setattr(desktop.window, "possible", lambda: False)
    monkeypatch.setattr(desktop.subprocess, "call", lambda c, **k: ran.append(c) or 0)
    desktop.main([])
    desktop.main(["--data", "mine"])
    assert ran[0][-3:-1] == ["--data", str(elsewhere)] and ran[1].count("--data") == 1


# ---- space, and what a stop leaves behind ----
def test_the_space_of_the_study_is_shown(work):
    u = house.used(work)
    assert u["raw"] == 5 and u["all"] > 5 and u["hour"] == 5 / .25
    name, _, text = house.space(work)
    assert name == "space" and "One hour of video needs" in text


def test_parts_that_belong_to_no_waiting_video_go(work):
    keep, gone = work.feat / "v0001.tiny.part000.npy", work.feat / "v0007.tiny.part000.npy"
    for f in (keep, gone):
        f.write_bytes(b"x")
    work.clear_parts()
    assert keep.exists() and not gone.exists()
    work.feature_file(1).write_bytes(b"x")
    work.clear_parts()
    assert not keep.exists()


def test_a_closed_study_lets_go_of_its_files(work):
    work.close()
    with pytest.raises(sqlite3.ProgrammingError):
        work.store.db.execute("SELECT 1")


def test_a_command_closes_the_study_that_it_opened(work, monkeypatch):
    seen = []
    real = Store.close
    monkeypatch.setattr(Store, "close", lambda self: seen.append(self) or real(self))
    cli.main(["retention", "--data", str(work.root), "--encoder", "tiny"])
    assert len(seen) == 1 and not cli.OPEN


# ---- the PIN ----
def test_approving_needs_the_pin_once_there_is_one(work, web, monkeypatch):
    monkeypatch.setattr(pin, "WAIT", 0)
    order = {"new": "2468", "who": "QA"}
    assert web.put("/pin", json=order).json()["pin"] is True
    yes = {"who": "AA", "sure": ["few", "unrated", "rating", "waiting"]}
    for headers in ({}, {"x-pin": "0000"}):
        r = web.post("/jobs/box/approve", json=yes, headers=headers)
        assert r.status_code == 403 and r.json()["pin"] is True
        r = web.post("/jobs/box/exam", headers=headers)
        assert r.status_code == 403
    assert work.store.approved_by("box") is None
    r = web.post("/jobs/box/approve", json=yes, headers={"x-pin": "2468"})
    assert r.status_code != 403
    assert web.put("/pin", json=order | {"new": ""}).status_code == 403     # not without it
    assert web.put("/pin", json=order | {"new": ""}, headers={"x-pin": "2468"}).status_code == 200
    assert web.post("/jobs/box/exam").status_code == 400                    # other reasons


def test_the_pin_is_kept_as_a_salted_hash_only(work):
    pin.change(work.store, None, "13579", "QA")
    everything = "\n".join(work.store.db.iterdump())
    assert "13579" not in everything
    first = work.store.setting("pin")
    pin.change(work.store, "13579", "13579", "QA")
    assert work.store.setting("pin") != first                               # another salt
    with pytest.raises(ValueError, match="4 to 64"):
        pin.change(work.store, "13579", "12", "QA")


def test_the_disk_protection_is_asked_only_on_windows(monkeypatch, tmp_path):
    from stepclock.features import bench
    monkeypatch.setattr(bench.sys, "platform", "linux")
    assert bench.protected(tmp_path) is None
    monkeypatch.setattr(bench.sys, "platform", "win32")

    class Said:
        def __init__(self, text):
            self.stdout = text
    for text, on in (("1\n", True), ("2\n", False), ("", None), ("0", None)):
        monkeypatch.setattr(bench.subprocess, "run", lambda *a, t=text, **k: Said(t))
        assert bench.protected(tmp_path) is on


# ---- the commands ----
def test_the_help_has_three_groups_and_hides_what_has_no_effect(capsys):
    for args in (["--help"], ["forget", "--help"], ["features", "--help"]):
        with pytest.raises(SystemExit):
            cli.main(args)
        out = capsys.readouterr().out
        if args[0] == "--help":
            assert out.index("Every day") < out.index("Check and repair") < out.index("Research")
        else:
            assert ("--batch" in out) is (args[0] == "features")


def test_a_command_answers_in_german(work, capsys):
    assert cli.main(["--in", "de", "ready", "nothing", "--data", str(work.root)]) == 2
    german = capsys.readouterr().err
    assert cli.main(["ready", "nothing", "--data", str(work.root)]) == 2
    assert german and german != capsys.readouterr().err
    assert cli.main(["ready", "box", "--json", "--data", str(work.root)]) == 1
    assert json.loads(capsys.readouterr().out)["job"] == "box"
