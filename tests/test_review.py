"""Faults that a strict review of the whole program found on 30 December 2026.

Each test failed before its fix. The names say what has to stay true.
"""
import json
import subprocess
import threading

import numpy as np
import pytest

from stepclock import HZ
from stepclock import exam as exams
from stepclock.app.db import Store
from stepclock.app.work import Work
from stepclock.exam import run
from stepclock.features.extract import encoder, extract_video, frames
from stepclock.ingest.cut import make_proxy
from stepclock.ingest.probe import probe
from stepclock.ready import ready
from stepclock.repeats import Repeat, to_path
from stepclock.sheet import SheetError, load, parse
from stepclock.steps.model import StepModel
from stepclock.synthetic import made_up_features

SHEET = {"job": "a_job", "version": 1, "repeat_starts": "touch",
         "steps": [{"id": 1, "name": "A", "ends": "x"}, {"id": 2, "name": "B", "ends": "y"}]}
VIDEO = {"path": "raw/v.mp4", "fps": 30, "seconds": 60, "camera": "fixed", "factory": "f1",
         "worker": "w1"}


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


# ---- the clock of a video ----
def flash(out, late):
    """Black, then white 2 seconds after the first picture. The sound starts `late` s earlier."""
    ffmpeg("-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=5", "-f", "lavfi", "-i", "sine=d=6",
           "-vf", f"geq=lum='if(gte(T,2),235,16)':cb=128:cr=128,setpts=PTS+{late}/TB",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", out)


def first_white(path, start=0.0):
    return start + next(i for i, f in enumerate(frames(path, start)) if f.mean() > 120) / 15


@pytest.mark.parametrize("late", [0, .5])
@pytest.mark.parametrize("kind", ["mp4", "mkv"])
def test_a_late_first_picture_does_not_shift_labels_against_features(tmp_path, kind, late):
    """Phones often start the sound before the picture. A person labels on the viewing copy."""
    source, copy = tmp_path / f"a.{kind}", tmp_path / "copy.mp4"
    flash(source, late)
    make_proxy(source, copy)
    assert first_white(copy) == pytest.approx(2, abs=.04)
    assert first_white(source) == pytest.approx(first_white(copy), abs=.04)
    assert first_white(source, start=1.0) == pytest.approx(2, abs=.04)     # a later part too


def test_the_length_is_that_of_the_picture_and_not_of_the_sound(tmp_path):
    f = tmp_path / "a.mkv"          # this kind of file does not say how long the picture is
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=64x64:r=10:d=318", "-f", "lavfi", "-i", "sine=d=325",
           "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", f)
    assert probe(f).seconds == pytest.approx(318, abs=.2)
    out = extract_video(encoder("tiny", dev="cpu"), "tiny", f, tmp_path / "feat")
    assert len(np.load(out)) == pytest.approx(318 * HZ, abs=2)


# ---- damaged files ----
@pytest.fixture(scope="module")
def whole(tmp_path_factory):
    f = tmp_path_factory.mktemp("whole") / "whole.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=40", "-c:v", "libx264",
           "-movflags", "+faststart", f)
    return f.read_bytes()


def empty_study(tmp_path, content) -> Work:
    work = Work(tmp_path, encoder="tiny")
    (work.raw / "a.mp4").write_bytes(content)
    return work


ABOUT = {"consent": "C-001", "camera": "fixed", "factory": "f", "worker": "w"}


