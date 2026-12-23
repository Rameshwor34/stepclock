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


def test_the_range_by_hand():
    # Three factories with one job each: mean 4, spread sqrt(7), t for 2 degrees is 4.3027.
    r = by_factory({("A", "x"): 1.0, ("B", "x"): 5.0, ("C", "x"): 6.0})
    assert r["mean"] == pytest.approx(4)
    assert r["high"] - 4 == pytest.approx(4.3027 * np.sqrt(7 / 3)) == 4 - r["low"]
    assert (r["factories"], r["jobs"]) == (3, 3)


def test_many_jobs_in_one_factory_do_not_make_the_range_narrow():
    one = {("A", 0): 1.0, ("B", 0): 5.0, ("C", 0): 6.0}
    many = {(f, i): v for (f, _), v in one.items() for i in range(20)}
    a, b = by_factory(one), by_factory(many)
    assert b["jobs"] == 60 and b["high"] - b["low"] == pytest.approx(a["high"] - a["low"])


def test_the_range_of_a_typical_job_leans_to_the_high_side():
    r = by_factory({("A", 0): 1.0, ("B", 0): 2.0, ("C", 0): 4.0}, typical=True)
    assert r["mean"] == pytest.approx(2)
    assert r["low"] > 0 and r["high"] - 2 > 2 - r["low"]


def test_one_factory_gives_no_range():
    r = by_factory({("A", "x"): 3.0, ("A", "y"): 4.0})
    assert r["mean"] == 3.5 and np.isnan(r["low"]) and np.isnan(r["high"])


def test_a_typical_job_needs_scores_above_zero():
    with pytest.raises(ValueError, match="above zero"):
        by_factory({("A", 0): 0.0, ("B", 0): 2.0}, typical=True)


def test_the_range_holds_the_truth_about_95_times_in_100():
    # The old way, drawing 5 factories again and again, held it only about 83 times.
    r = np.random.default_rng(5)
    hits = 0
    for _ in range(3000):
        s = by_factory({(f, 0): v for f, v in enumerate(r.lognormal(1, .5, 5))}, typical=True)
        hits += s["low"] <= np.e <= s["high"]
    assert .935 < hits / 3000 < .965
