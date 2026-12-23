import json

import numpy as np
import pytest

from stepclock.app.work import Work
from stepclock.factories import _cases, aggregate, load_split, split
from stepclock.sheet import load
from stepclock.synthetic import made_up_features


def test_split_is_fixed_and_cannot_be_reordered(tmp_path):
    names = [f"f{i}" for i in range(18)]
    groups = split(names)
    assert [len(part) for part in groups.values()] == [10, 3, 5]
    assert groups == split(names[::-1])
    path = tmp_path / "factories.json"
    path.write_text(json.dumps(groups))
    assert load_split(path) == groups
    groups["exam"][0] = groups["learn"][0]
    path.write_text(json.dumps(groups))
    with pytest.raises(ValueError, match="distinct"):
        load_split(path)


def test_factory_reservation_is_all_or_nothing(tmp_path):
    work = Work(tmp_path, encoder="tiny")
    store = work.store
    sheet = load("configs/jobs/made_up_box.yaml")
    store.save_job(sheet)
    v = store.add_video(path="a.mp4", sha256="abc", fps=30, seconds=400, camera="fixed",
                        factory="f1", worker="w1", consent="synthetic")
    x, truth = made_up_features(repeats=15)
    np.save(work.feature_file(v), x)
    for i, r in enumerate(truth):
        store.add_repeat(v, sheet.job, r, split="learn" if i < 10 else "exam")
    cases, *_ = _cases(work, {"exam": ["f1"]}, "exam")
    assert store.reserve_factories(["f1"], cases, "abc") == {sheet.job: 1}
    with pytest.raises(ValueError, match="before"):
        store.reserve_factories(["f2", "f1"], cases, "abc")
    assert store._all("SELECT factory FROM factory_exam") == [{"factory": "f1"}]
    with pytest.raises(ValueError, match="before"):
        store.open_exam(sheet.job)


COUNTS = {"misbooked_pct": 2, "found": 18, "of": 20, "false": 1}


def test_aggregation_preserves_unmeasurable_jobs():
    rows = [{"factory": factory, "job": "job", "labels": 10, "method": "step model",
             "scores": {"repeat_error_pct": 3, "edge_median": value, "inner_median": .2,
                        "edge_worst_tenth": .9, **COUNTS}}
            for factory, value in [("f1", .1), ("f2", float("nan"))]]
    [s] = aggregate(rows)
    assert s["edge_median"] is None and s["within_limits"] == 1
    assert s["inner_median"]["factories"] == 2
    assert (s["found_pct"], s["worst_job_found_pct"], s["false_per_100"]) == (90, 90, 5)
    assert s["ranges_hold"] is None             # no calibration was done for these


def test_the_table_says_whether_it_shows_the_typical_or_the_mean_job():
    def rows(first):
        return [{"factory": f, "job": "job", "labels": 10, "method": "step model",
                 "scores": {"repeat_error_pct": v, "edge_median": v, "inner_median": v,
                            "edge_worst_tenth": v, **COUNTS}}
                for f, v in [("f1", first), ("f2", 4.0)]]
    [s] = aggregate(rows(1.0))
    assert s["edge_median"]["kind"] == "typical" and s["edge_median"]["mean"] == pytest.approx(2)
    [s] = aggregate(rows(0.0))              # a perfect job has no logarithm
    assert s["edge_median"]["kind"] == "mean" and s["edge_median"]["mean"] == 2
