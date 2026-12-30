"""The comparison of rules for the pause between two repeats. It must never read the exam."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from stepclock.app.work import Work
from stepclock.repeats import UNKNOWN, Repeat, row
from stepclock.sheet import parse

SPEC = importlib.util.spec_from_file_location("pause_rules", Path("scripts/pause_rules.py"))
rules = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rules)

# Repeats of 10 s, one of 6 s, with pauses of 4, 7 and 20 s
LABELS = [Repeat(0, {1: 5, 2: 10}), Repeat(14, {1: 19, 2: 24}), Repeat(31, {1: 34, 2: 37}),
          Repeat(57, {1: 62, 2: 67})]


def pauses(rule):
    y = rules.targets(LABELS, 600, rule)
    return [y[row(a.end):row(b.start)] for a, b in zip(LABELS, LABELS[1:])]


@pytest.mark.parametrize("rule, known", [
    ("half", [True, False, False]),         # up to half of the usual repeat, 5 s
    ("shortest", [True, False, False]),     # shorter than the shortest repeat, 6 s
    ("all", [True, True, True])])
def test_a_rule_calls_a_pause_background_or_leaves_it_open(rule, known):
    assert [set(p.tolist()) for p in pauses(rule)] == [{0} if k else {UNKNOWN} for k in known]


def test_the_rule_near_knows_the_second_beside_each_repeat():
    for p in pauses("near"):
        assert (p[:7] == 0).all() and (p[-7:] == 0).all()
    assert (pauses("near")[2][9:-9] == UNKNOWN).all()


def test_the_steps_are_the_same_under_every_rule():
    ys = [rules.targets(LABELS, 600, r) for r in rules.RULES]
    for y in ys[1:]:
        assert ((y > 0) == (ys[0] > 0)).all() and (y[y > 0] == ys[0][y > 0]).all()


def test_two_methods_are_compared_repeat_by_repeat():
    d = rules.paired({"a": 1.0, "b": 2.0, "c": 4.0}, {"a": 1.5, "b": 2.1, "c": 4.9})
    assert d["mean"] == pytest.approx(.5) and d["low"] < .5 < d["high"] and d["jobs"] == 3
    assert rules.paired({"a": 1.0}, {"a": 2.0})["low"] is None


def test_exam_labels_are_never_read(tmp_path, monkeypatch):
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(parse({"job": "box", "version": 1, "repeat_starts": "x",
                               "steps": [{"id": k, "name": "S", "ends": "x"} for k in (1, 2)]}))
    v = work.store.add_video(path="a.mp4", sha256="a", fps=30, seconds=300, camera="head",
                             factory="f", worker="w", consent="c")
    np.save(work.feature_file(v), np.zeros((900, 4)))
    for i, split in enumerate(["learn", "learn", "tune", "tune", "exam"]):
        r = Repeat(12.0 * i, {1: 12.0 * i + 4, 2: 12.0 * i + 9})
        work.store.add_repeat(v, "box", r, split=split, who="me")
    asked = []
    real = work.store.repeats
    monkeypatch.setattr(work.store, "repeats",
                        lambda *a, **k: asked.append(k.get("split")) or real(*a, **k))
    [(name, x, learn, test)] = rules.studies(work, ["box"])
    assert name == "box" and len(learn[0][1]) == 2 and len(test[0][1]) == 2
    assert set(asked) == {"learn", "tune"}
