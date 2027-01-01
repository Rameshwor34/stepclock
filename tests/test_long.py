"""Jobs whose repeats take minutes, done by several people who look and work differently."""
import itertools
import math

import numpy as np
import pytest

from stepclock import HZ, exam
from stepclock.repeats import Repeat
from stepclock.steps import long
from stepclock.steps.long import RATE, LongModel, best_order, suits
from stepclock.synthetic import made_up_features

STEPS = 4


def person(seed, repeats=1, slow=9):
    """Everybody does the same steps at another speed, in other clothes, with a rest around it."""
    x, truth = made_up_features(repeats=repeats, steps=STEPS, noise=.8, seed=5, spread=.01)
    r = np.random.default_rng(seed)
    edges = np.r_[0, [t for q in truth for t in (q.start, *q.ends.values())], len(x) / HZ]
    longer = np.diff(edges) * slow * np.exp(r.normal(0, .35, len(edges) - 1))
    at = np.r_[0, np.cumsum(longer)]
    rows = np.interp(np.arange(int(at[-1] * HZ)) / HZ, at, edges) * HZ
    x = x[np.minimum(rows.astype(int), len(x) - 1)] + r.normal(0, .6, (len(rows), x.shape[1]))
    out = []
    for i in range(repeats):
        t = at[1 + i * (STEPS + 1):][:STEPS + 1].tolist()
        out.append(Repeat(t[0], dict(enumerate(t[1:], 1))))
    return (x + r.normal(0, 1.2, x.shape[1])).astype(np.float32), out


@pytest.fixture(scope="module")
def model():
    runs = [(*person(s), True) for s in range(1, 7)]
    return LongModel.train(runs, STEPS, rounds=150)


def off(found, truth):
    return [abs(a - b) for f, t in zip(found, truth, strict=True)
            for a, b in zip([f.start, *f.ends.values()], [t.start, *t.ends.values()], strict=True)]


def test_a_new_person_is_timed_although_everybody_looks_different(model):
    errors = []
    for seed in range(20, 24):
        x, truth = person(seed)
        errors += off(model.repeats(x), truth)
    assert np.median(errors) < 1.5


def test_several_repeats_in_one_video_are_told_apart(model):
    x, truth = person(31, repeats=3)
    found = model.repeats(x)
    assert len(found) == 3 and np.median(off(found, truth)) < 2
    assert all(d > 0 for r in found for d in r.doubt.values())


def test_it_can_be_saved_and_loaded(model, tmp_path):
    x, _ = person(40)
    model.save(tmp_path / "a.long.pt", ["made-up"])
    again = LongModel.load(tmp_path / "a.long.pt")
    assert [r.ends for r in again.repeats(x)] == [r.ends for r in model.repeats(x)]
    assert again.trained_on == ["made-up"] and again.required == {1, 2, 3, 4}


@pytest.mark.parametrize("seed", range(6))
def test_the_best_order_is_the_one_that_trying_everything_finds(seed, monkeypatch):
    """Two steps, the second may be missing. Every way to cut eight rows into repeats."""
    monkeypatch.setattr(long, "SKIP", 1.)
    r = np.random.default_rng(seed)
    logp = np.log(r.dirichlet(np.full(3, .6), 8))
    usual, spread = np.log([2 / RATE, 3 / RATE]), np.array([.5, .5])

    def length(k, n):
        off = math.log(n / RATE) - usual[k - 1]
        return .5 * (off / spread[k - 1]) ** 2 + off

    def value(path):
        """path: one (step, repeat) for each row."""
        total, last = 0., None
        for (k, i), g in itertools.groupby(path):
            n = len(list(g))
            if k:
                total -= length(k, n)
                if k == 1 and (2, i) not in path:
                    total -= long.SKIP
            last = k, i
        assert last is not None
        return total + sum(logp[t, k] for t, (k, _) in enumerate(path))

    def ways(t, k, i):
        """What can follow a row of step k in repeat i."""
        if t == 8:
            yield ()
            return
        after = {(0, i), (1, i + 1)} | ({(1, i), (2, i)} if k == 1 else set()) | (
            {(2, i)} if k == 2 else set())
        for a in after:
            for rest in ways(t + 1, *a):
                yield (a, *rest)
    best = max(ways(0, 0, 0), key=value)
    path, i = [(0, 0)] * 8, 0
    for i, (a, ends) in enumerate(best_order(logp, usual, spread, {1}, 1.), 1):
        for k, e in ends.items():
            path[a:e] = [(k, i)] * (e - a)
            a = e
    assert value(tuple(path)) == pytest.approx(value(best))


