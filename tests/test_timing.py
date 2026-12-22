import numpy as np
import pytest

from stepclock.metrics.bootstrap import by_factory
from stepclock.metrics.timing import (
    cycles_needed,
    measuring_error,
    precision,
    standard_time,
    summary,
)


def with_spread(share, n, mean=10.0):
    x = np.r_[np.full(n // 2, -1.0), np.full(n // 2, 1.0)]
    return mean + x / x.std(ddof=1) * share * mean


def test_repeats_needed_match_the_textbook_numbers():
    x = with_spread(.15, 40)
    assert cycles_needed(x) == 35
    assert precision(with_spread(.15, 10)) == pytest.approx(.093, abs=.001)
    assert precision(with_spread(.15, 20)) == pytest.approx(.066, abs=.001)


def test_standard_time_by_hand():
    # 20 s observed, worked at 110%, 12% allowance: 20 x 1.1 x 1.12
    assert standard_time(20, rating=1.1, allowance=.12) == pytest.approx(24.64)


def test_one_dropped_item_moves_the_mean_but_not_the_median():
    s = summary([10, 10, 10, 10, 60])
    assert s["mean"] == 20 and s["median"] == 10 and s["n"] == 5


def test_a_single_repeat_has_no_spread():
    s = summary([12.0])
    assert s["mean"] == 12 and s["spread_pct"] is None and s["needed"] is None


def test_random_error_shrinks_with_repeats_but_bias_stays():
    assert measuring_error(.4, .1, 4) == pytest.approx(.3)
    assert measuring_error(.4, .1, 10_000) == pytest.approx(.104)


def test_the_range_comes_from_whole_factories():
    # factory A has many jobs, all good. B and C have one bad job each.
    scores = {("A", f"j{i}"): 1.0 for i in range(20)} | {("B", "x"): 5.0, ("C", "x"): 6.0}
    r = by_factory(scores, rounds=2000, seed=0)
    assert r["mean"] == pytest.approx((20 * 1 + 5 + 6) / 22)
    assert r["low"] == pytest.approx(1) and r["high"] == pytest.approx(6)
    assert r["factories"] == 3
