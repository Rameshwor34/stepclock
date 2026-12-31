"""The factory study from end to end, on made-up features: split, calibrate, open the exam once."""
import json
import math

import numpy as np
import pytest

from stepclock import cli
from stepclock.app.work import Work
from stepclock.factories import evaluate, load_split, split, two_people
from stepclock.repeats import Repeat
from stepclock.sheet import parse
from stepclock.synthetic import made_up_features

CODES = [f"factory_{i:03d}" for i in range(25)]
STEPS = 3


def test_the_paper_split_has_its_own_fixed_draw():
    groups = split(CODES)
    assert {k: len(v) for k, v in groups.items()} == {"tune": 3, "calibrate": 10, "exam": 12}
    assert sorted(sum(groups.values(), [])) == CODES and groups == split(CODES[::-1])
    assert len(split([f"f{i}" for i in range(28)])["exam"]) == 15
    for n in (17, 19, 22, 29):
        with pytest.raises(ValueError, match="18, or 23 to 28"):
            split([f"f{i}" for i in range(n)])
    with pytest.raises(ValueError, match="distinct"):
        split([*CODES[:24], CODES[0]])


def test_a_saved_paper_split_cannot_be_changed(tmp_path):
    groups = split(CODES)
    f = tmp_path / "s.json"
    f.write_text(json.dumps(groups))
    assert load_split(f) == groups
    groups["exam"][0], groups["tune"][0] = groups["tune"][0], groups["exam"][0]
    f.write_text(json.dumps(groups))
    with pytest.raises(ValueError, match="fixed rule"):
        load_split(f)


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    """One job with 3 steps in each of 23 factories: 10 labels to learn, then 4 to score."""
    codes = CODES[:23]
    groups = split(codes)
    work = Work(tmp_path_factory.mktemp("study"), encoder="tiny")
    for i, code in enumerate(codes):
        job = f"job_{i:02d}"
        work.store.save_job(parse({
            "job": job, "version": 1, "repeat_starts": "x",
            "steps": [{"id": k + 1, "name": f"S{k + 1}", "ends": "x"} for k in range(STEPS)]}))
        v = work.store.add_video(path=f"{i}.mp4", sha256=str(i), fps=30, seconds=300,
                                 camera="head", factory=code, worker="w1", consent="made up")
        x, truth = made_up_features(repeats=14, steps=STEPS, seed=i, noise=.5)
        np.save(work.feature_file(v), x)
        for n, r in enumerate(truth):
            kind = "exam" if code in groups["exam"] else "tune"
            work.store.add_repeat(v, job, r, split="learn" if n < 10 else kind, who="AA")
            if n >= 10 and kind == "exam":
                late = Repeat(r.start + .1, {k: t + .1 for k, t in r.ends.items()})
                work.store.add_repeat(v, job, late, split="exam", round=2, who="BB")
    return work, groups


@pytest.fixture(scope="module")
def calibrated(study):
    return evaluate(*study, "calibrate", 15, "abc", method="step model")


def test_the_method_is_fixed_before_the_exam(study):
    for wrong in (None, "plain average", "magic"):
        with pytest.raises(ValueError, match="method"):
            evaluate(*study, "calibrate", 15, "abc", method=wrong)


def test_calibration_sets_one_range_for_each_method(study, calibrated):
    ranges = {(r["labels"], r["method"]): r for r in calibrated["ranges"]}
    model = ranges[10, "step model"]
    assert model["kind"] == "doubt" and len(model["factories"]) == 10
    assert model["size"] == max(model["factories"].values())
    assert ranges[10, "matching"]["kind"] == "doubt"        # it says how sure it is, too
    assert not {"labelled means", "plain average"} & {m for _, m in ranges}     # they find no edge
    assert not study[0].store.runs("job_00")                                    # nothing was opened


def test_the_exam_needs_the_calibration_and_stays_closed_without_it(study, calibrated):
    work, groups = study
    for wrong in (None, calibrated | {"commit": "other"}, calibrated | {"rounds": 5},
                  calibrated | {"encoder": "vitl"}, calibrated | {"split": {}}):
        with pytest.raises(ValueError, match="calibrat"):
            evaluate(work, groups, "exam", 15, "abc", calibration=wrong)
    assert work.store._all("SELECT * FROM factory_exam") == []


def test_the_exam_waits_until_two_people_agree(study, calibrated):
    """Nothing is opened while one label is missing or two answers are far apart."""
    work, groups = study
    store = work.store
    job = next(j for j in store.jobs() if store.repeats(None, j, split="exam"))
    [last] = [x for x in store.repeats(None, job, split="exam", round=2)][-1:]
    video = store.repeat_row(last[0])["video"]
    edge = store.edges(last[0])[1]
    store.correct(edge["id"], edge["seconds"] + .9, "BB")
    with pytest.raises(ValueError, match="look again"):
        evaluate(work, groups, "exam", 15, "abc", calibration=calibrated)
    store.correct(edge["id"], edge["seconds"], "BB")
    store.remove_repeat(last[0])
    with pytest.raises(ValueError, match="look again"):
        evaluate(work, groups, "exam", 15, "abc", calibration=calibrated)
    store.add_repeat(video, job, last[1], split="exam", round=2, who="BB")
    assert store._all("SELECT * FROM factory_exam") == []