def test_a_repeat_of_usual_length_costs_nothing():
    """Each step once paid for its length, also a usual one. Weak pictures then lost the repeat."""
    rows = 100
    likely = np.full((4 * rows, 5), .7 / 4)
    likely[:, 0] = .25
    for k in range(4):
        likely[k * rows:(k + 1) * rows, k + 1] = .3
    usual = np.full(4, math.log(rows / RATE))
    found = best_order(np.log(likely), usual, np.full(4, .25), {1, 2, 3, 4})
    assert found == [(0, {1: 100, 2: 200, 3: 300, 4: 400})]


def test_only_long_jobs_with_enough_labels_get_it():
    def repeats(n, seconds):
        return [Repeat(i * 1000., {1: i * 1000. + seconds}) for i in range(n)]
    assert suits(repeats(4, 60)) and not suits(repeats(4, 59)) and not suits(repeats(3, 300))


def test_the_exam_offers_it_for_a_long_job_and_the_tuning_repeats_decide(monkeypatch):
    from stepclock.sheet import parse
    monkeypatch.setattr(exam, "TRIES", 1)
    monkeypatch.setattr(exam, "FOLDS", 0)
    monkeypatch.setattr(exam, "SIZES", exam.SIZES[:1])
    sheet = parse({"job": "long", "version": 1, "repeat_starts": "x", "steps": [
        {"id": k, "name": f"S{k}", "ends": "x"} for k in range(1, STEPS + 1)]})
    part = ["learn"] * 5 + ["tune"] * 2 + ["exam"] * 2
    videos = []
    for seed, which in enumerate(part, 50):
        x, rs = person(seed, slow=5)
        videos.append({"x": x, "learn": [], "tune": [], "exam": [], "alone": True, which: rs})
    result = exam.run(videos, sheet, 100)
    assert set(result["tune"]) == {"matching", "step model", "long repeats"}
    assert result["chosen"] == min(result["tune"], key=lambda m: exam._rank(result["tune"][m]))
    mine, plain = result["exam"]["long repeats"], result["exam"]["plain average"]
    assert mine["found"] == 2 and mine["inner_median"] < plain["inner_median"] / 2


def test_learning_times_a_long_job_and_leaves_another_one_alone(tmp_path):
    """Everything between a label and a guess, also loading the saved model again."""
    from stepclock.app.work import Work
    from stepclock.sheet import parse
    w = Work(tmp_path, encoder="tiny")
    w.store.save_job(parse({"job": "a", "version": 1, "repeat_starts": "x", "steps": [
        {"id": k, "name": f"s{k}", "ends": "x"} for k in range(1, STEPS + 1)]}))
    other = np.repeat(made_up_features(4, STEPS, seed=60)[0], 9, 0)
    seen = [person(70, repeats=6), person(71, repeats=3), (other, [])]
    for n, (x, _) in enumerate(seen, 1):
        v = w.store.add_video(path=f"{n}.mp4", sha256=str(n), fps=30, seconds=len(x) / HZ,
                              camera="fixed", factory="f", worker="w", consent="made up")
        np.save(w.feature_file(v), x.astype(np.float16))
    for r in seen[0][1][:5]:
        w.store.add_repeat(1, "a", r, split="learn", who="RP")
    for again in (False, True):
        told = w.learn("a", rounds=150)
        assert told["method"] == "long repeats" and told["known_model"] is again
        found = [r for _, r in w.store.repeats(2, "a")]
        assert len(found) == 3 and np.median(off(found, seen[1][1])) < 3
        assert len(w.store.repeats(1, "a")) == 6 and not w.store.repeats(3, "a")


def test_labels_are_needed():
    with pytest.raises(ValueError, match="label"):
        LongModel.train([(np.zeros((80, 4)), [], True)], STEPS)
