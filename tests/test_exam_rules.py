"""What the exam asks for, and what it says about itself."""
import math

import numpy as np
import pytest

from stepclock import cli
from stepclock.app.work import Work
from stepclock.exam import MOST_MINUTES, _rank, _together, allowed, decide, share_range, wrong_steps
from stepclock.ready import LEAST, NEED, change_needs
from stepclock.repeats import Repeat
from stepclock.sheet import load
from stepclock.steps import RECIPE
from stepclock.synthetic import made_up_features

JOB = "made_up_box"
GOOD = {"found": 20, "of": 20, "false": 0, "repeat_error_pct": 1., "edge_median": .1,
        "inner_median": .1, "step_error_s": {1: 0., 2: 0.}, "step_error_pct": {1: 0., 2: 0.},
        "misbooked_pct": 1.}


# ---- the limits ----
def test_long_repeats_may_need_more_labelled_video():
    """Fifteen repeats of 130 seconds take 32 minutes, so 30 minutes would shut the exam out."""
    long = [Repeat(150 * n, {1: 150 * n + 130}) for n in range(15)]
    assert allowed(long) >= 15 * 130 / 60 > MOST_MINUTES
    assert allowed([Repeat(0, {1: 20})]) == MOST_MINUTES == allowed([])


def test_half_a_second_is_too_much_for_a_short_step():
    rows = decide(GOOD | {"edge_median": .4}, 1., 10, shortest=1.)
    assert rows[1] == "again" and dict((str(a), c) for a, _, c in rows[0])[
        "Step edge, median error"] == "again"
    assert decide(GOOD | {"edge_median": .4}, 1., 10, shortest=8.)[1] == "pass"
    assert decide(GOOD | {"edge_median": .45}, 1., 10, shortest=1.)[1] == "stop"


def test_a_step_that_is_more_than_10_percent_wrong_lowers_the_verdict():
    bad = GOOD | {"step_error_s": {1: 0., 2: -.7}, "step_error_pct": {1: 0., 2: -17.}}
    assert list(wrong_steps(bad)) and decide(bad, 1., 10)[1] == "again"
    tiny = GOOD | {"step_error_s": {1: 0., 2: -.04}, "step_error_pct": {1: 0., 2: -17.}}
    assert decide(tiny, 1., 10)[1] == "pass"            # 0.04 s is below what a label can say


def test_the_range_of_a_share_is_known():
    """Wilson's range, against a table: 8 of 10 lies between 49% and 94%."""
    low, high = share_range(8, 10)
    assert (low, high) == (pytest.approx(.490, abs=.002), pytest.approx(.943, abs=.002))
    assert share_range(20, 20)[1] == pytest.approx(1) and share_range(20, 20)[0] < .9


# ---- the choice of the method ----
def test_time_on_the_wrong_step_decides_before_the_edges():
    one = _together([GOOD | {"misbooked_pct": 9., "edge_median": .10}])
    two = _together([GOOD | {"misbooked_pct": 2., "edge_median": .12}])
    assert _rank(two) < _rank(one)
    lost = _together([GOOD | {"found": 15, "misbooked_pct": 0.}])
    assert _rank(two) < _rank(lost)                     # a missed repeat is still the worst


# ---- a study that is ready ----
@pytest.fixture(scope="module")
def ready_study(tmp_path_factory):
    work = Work(tmp_path_factory.mktemp("exam"), encoder="tiny")
    work.store.save_job(load("configs/jobs/made_up_box.yaml"))
    x, truth = made_up_features(repeats=40, seed=3, noise=.6)
    rng = np.random.default_rng(0)
    for i in (1, 2):
        v = work.store.add_video(path=f"{i}.mp4", sha256=str(i), fps=30, seconds=len(x) / 7.5,
                                 camera="head" if i == 1 else "fixed", factory="f1", worker="w1",
                                 consent="synthetic")
        np.save(work.feature_file(v), x + .4 * rng.normal(size=x.shape).astype(np.float32))

    def label(video, repeats, split, round=1):
        for r in repeats:
            work.store.add_repeat(video, JOB, r, split=split, who="me", round=round)
    label(1, truth[:5], "learn")
    label(1, truth[5:9], "tune")
    label(2, truth[5:15], "exam")
    label(2, truth[5:10], "exam", 2)
    return work, truth


