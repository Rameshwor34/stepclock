import sqlite3

import pytest

from stepclock.app import launch
from stepclock.app.db import Store
from stepclock.app.work import Work
from stepclock.repeats import Repeat
from stepclock.sheet import load


def study(path):
    s = Store(path)
    s.save_job(load("configs/jobs/made_up_box.yaml"))
    for n in (1, 2):
        s.add_video(path=f"raw/{n}.mp4", sha256=str(n), fps=30, seconds=60, camera="fixed",
                    factory="f", worker="w", consent=f"C-{n}")
        s.add_repeat(n, "made_up_box", Repeat(1, {k: 1 + k for k in range(1, 6)}), split="learn",
                     who="AA")
    return s


def consents(file):
    db = sqlite3.connect(file)
    try:
        return {c for c, in db.execute("SELECT consent FROM video")}
    finally:
        db.close()


def test_a_copy_can_replace_a_damaged_file(tmp_path):
    s = study(tmp_path / "a.sqlite")
    copy = s.backup()
    s.db.close()
    (tmp_path / "a.sqlite").write_bytes(copy.read_bytes())
    again = Store(tmp_path / "a.sqlite")
    assert len(again.repeats(None, "made_up_box")) == 2
    assert again.history(1, 0)[0]["who"] == "AA"


def test_nothing_new_makes_no_copy_and_only_the_newest_stay(tmp_path):
    s = study(tmp_path / "a.sqlite")
    first = s.backup(keep=3)
    assert s.backup(keep=3) is None
    for n in range(4):
        s.approve_job("made_up_box", f"P{n}")
        last = s.backup(keep=3)
    copies = sorted(s.backups.iterdir())
    assert len(copies) == 3 and last == copies[-1] and first not in copies


def test_a_damaged_file_never_pushes_out_a_good_copy(tmp_path, monkeypatch):
    s = study(tmp_path / "a.sqlite")
    good = s.backup(keep=1)
    s.approve_job("made_up_box", "RP")
    monkeypatch.setattr(s, "healthy", lambda: False)
    try:
        s.backup(keep=1)
        raise AssertionError("a damaged file must be reported")
    except ValueError as e:
        assert good.name in str(e)
    assert list(s.backups.iterdir()) == [good]


def test_forget_also_reaches_the_copies(tmp_path):
    s = study(tmp_path / "a.sqlite")
    s.backup()
    s.approve_job("made_up_box", "RP")
    s.backup()
    s.forget("C-1")
    copies = list(s.backups.iterdir())
    assert copies and all(consents(f) == {"C-2"} for f in copies)


def test_starting_the_page_makes_a_copy(tmp_path, monkeypatch):
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(load("configs/jobs/made_up_box.yaml"))
    monkeypatch.setattr(launch, "running", lambda port: None)

    class Started:
        started, page = True, ""
    monkeypatch.setattr(launch, "server", lambda work, port: Started())
    monkeypatch.setattr(launch, "run", lambda *_: None)
    launch.start(work, 1, False)
    assert len(list(work.store.backups.iterdir())) == 1


def test_opening_the_window_makes_a_copy_too(tmp_path, monkeypatch):
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(load("configs/jobs/made_up_box.yaml"))

    class Stopped:
        started, page = False, ""
        run = join = lambda *_: None

    monkeypatch.setattr(launch, "server", lambda work, port: Stopped())
    with pytest.raises(RuntimeError):
        launch.behind_window(work, 1)
    assert len(list(work.store.backups.iterdir())) == 1
