import numpy as np
import pytest

from stepclock.metrics.edges import f1, match, score
from stepclock.repeats import Repeat


def job(n=5, length=10.0, shift=0.0, late=None):
    return [Repeat(i * length + shift, {1: i * length + 4 + shift + (late or {}).get(1, 0),
                                        2: (i + 1) * length + shift + (late or {}).get(2, 0)})
            for i in range(n)]


def test_a_perfect_answer():
    s = score(job(), job())
    assert (s["found"], s["of"], s["false"]) == (5, 5, 0)
    assert s["repeat_error_pct"] == 0 and s["edge_median"] == 0


def test_the_sign_of_the_error_says_early_or_late():
    s = score(job(late={1: .4}), job())
    assert s["bias"] == {0: 0, 1: pytest.approx(.4), 2: 0}
    assert s["inner_median"] == pytest.approx(.4)


def test_missed_and_invented_repeats_are_counted():
    pred = job()[:3] + [Repeat(80, {1: 84, 2: 90})]
    s = score(pred, job())
    assert (s["found"], s["false"]) == (3, 1)


def test_one_guess_cannot_stand_for_two_repeats():
    assert match([Repeat(0, {1: 20})], job(2)) == [(0, 0)] or \
        match([Repeat(0, {1: 20})], job(2)) == [(0, 1)]


def test_an_odd_repeat_is_no_hit_and_no_false_alarm():
    truth = job()
    truth[2].kind = "odd"
    s = score(job(), truth)
    assert (s["found"], s["of"], s["false"]) == (4, 4, 0)


def test_repeat_time_runs_to_the_start_of_the_next_one():
    truth = [Repeat(0, {1: 8}), Repeat(10, {1: 18}), Repeat(20, {1: 28})]
    pred = [Repeat(0, {1: 8}), Repeat(11, {1: 18}), Repeat(20, {1: 28})]
    # 11 instead of 10, then 9 instead of 10. The last one has no next repeat.
    assert score(pred, truth)["repeat_error_pct"] == pytest.approx(10)


def test_a_missed_step_is_counted_and_not_hidden():
    pred = job()
    del pred[1].ends[1]
    s = score(pred, job())
    assert s["missed_steps"] == 1 and s["invented_steps"] == 0


def test_f1_counts_steps_that_overlap_enough():
    truth = np.repeat([1, 2], [10, 10])
    assert f1(truth, truth, .5) == 1
    assert f1(np.repeat([1, 2], [4, 16]), truth, .5) == pytest.approx(.5)


def test_nothing_found_gives_no_score_instead_of_a_crash():
    s = score([], job())
    assert s["found"] == 0 and np.isnan(s["edge_median"])


def test_all_steps_of_unmatched_repeats_count_in_the_rate():
    scores = score(job()[:4] + [Repeat(100, {1: 101})], job())
    assert scores["missed_per_100"] == 40
    assert scores["invented_per_100"] == 20


def test_a_step_time_that_is_always_wrong_cannot_hide():
    # Step 1 always ends 0.7 s late, so step 1 is too long and step 2 too short.
    truth = [Repeat(i * 10, {1: i * 10 + 4, 2: i * 10 + 6, 3: (i + 1) * 10}) for i in range(5)]
    pred = [Repeat(r.start, {**r.ends, 1: r.ends[1] + .7}) for r in truth]
    s = score(pred, truth)
    assert s["repeat_error_pct"] == 0 and s["edge_median"] == 0       # these two see nothing
    assert s["step_error_s"] == {1: pytest.approx(.7), 2: pytest.approx(-.7), 3: 0}
    assert len(s["step_offs"]) == s["found"]
    assert s["step_offs"][0] == {1: pytest.approx(.7), 2: pytest.approx(-.7), 3: 0}
    assert s["step_error_pct"] == {1: pytest.approx(17.5), 2: pytest.approx(-35), 3: 0}
    assert s["misbooked_pct"] == pytest.approx(7)                     # 0.7 of 10 seconds


def test_moving_a_whole_repeat_books_no_time_on_the_wrong_step():
    s = score(job(shift=.7), job())
    assert s["misbooked_pct"] == pytest.approx(0) and s["edge_median"] == pytest.approx(.7)


def test_repeats_with_a_missing_step_do_not_blur_the_step_times():
    pred = job()
    del pred[1].ends[1]
    assert score(pred, job())["misbooked_pct"] == pytest.approx(0)
    assert np.isnan(score([], job())["misbooked_pct"])
