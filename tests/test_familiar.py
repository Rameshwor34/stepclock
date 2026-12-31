"""A model that learned one job must not fill the video of another one with repeats."""
import numpy as np
import pytest

from stepclock.app.work import UNLIKE, Work
from stepclock.repeats import Repeat
from stepclock.sheet import parse
from stepclock.steps.familiar import Familiar, another_job
from stepclock.synthetic import made_up_features


def test_repeats_of_the_job_are_familiar_and_those_of_another_are_not():
    x, truth = made_up_features(20, 5, seed=1)
    y, other = made_up_features(20, 5, seed=60)
    for labelled in (3, 10):
        know = Familiar([(x, truth[:labelled])])
        assert not any(know.strange(x, r) for r in truth[labelled:])
        assert all(know.strange(y, r) for r in other)
    far = np.random.default_rng(0).normal(size=x.shape[1]) * .5     # another camera
    assert not any(know.strange(x + far, r) for r in truth[10:])


def test_one_example_cannot_judge():
    x, truth = made_up_features(5, 3, seed=1)
    assert not Familiar([(x, truth[:1])]).strange(x[::-1], truth[3])


def test_half_of_them_strange_is_still_this_job():
    assert another_job([True, True, False]) and not another_job([True, False])
    assert not another_job([])


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    """Videos 1 and 3 show the job. Video 2 shows another one, and so does video 4, but there a
    person labelled one repeat of the job."""
    w = Work(tmp_path_factory.mktemp("two"), encoder="tiny")
    w.store.save_job(parse({"job": "a", "version": 1, "repeat_starts": "x", "steps": [
        {"id": k, "name": f"s{k}", "ends": "x"} for k in range(1, 5)]}))
    x, truth = made_up_features(24, 4, seed=1)
    y, other = made_up_features(16, 4, seed=60)
    for n, rows in enumerate((x, y, x[::1] + .1, y), 1):
        v = w.store.add_video(path=f"{n}.mp4", sha256=str(n), fps=30, seconds=len(rows) / 7.5,
                              camera="fixed", factory="f", worker="w", consent="made up")
        np.save(w.feature_file(v), rows.astype(np.float16))
    for r in truth[:8]:
        w.store.add_repeat(1, "a", r, split="learn", who="RP")
    w.store.add_repeat(4, "a", Repeat(other[0].start, other[0].ends), split="exam", who="RP")
    return w


@pytest.mark.parametrize("method", ["step model", "matching"])
def test_learning_leaves_a_video_of_another_job_alone_and_says_so(work, method):
    told = work.learn("a", method, rounds=80)
    assert not work.store.repeats(2, "a")       # matching finds nothing there to begin with
    assert told["not_this_job"] == ([2] if method == "step model" else [])
    assert len(work.store.repeats(1, "a")) > 20 and len(work.store.repeats(3, "a")) > 20
    marked = [r["reason"] for r in work.store.rows(4, "a", source="model")]
    assert (UNLIKE in marked) is (method == "step model")
    assert told["unlike"] == sum(r == UNLIKE for r in marked)
    assert UNLIKE not in [r["reason"] for r in work.store.rows(3, "a", source="model")]