def test_a_job_on_which_people_never_agree_leaves_after_one_fix(tmp_path):
    """First the step sheet has to be made clearer. If that does not help, the job is out."""
    work = Work(tmp_path, encoder="tiny")
    sheet = {"job": "j", "version": 1, "repeat_starts": "x",
             "steps": [{"id": k, "name": f"S{k}", "ends": "x"} for k in (1, 2)]}
    work.store.save_job(parse(sheet))
    v = work.store.add_video(path="a.mp4", sha256="a", fps=30, seconds=300, camera="head",
                             factory="f", worker="w", consent="c")

    def label():
        for who, n, by in (("AA", 1, 0), ("BB", 2, .4)):
            for t in (0, 10, 20):
                work.store.add_repeat(v, "j", Repeat(t + by, {1: t + 4 + by, 2: t + 9 + by}),
                                      split="exam", who=who, round=n)
    label()
    with pytest.raises(ValueError, match="clearer"):
        two_people(work, "f", "j", v)
    work.store.save_job(parse(sheet | {"version": 2}))
    label()
    truth, alone, why = two_people(work, "f", "j", v)
    assert truth == [] and why["median"] == pytest.approx(.4) and why["job"] == "j"


def test_the_exam_reports_the_main_number_and_whether_the_ranges_hold(study, calibrated):
    work, groups = study
    # The file on disk is what counts, so take the way through JSON as the command does.
    from stepclock.factories import clean
    saved = json.loads(json.dumps(clean(calibrated)))
    result = evaluate(work, groups, "exam", 15, "abc", calibration=saved)
    summary = {(s["labels"], s["method"]): s for s in result["summary"]}
    s = summary[10, "step model"]
    assert s["jobs"] == 10 and s["misbooked_pct"]["factories"] == 10
    assert 0 <= s["ranges_hold"] <= 10 and s["found_pct"] > 90
    means = summary[1, "labelled means"]
    assert means["misbooked_pct"]["mean"] > 0 and means["edge_median"] is None
    assert means["ranges_hold"] is None and means["found_pct"] is None
    one = next(r for r in result["jobs"] if r["method"] == "step model" and r["labels"] == 10)
    assert 0 <= one["scores"]["range"]["inside"] <= 1
    assert one["scores"]["range"]["width_share"] > 0
    assert set(one["scores"]["by_person"]) == {"first person", "second person"}
    assert one["noise_floor"] == pytest.approx(.1)
    tests = result["five_tests"]
    assert tests["method"] == "step model" and tests["claim"] and result["left_out"] == []
    assert len(tests["tests"]) == 5 and tests["tests"][0]["verdict"] in ("passed", "failed")
    json.dumps(clean(result), allow_nan=False)
    # And the tables of the paper come out of the two files as they are saved.
    from stepclock import paper
    assert result["made_up"] and calibrated["made_up"]
    files = work.root / "exam.json", work.root / "calibrate.json"
    for f, r in zip(files, (result, calibrated)):
        f.write_text(json.dumps(clean(r), allow_nan=False))
    names = {f.name for f in paper.build(*files, work.root / "paper")}
    assert {"MADE-UP-results.md", "MADE-UP-figure-labels.pdf"} <= names
    with pytest.raises(ValueError, match="before"):
        evaluate(work, groups, "exam", 15, "abc", calibration=saved)


def test_the_first_plan_still_trains_shared_layers(tmp_path):
    """18 factories: ten of them teach the layers that all jobs share."""
    codes = CODES[:18]
    groups = split(codes)
    assert {k: len(v) for k, v in groups.items()} == {"learn": 10, "tune": 3, "exam": 5}
    work = Work(tmp_path, encoder="tiny")
    with pytest.raises(ValueError, match="missing learning factories"):
        evaluate(work, groups, "tune", 2, "abc")
    for i, code in enumerate(codes):
        job = f"job_{i:02d}"
        work.store.save_job(parse({
            "job": job, "version": 1, "repeat_starts": "x",
            "steps": [{"id": k, "name": f"S{k}", "ends": "x"} for k in (1, 2, 3)]}))
        v = work.store.add_video(path=f"{i}.mp4", sha256=str(i), fps=30, seconds=300,
                                 camera="head", factory=code, worker="w1", consent="made up")
        x, truth = made_up_features(repeats=14, steps=3, seed=i, noise=.5)
        np.save(work.feature_file(v), x)
        for n, r in enumerate(truth):
            work.store.add_repeat(v, job, r, split="learn" if n < 10 else "tune")
    with pytest.raises(ValueError, match="has no calibration"):
        evaluate(work, groups, "calibrate", 2, "abc")
    result = evaluate(work, groups, "tune", 2, "abc")
    methods = {r["method"] for r in result["jobs"]}
    assert {"shared", "edge detector", "labelled means", "step model"} <= methods
    assert len({r["factory"] for r in result["jobs"]}) == 3 and result["runs"] == {}
    assert all(math.isfinite(s["misbooked_pct"]["mean"]) for s in result["summary"]
               if s["method"] == "labelled means")


def test_the_command_reads_the_calibration_of_the_same_commit(study, calibrated, monkeypatch,
                                                              capsys, tmp_path):
    work, groups = study
    f = tmp_path / "factories.json"
    f.write_text(json.dumps(groups))
    monkeypatch.setattr("stepclock.app.work.git_commit", lambda: "abc")
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(cli.subprocess, "check_output", lambda *a, **k: "v1\n")
    args = ["benchmark", "--split", str(f), "--data", str(work.root), "--encoder", "tiny",
            "--dev", "cpu", "--rounds", "15"]
    assert cli.main([*args, "--part", "exam"]) == 2
    assert "calibrat" in capsys.readouterr().err
    seen = {}
    monkeypatch.setattr("stepclock.factories.evaluate",
                        lambda *a, **k: seen.update(k) or calibrated)
    assert cli.main([*args, "--part", "calibrate", "--method", "step model"]) == 0
    assert seen["method"] == "step model"
    assert "multiplier" in capsys.readouterr().out
    assert cli.main([*args, "--part", "exam"]) == 0
    assert seen["calibration"]["commit"] == "abc"
