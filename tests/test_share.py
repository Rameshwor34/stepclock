"""A study that travels. What arrives has to be what left, or nothing at all."""
import csv
import io
import json
import shutil
import zipfile

import numpy as np
import pytest

from stepclock import cli, share
from stepclock.app.db import Store
from stepclock.app.work import Work
from stepclock.repeats import Repeat

JOB = "made_up_box"


@pytest.fixture
def work(study):
    study[0].store.approve_job(JOB, "QA")
    return study[0]


def test_a_study_goes_to_another_folder_and_is_the_same_there(work, tmp_path):
    about = share.pack(work, tmp_path / "s.zip")
    assert not about["left_out"] and "raw/box.mp4" in about["files"]
    share.unpack(tmp_path / "s.zip", tmp_path / "there")
    there = Work(tmp_path / "there", encoder="tiny")
    assert list(there.store.db.iterdump()) == list(work.store.db.iterdump())
    assert there.proxy_file(1).read_bytes() == work.proxy_file(1).read_bytes()
    assert there.workbook(JOB) and there.store.approved_by(JOB) == "QA"
    there.close()
    assert not list(work.incoming.glob("*.part")) and not list(tmp_path.glob("*.part"))


def test_without_videos_the_labels_still_open(work, tmp_path):
    share.pack(work, tmp_path / "s.zip", videos=False)
    with zipfile.ZipFile(tmp_path / "s.zip") as z:
        assert not [n for n in z.namelist() if n.endswith(".mp4")]
        times = list(csv.DictReader(io.StringIO(z.read("tables/times.csv").decode())))
    r = work.store.rows(1, JOB, approved=1)[0]
    first = [t for t in times if t["repeat"] == str(r["id"])]
    assert len(first) == 5 and float(first[0]["seconds"]) == pytest.approx(
        r["edges"][1]["seconds"] - r["edges"][0]["seconds"], abs=.001)


def change(file, name, data=None, rename=None):
    """The same zip with one file that differs, as a bad copy or a bad person would leave it."""
    new = file.with_name("bad.zip")
    with zipfile.ZipFile(file) as a, zipfile.ZipFile(new, "w") as b:
        for n in a.namelist():
            body = a.read(n)
            if n == "stepclock.json" and rename:
                about = json.loads(body)
                about["files"][rename] = about["files"].pop(name)
                body = json.dumps(about).encode()
            b.writestr(rename if rename and n == name else n, data if data and n == name else body)
    return new


@pytest.mark.parametrize("how, says", [
    ({"data": b"other"}, "changed or not whole"), ({"rename": "../evil.mp4"}, "outside"),
    ({"rename": "C:/evil.mp4"}, "outside"), ({"rename": "/etc/evil"}, "outside")])
def test_a_changed_file_leaves_nothing_behind(work, tmp_path, how, says):
    share.pack(work, tmp_path / "s.zip")
    bad = change(tmp_path / "s.zip", "raw/box.mp4", **how)
    with pytest.raises(ValueError, match=says):
        share.unpack(bad, tmp_path / "there")
    assert not (tmp_path / "there").exists() and not (tmp_path / "evil.mp4").exists()


def test_only_a_study_is_unpacked_and_only_into_an_empty_folder(work, tmp_path):
    (tmp_path / "x.zip").write_bytes(b"PK nothing")
    with pytest.raises(ValueError, match="not made by Stepclock"):
        share.unpack(tmp_path / "x.zip", tmp_path / "there")
    share.pack(work, tmp_path / "s.zip")
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "mine.txt").write_text("x")
    with pytest.raises(ValueError, match="other files"):
        share.unpack(tmp_path / "s.zip", tmp_path / "full")
    share.task(work, JOB, 1, tmp_path / "t.zip")
    with pytest.raises(ValueError, match="something else"):
        share.unpack(tmp_path / "t.zip", tmp_path / "there")