def test_a_video_that_was_only_half_copied_is_refused(tmp_path, whole):
    work = empty_study(tmp_path, whole[:len(whole) // 2])
    with pytest.raises(ValueError, match="only the first .* of 40 seconds"):
        work.add("raw/a.mp4", **ABOUT)
    assert not work.store.videos() and not list(work.proxy.iterdir())


def test_a_video_with_a_hole_is_refused(tmp_path, whole):
    """The program would fill the hole with a standing picture, and time that."""
    a, b = len(whole) // 3, len(whole) // 10
    work = empty_study(tmp_path, whole[:a] + bytes(b) + whole[a + b:])
    with pytest.raises(ValueError, match="pictures .* damaged"):
        work.add("raw/a.mp4", **ABOUT)
    assert not work.store.videos() and not list(work.proxy.iterdir())


def test_after_a_failed_copy_the_video_can_be_added_again(tmp_path, whole, monkeypatch):
    from stepclock.app import arrivals as module
    work = empty_study(tmp_path, whole)

    def full_disk(*a):
        raise ValueError("ffmpeg failed on a.mp4: No space left on device")
    with monkeypatch.context() as m:
        m.setattr(module, "make_proxy", full_disk)
        with pytest.raises(ValueError, match="viewing copy.*No space left"):
            work.add("raw/a.mp4", **ABOUT)
    assert work.add("raw/a.mp4", **ABOUT) == 1


# ---- labels ----
@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    s.save_job(parse(SHEET))
    s.v = s.add_video(sha256="f" * 64, consent="C-001", **VIDEO)
    return s


def label(s, start=1.0, video=None, **k):
    return s.add_repeat(video or s.v, "a_job", Repeat(start, {1: start + 2, 2: start + 5}),
                        **({"who": "me", "split": "exam"} | k))


def test_a_repeat_is_not_saved_twice(store):
    """A second click would count one repeat twice in the exam and in the standard time."""
    label(store)
    for again in (1.0, 4.0):
        with pytest.raises(ValueError, match="labelled already"):
            label(store, again)
    label(store, 6.0)                       # the next one begins where the first one ends
    label(store, 1.0, round=2)              # the second labelling of the same stretch
    assert len(store.repeats(store.v, "a_job")) == 2


def test_a_guess_cannot_be_approved_on_top_of_a_label(store):
    guess = store.add_repeat(store.v, "a_job", Repeat(1.1, {1: 3, 2: 6}), source="model", run=1)
    label(store)
    with pytest.raises(ValueError, match="labelled already"):
        store.review(guess, approved=1)
    assert len(store.repeats(store.v, "a_job", approved=1)) == 1


def test_a_moved_edge_may_not_reach_into_the_next_repeat(store):
    first = label(store)
    label(store, 6.0)
    with pytest.raises(ValueError, match="labelled already"):
        store.correct(store.edges(first)[-1]["id"], 8.0, "me")


@pytest.mark.parametrize("ends", [{1: 62, 2: 66}, {1: 3, 2: float("inf")}, {1: float("nan"), 2: 6}])
def test_an_edge_lies_inside_the_video(store, ends):
    with pytest.raises(ValueError, match="60"):
        store.add_repeat(store.v, "a_job", Repeat(1, ends), who="me")


def test_the_numbers_of_deleted_labels_are_never_used_again(store):
    """An opened exam and a model run remember numbers. New labels must not inherit them."""
    label(store)
    store.finish_exam(store.open_exam("a_job"), {"found": 1})
    store.add_run("a_job", "model", {"method": "matching", "videos": [store.v]}, [])
    store.forget("C-001")
    new = store.add_video(sha256="e" * 64, consent="C-002", **VIDEO)
    label(store, video=new)
    assert store.exam_seen_by_a_model("a_job") == []
    store.open_exam("a_job")


def test_an_exam_edge_moved_after_a_model_ran_is_marked(store):
    label(store)
    store.add_run("a_job", "model", {"method": "matching", "videos": [store.v]}, [])
    assert store.exam_seen_by_a_model("a_job") == []
    store.correct(store.edges(1)[1]["id"], 3.4, "me")
    assert store.exam_seen_by_a_model("a_job") == [1]


def test_moving_the_second_labels_onto_the_first_does_not_make_you_steady(store):
    label(store, 1.0)
    twice = label(store, 2.0, round=2)
    assert store.noise_floor("a_job") == 1
    for edge, t in zip(store.edges(twice), (1, 3, 6)):
        store.correct(edge["id"], t, "me")
    assert store.noise_floor("a_job") == 1


# ---- the exam ----
@pytest.fixture(scope="module")
def job():
    x, t = made_up_features(repeats=34, steps=3, seed=5, noise=.7)
    s = parse({"job": "m", "version": 1, "repeat_starts": "x",
               "steps": [{"id": k, "name": str(k), "ends": "x"} for k in (1, 2, 3)]})
    return x, t, s


def learned_from(monkeypatch, x, t, s, back=False):
    """What the exam gives to its methods while they learn and while one of them is picked."""
    seen, real = [], (exams.Warp.train, exams.StepModel.train, exams._score)
    monkeypatch.setattr(exams.Warp, "train", lambda runs, **k: seen.append(
        [a for a, _ in runs]) or real[0](runs, **k))
    monkeypatch.setattr(exams.StepModel, "train", lambda runs, *a, **k: seen.append(
        [a for a, _ in runs]) or real[1](runs, *a, **k))
    monkeypatch.setattr(exams, "_score", lambda videos, which, guess: which == "tune" and
                        seen.append([v["x"] for v in videos]) or real[2](videos, which, guess))
    parts = {"learn": t[:8], "tune": t[8:12], "exam": t[13:]}
    if back:
        parts = {"exam": t[:20], "learn": t[21:29], "tune": t[29:]}
    result = run([{"x": x, **parts}], s, rounds=60)
    monkeypatch.undo()
    return seen, result


@pytest.mark.parametrize("back", [False, True])
def test_nothing_of_the_exam_reaches_the_methods_before_it_opens(monkeypatch, job, back):
    """Not its labels, and not its pictures either: they moved the centre of the matching."""
    x, t, s = job
    other = x.copy()
    a, b = (0, t[19].end) if back else (t[13].start, 1e9)
    part = slice(round(a * HZ) + 1, min(len(x), round(b * HZ) - 1))
    other[part] = 5 * np.random.default_rng(0).normal(size=other[part].shape)
    (one, result), (two, _) = (learned_from(monkeypatch, y, t, s, back) for y in (x, other))
    # Two for each method: on all labels, and once for each part of them that takes a turn.
    assert len(one) == len(two) >= 4
    for p, q in zip(one, two):
        for m, n in zip(p, q):
            assert np.array_equal(m, n)
    assert result["exam"][result["chosen"]]["found"] >= 18


def test_a_crash_does_not_use_up_the_exam(store):
    """Nobody saw a result, so the same labels may be tried again. The report says so."""
    label(store)
    first = store.open_exam("a_job")
    assert store.open_exam("a_job") == first
    store.finish_exam(first, {"found": 1})
    with pytest.raises(ValueError, match="opened before"):
        store.open_exam("a_job")


def test_the_exam_records_the_labels_it_was_given(store):
    a = label(store)
    label(store, 10.0)                      # added while the methods were learning
    run_ = store.open_exam("a_job", [a])
    assert store.runs("a_job")[-1]["labels"] == [a] and run_


def test_learning_and_the_exam_do_not_run_twice_at_once(tmp_path):
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(parse(SHEET))
    inside, go = threading.Event(), threading.Event()
    real = work.store.job
    work.store.job = lambda job: (inside.set(), go.wait(10), real(job))[-1]
    t = threading.Thread(target=lambda: pytest.raises(ValueError, work.learn, "a_job"))
    t.start()
    assert inside.wait(10)
    for f in (work.learn, work.exam):
        with pytest.raises(ValueError, match="already"):
            f("a_job")
    go.set()
    t.join(10)
    assert not work.at_work()


# ---- a job with one step ----
def test_the_step_model_says_that_it_needs_two_steps():
    x, t = made_up_features(repeats=8, steps=1, seed=3)
    with pytest.raises(ValueError, match="matching"):
        StepModel.train([(x, to_path(t[:6], len(x)))], 1, rounds=1)


def test_a_job_with_one_step_is_timed_by_matching():
    x, t = made_up_features(repeats=30, steps=1, seed=4, noise=.4)
    s = parse({"job": "m", "version": 1, "repeat_starts": "x",
               "steps": [{"id": 1, "name": "All", "ends": "x"}]})
    r = run([{"x": x, "learn": t[:8], "tune": t[8:12], "exam": t[13:]}], s, rounds=5)
    assert r["chosen"] == "matching" and "step model" not in r["exam"]


# ---- step sheets that people type ----
@pytest.mark.parametrize("text", [
    "- a", "job: [a", "job: a\nversion: 1\nrepeat_starts: x\nsteps: 5",
    "job: a\nversion: 1\nrepeat_starts: x\nsteps: [{name: A, ends: x}]",
    "job: a\nversion: 1\nrepeat_starts: x\nsteps: [A, B]",
    "job: a\nversion: 1\nrepeat_starts: x\nsteps: [{id: 1, name: A, ends: x, may_skip: true}]",
    "job: a\nversion: 1\nrepeat_starts: x\nsteps: [{id: 1, name: A, ends: x, may_skip: 'no'}]",
    "job: a\nversion: true\nrepeat_starts: x\nsteps: [{id: 1, name: A, ends: x}]",
])
def test_a_wrong_step_sheet_gets_a_plain_answer(tmp_path, text):
    f = tmp_path / "job.yaml"
    f.write_text(text)
    with pytest.raises(SheetError):
        load(f)


def test_one_line_under_odd_when_stays_one_line(tmp_path):
    f = tmp_path / "job.yaml"
    f.write_text("job: a\nversion: 1\nrepeat_starts: x\nodd_when: a part drops\n"
                 "steps: [{id: 1, name: A, ends: x}]")
    assert load(f).odd_when == ("a part drops",)


# ---- the same footage in two files ----
def test_the_same_footage_may_not_be_learned_from_and_examined(tmp_path):
    x, t = made_up_features(repeats=40, steps=3, seed=5, noise=.7)
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(parse(SHEET | {"steps": [
        {"id": k, "name": str(k), "ends": "x"} for k in (1, 2, 3)]}))
    cut = round(t[10].start * HZ)
    noise = np.random.default_rng(1).normal(size=x.shape).astype(np.float32) * .02
    pieces = {"learn": x[:cut + 200], "copy": (x + noise)[cut - 300:cut + 900],
              "later": x[cut + 250:]}
    ids = {}
    for i, (name, part) in enumerate(pieces.items()):
        ids[name] = work.store.add_video(sha256=str(i) * 64, consent="C", **VIDEO | {
            "seconds": len(part) / HZ})
        np.save(work.feature_file(ids[name]), part)

    def add(video, split, first):
        work.store.add_repeat(video, "a_job", Repeat(first, {1: first + 2, 2: first + 3,
                                                             3: first + 4}), split=split, who="me")
    add(ids["learn"], "learn", 5)

    def row():
        return next(r for r in ready(work, "a_job")["rows"] if "footage" in r["name"])
    add(ids["later"], "exam", 5)
    assert row()["ok"]
    add(ids["copy"], "exam", 5)
    assert not row()["ok"] and f"video {ids['copy']}" in row()["tell"]


# ---- after a restart, and after a person withdraws ----
def test_a_restart_goes_on_with_the_features(tmp_path, whole):
    from fastapi.testclient import TestClient

    from stepclock.app.api import make_app
    work = empty_study(tmp_path, whole)
    id_ = work.add("raw/a.mp4", **ABOUT)
    with TestClient(make_app(Work(tmp_path, encoder="tiny")), base_url="http://127.0.0.1") as web:
        for _ in range(100):
            if web.get(f"/videos/{id_}").json()["state"] == "ready":
                break
            threading.Event().wait(.1)
        assert web.get(f"/videos/{id_}").json()["state"] == "ready"


def test_forget_takes_the_pictures_and_the_models_with_it(tmp_path, whole):
    work = empty_study(tmp_path, whole)
    id_ = work.add("raw/a.mp4", **ABOUT)
    v = work.store.video(id_)
    scout = tmp_path / "scout"
    scout.mkdir()
    mine = [scout / "a.jpg", scout / f"{v['sha256'][:24]}-tiny.tiny.npy",
            scout / f"{v['sha256'][:24]}.tiny.html", work.runs / "a_job.run0001.pt"]
    others = [scout / "b.jpg", work.runs / "a_job.run0002.pt"]
    for f in mine + others:
        f.write_bytes(b"x")
    x, t = made_up_features(repeats=3, steps=2, seed=1)
    m = StepModel.train([(x, to_path(t, len(x)))], 2, rounds=1)
    m.save(mine[-1], ["C-001", "C-002"])
    m.save(others[-1], ["C-002"])
    work.store.forget("C-001", work.files_of)
    assert not any(f.exists() for f in mine) and all(f.exists() for f in others)


def test_a_deleted_video_leaves_no_other_view_of_its_pictures(tmp_path, whole):
    """scripts/views.py keeps its features in a folder of their own."""
    work = empty_study(tmp_path, whole)
    v = work.add("raw/a.mp4", **ABOUT)
    views = tmp_path / "views"
    views.mkdir()
    for name in ("v0001.vitl+fit.npy", "v0001.vitl+fit.json", "v0001.vitl.part000.npy",
                 "v0002.vitl.npy"):
        (views / name).write_bytes(b"x")
    work.delete(v, "AA")
    assert [f.name for f in views.iterdir()] == ["v0002.vitl.npy"]
    work.store.close()


def test_deleted_labels_leave_no_trace_in_the_file(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    s.save_job(parse(SHEET))
    s.v = s.add_video(sha256="f" * 64, consent="C-001", **VIDEO | {"worker": "secretworker"})
    label(s, who="secretinitials")
    s.forget("C-001")
    s.db.close()
    raw = (tmp_path / "s.sqlite").read_bytes()
    assert b"secret" not in raw and json.dumps("a_job").encode() in raw