def test_fewer_repeats_can_be_asked_for_and_the_report_says_so(ready_study):
    work, _ = ready_study
    assert not work.ready(JOB)["ready"]
    for wrong in (NEED | {"exam": 7}, NEED | {"learn": 2.5}, {"learn": 5}, NEED | {"x": 9}):
        with pytest.raises(ValueError, match="at least"):
            change_needs(work, JOB, wrong, "me")
    assert LEAST["exam"] == 8
    change_needs(work, JOB, {"learn": 5, "tune": 4, "exam": 10, "second": 5}, "me")
    state = work.ready(JOB)
    assert state["ready"] and state["fewer"], state


def test_the_command_asks_for_the_name_of_the_job(ready_study, monkeypatch, capsys):
    work, _ = ready_study
    args = ["exam", JOB, "--data", str(work.root), "--encoder", "tiny", "--rounds", "5"]
    monkeypatch.setattr("builtins.input", lambda q: "yes")
    assert cli.main(args) == 1 and "stays closed" in capsys.readouterr().out
    assert not [r for r in work.store.runs(JOB) if r["kind"] == "exam"]


@pytest.fixture(scope="module")
def opened(ready_study):
    work, truth = ready_study
    change_needs(work, JOB, {"learn": 5, "tune": 4, "exam": 10, "second": 5}, "me")
    return work, truth, work.exam(JOB, rounds=30)


def test_the_report_says_how_the_labels_of_the_exam_were_made(opened):
    _, _, report = opened
    assert "Fewer repeats than usual" in report and "Labels of the exam: 10 repeats by me" in report
    assert "in 1 sittings" in report or "in 1 sitting" in report


def test_the_exam_keeps_its_model_and_a_changed_report_is_named(opened):
    work, _, report = opened
    run = next(r for r in work.store.runs(JOB) if r["kind"] == "exam")
    assert (work.runs / run["file"]).exists() and run["scores"]["recipe"] == RECIPE
    assert work.exam_report(JOB).strip() == report.strip()
    file = next(work.runs.glob(f"{JOB}*.md"))
    whole = file.read_text("utf-8")
    file.write_text(whole.replace("version 1", "version 9"), "utf-8")
    assert "changed" in work.exam_report(JOB).splitlines()[0].lower()
    file.write_text(whole, "utf-8")


def test_a_finished_run_cannot_be_changed_in_the_file(opened):
    import sqlite3
    work, *_ = opened
    with pytest.raises(sqlite3.DatabaseError):
        work.store.db.execute("UPDATE run SET scores = '{}' WHERE kind = 'exam'")
    work.store.db.rollback()


def test_the_sheet_says_whether_the_tested_model_made_the_times(opened):
    work, truth, _ = opened
    work.learn(JOB, None, 30)
    _, _, about, _ = work._report(JOB)
    assert "very model that the exam tested" in about["tested_model"]
    work.store.add_repeat(1, JOB, truth[20], split="learn", who="me")
    work.learn(JOB, None, 30)
    _, _, about, _ = work._report(JOB)
    assert "trained again after the exam" in about["tested_model"]


def why_unknown(work):
    return work._report(JOB)[2]["errors"]["why"]


def test_another_camera_or_an_older_recipe_leaves_the_error_unknown(opened, monkeypatch):
    work, *_ = opened
    work.learn(JOB, None, 30)
    guess = next(i for i, r in work.store.repeats(1, JOB, approved=0) if r.kind == "normal")
    work.store.review(guess, approved=1, who="me")
    said = why_unknown(work)
    assert "kind of camera" in said and "on the head" in said           # the exam saw a fixed one
    monkeypatch.setattr("stepclock.app.work.RECIPE", RECIPE + 1)
    work.learn(JOB, None, 30)
    guess = next(i for i, r in work.store.repeats(2, JOB, approved=0) if r.kind == "normal")
    work.store.review(guess, approved=1, who="me")
    assert "older way to find the edges" in why_unknown(work)


def test_minutes_that_nobody_has_do_not_break_the_limits():
    assert decide(GOOD, 1., 10, shortest=math.inf)[1] == "pass"