def test_a_model_from_research_data_stays_at_home(work, tmp_path):
    from stepclock.steps.dtw import Warp
    rows = np.random.default_rng(0).normal(size=(60, 4)).astype(np.float32)
    guide = Warp.train([(rows, [Repeat(1, {1: 3, 2: 5})])])
    guide.save(work.runs / "free.npz", ["C-1"])
    guide.save(work.runs / "bound.npz", ["IMPACT v1"])
    (work.runs / "broken.npz").write_bytes(b"x")
    about = share.pack(work, tmp_path / "s.zip")
    assert "runs/free.npz" in about["files"]
    assert [(x["file"], "research only" in x["why"]) for x in about["left_out"]] == [
        ("runs/bound.npz", True), ("runs/broken.npz", False)]


def test_every_table_can_be_taken_along_as_csv_without_the_pin(work, tmp_path):
    work.store.change_secret("pin", "hash-of-a-pin", "QA")
    files = share.write_tables(work.store, tmp_path / "csv")
    names = {f.stem for f in files}
    assert {"video", "job", "repeat", "edge", "approval", "log", "times", "setting"} <= names
    text = "".join(f.read_text(encoding="utf-8-sig") for f in files)
    assert "hash-of-a-pin" not in text
    said = (tmp_path / "csv" / "README.txt").read_text()
    assert all(n in said for n in names - {"number", "factory_exam", "dismissed"})
    with pytest.raises(ValueError, match="other files"):
        share.write_tables(work.store, tmp_path / "csv")


def test_a_second_person_labels_on_another_computer(work, tmp_path):
    video, truth = 1, [r for _, r in work.store.repeats(1, JOB, approved=1)][:2]
    share.task(work, JOB, video, tmp_path / "t.zip")
    with zipfile.ZipFile(tmp_path / "t.zip") as z:
        assert set(z.namelist()) == {"video.mp4", "stepclock.json"}
        inside = z.read("stepclock.json").decode()
        assert "synthetic" not in inside and "w1" not in inside, "no consent number, no worker"
    job, folder = share.open_task(tmp_path / "t.zip", tmp_path / "other")
    other = Store(folder / share.DB)
    with pytest.raises(ValueError, match="nothing is labelled"):
        share.answers(other, job)
    for r in truth:
        other.add_repeat(1, job, r, split="exam", round=2, who="BB")
    edge = other.rows(1, job, round=2)[0]["edges"][1]
    first = share.answers(other, job)
    assert share.take_answers(work.store, first) == {"job": JOB, "video": 1, "new": 2, "moved": 0}
    other.correct(edge["id"], edge["seconds"] + .05, "BB")
    again = json.loads(json.dumps(share.answers(other, job)))
    assert share.take_answers(work.store, again) == {"job": JOB, "video": 1, "new": 0, "moved": 1}
    assert share.take_answers(work.store, again)["moved"] == 0
    got = work.store.rows(1, JOB, round=2)
    assert len(got) == 2 and work.store.history(got[0]["id"], 1)[0]["who"] == "BB"
    with pytest.raises(ValueError, match="other steps|another video"):
        share.take_answers(work.store, first | {"video": "0" * 64})
    with pytest.raises(ValueError, match="no file with the answers"):
        share.take_answers(work.store, {"format": share.ANSWERS})
    other.close()


def test_the_commands_pack_unpack_and_carry_a_task(work, tmp_path, capsys):
    where = ["--data", str(work.root), "--encoder", "tiny"]

    def run(*words, code=0):
        assert cli.main([str(w) for w in words]) == code
        return capsys.readouterr()
    assert "s.zip" in run("pack", tmp_path / "s.zip", *where).out
    run("pack", tmp_path / "s.zip", *where, code=2)
    assert "stepclock app --data" in run("unpack", tmp_path / "s.zip", tmp_path / "new").out
    run("tables", tmp_path / "csv", *where)
    run("task", JOB, 1, "--out", tmp_path / "t.zip", *where)
    run("open-task", tmp_path / "t.zip", tmp_path / "other")
    s = Store(tmp_path / "other" / share.DB)
    s.add_repeat(1, JOB, work.store.repeats(1, JOB, approved=1)[0][1], split="exam", round=2,
                 who="BB")
    s.close()
    run("answers", JOB, "--out", tmp_path / "a.json", "--data", tmp_path / "other",
        "--encoder", "tiny")
    assert "New repeats: 1" in run("take-answers", tmp_path / "a.json", *where).out
    shutil.rmtree(tmp_path / "other")
