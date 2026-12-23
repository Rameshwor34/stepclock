"""Is the tool as good as the stopwatch? 'The means are within 5%' does not show that."""
import numpy as np
import pytest

from stepclock.pilot import agreement, t95


def test_student_t_is_right():
    for df, known in ((5, 2.0150), (10, 1.8125), (19, 1.7291), (39, 1.6849), (200, 1.6525)):
        assert t95(df) == pytest.approx(known, abs=2e-3)


def share_accepted(true_ratio, pairs, spread=.1, studies=2000):
    r = np.random.default_rng(3)
    watch = 20 * np.exp(r.normal(0, .1, (studies, pairs)))
    timed = watch * true_ratio * np.exp(r.normal(0, spread, (studies, pairs)))
    return np.mean([agreement(a, b)["proven_within_5_pct"] for a, b in zip(timed, watch)])


def test_a_tool_that_is_5_percent_wrong_is_rarely_accepted():
    # The old rule, 'the difference of the means is at most 5%', accepts it half the time.
    assert share_accepted(1.05, 40) < .07
    assert share_accepted(.95, 40) < .07


def test_a_right_tool_passes_with_40_cycles_and_often_fails_with_20():
    assert share_accepted(1.0, 40) > .8 > .5 > share_accepted(1.0, 20)


def test_the_range_is_calculated_from_pairs():
    r = agreement([10.1, 20.6, 15.3, 12.0], [10, 20, 15, 12])
    d = np.log([1.01, 1.03, 1.02, 1.0])
    half = 2.353 * d.std(ddof=1) / 2
    assert r["difference_pct"] == pytest.approx(100 * (np.exp(d.mean()) - 1))
    assert r["range_pct"] == [pytest.approx(100 * (np.exp(d.mean() + s * half) - 1), abs=.01)
                              for s in (-1, 1)]


def test_two_equal_lists_are_proven_and_one_pair_proves_nothing():
    assert agreement([10, 11, 12], [10, 11, 12])["proven_within_5_pct"]
    one = agreement([10], [10])
    assert one["range_pct"] is None and not one["proven_within_5_pct"]
