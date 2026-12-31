import math

import numpy as np
import pytest

from stepclock.metrics.bootstrap import by_factory
from stepclock.metrics.timing import (
    between_people,
    cycles_needed,
    like_before,
    precision,
    summary,
    t_for,
    time_error,
    trend,
    unusual,
)


def with_spread(share, n, mean=10.0):
    x = np.r_[np.full(n // 2, -1.0), np.full(n // 2, 1.0)]
    return mean + x / x.std(ddof=1) * share * mean


def test_repeats_needed_match_the_textbook_numbers():
    """(t x spread / 5%) squared, with Student's t for the repeats that were timed."""
    assert cycles_needed(with_spread(.15, 40)) == 37            # t = 2.0227
    assert cycles_needed(with_spread(.15, 10)) == 47            # t = 2.2622
    assert precision(with_spread(.15, 10)) == pytest.approx(.1073, abs=.001)
    assert precision(with_spread(.15, 20)) == pytest.approx(.0702, abs=.001)


def test_a_few_repeats_do_not_promise_that_a_few_are_enough():
    """Three repeats hardly know the spread. The rule for large samples asked for too few then."""
    truly = 23                      # (1.96 x 12% / 5%) squared
    drawn = np.random.default_rng(1).normal(10, 1.2, (3000, 3))
    assert np.mean([cycles_needed(x) < truly for x in drawn]) < .25


def test_students_t_is_the_one_of_the_printed_tables():
    """The tables name the share on both sides: 90% here is the column 0.05."""
    for df, level, t in [(1, .9, 6.314), (1, .99, 63.657), (2, .9, 2.920), (3, .99, 5.841),
                         (4, .8, 1.533), (5, .99, 4.032), (10, .9, 1.812), (30, .99, 2.750),
                         (2, .99, 9.925), (9, .8, 1.383)]:
        assert t_for(df, level) == pytest.approx(t, abs=6e-4), (df, level)
        assert t_for(df, level + 1e-12) == pytest.approx(t, abs=6e-4)
    assert t_for(9) == pytest.approx(2.262, abs=6e-4) == t_for(9, .95 + 1e-9)


def test_the_summary_follows_the_wish_for_exactness():
    x = [9., 10, 11, 10, 10]                    # spread 0.7071, so 7.07% of the mean
    s, loose = summary(x), summary(x, within=.1, level=.9)
    assert s["spread_pct"] == pytest.approx(7.0711, abs=1e-3)
    assert s["within_pct"] == pytest.approx(2.7764 * 7.0711 / 5**.5, abs=1e-3)
    assert s["needed"] == math.ceil((2.7764 * .070711 / .05) ** 2) == 16
    assert loose["within_pct"] == pytest.approx(2.1318 * 7.0711 / 5**.5, abs=1e-3)
    assert loose["needed"] == math.ceil((2.1318 * .070711 / .1) ** 2) == 3


def test_an_unusual_time_lies_three_and_a_half_spreads_away():
    """0.6745 times the distance from the median, over the median distance."""
    usual = [9., 9, 10, 11, 11]                 # median 10, median distance 1
    edge = 10 + 3.5 / .6745
    assert unusual([*usual, edge - .01, 10 - .01]) == []
    assert unusual([*usual, edge + .2, 10 - .01]) == [5]
    assert unusual([10., 10, 10, 10, 11.1]) == [4]          # all alike: 2% of the median counts
    assert unusual([10., 10, 10, 10, 11.0]) == []
    assert unusual([1., 1, 1, 50]) == []                    # four say nothing


def test_the_trend_by_hand():
    """A straight line through known points. The change is the slope times the length."""
    x = np.arange(9) * 10.
    noise = np.array([.1, -.1, .1, -.1, 0, .1, -.1, .1, -.1])
    y = 5 + .02 * x + noise
    slope = np.polyfit(x, y, 1)[0]
    left = y - np.polyval(np.polyfit(x, y, 1), x)
    unsure = 2.3646 * math.sqrt((left**2).sum() / 7 / ((x - x.mean()) ** 2).sum())
    found = trend(list(x), list(y), [1] * 9)
    assert found["change"] == pytest.approx(slope * 80)
    assert found["range"] == pytest.approx(unsure * 80, rel=1e-4) and found["certain"]
    two = trend([*x, *x], [*y, *(y + 30)], [1] * 9 + [2] * 9)
    assert two["change"] == pytest.approx(slope * 80)       # another person is not a trend
    assert trend(list(x[:7]), list(y[:7]), [1] * 7) is None         # five degrees are too few
    assert trend(list(x[:8]), list(y[:8]), [1] * 8) is not None
    assert trend([5.] * 9, list(y), [1] * 9) is None


def test_one_dropped_item_moves_the_mean_but_not_the_median():
    s = summary([10, 10, 10, 10, 60])
    assert s["mean"] == 20 and s["median"] == 10 and s["n"] == 5


def test_a_single_repeat_has_no_spread():
    s = summary([12.0])
    assert s["mean"] == 12 and s["spread_pct"] is None and s["needed"] is None


def test_the_range_of_a_mean_by_hand():
    # Labelled by hand: only the spread counts. t for 4 degrees is 2.7764.
    times = [4.0, 5, 6, 5, 5]
    by_hand = time_error(times)
    assert by_hand["range"] == pytest.approx(2.7764 * np.std(times, ddof=1) / 5**.5)
    # The program is 0.2 s late on average in 3 exam repeats, t for 2 degrees is 4.3027.
    off = [.1, .2, .3]
    e = time_error(times, off, share=1)
    assert e["constant"] == pytest.approx(.2)
    assert e["range"] == pytest.approx(
        .2 + np.hypot(by_hand["range"], 4.3027 * .1 / 3**.5))
    # Only half of the times come from the program, so half of its error is in the mean.
    assert time_error(times, off, share=.5)["range"] == pytest.approx(
        .1 + np.hypot(by_hand["range"], .5 * 4.3027 * .1 / 3**.5))


def test_what_was_not_tested_gets_no_range():
    assert time_error([4, 5, 6], None, share=.1)["range"] is None
    assert time_error([4, 5, 6], [.1], share=.1)["range"] is None
    assert time_error([4.0])["range"] is None
    assert time_error([4, 5, 6], [.1, .2], share=0)["range"] == time_error([4, 5, 6])["range"]


def test_slow_repeats_that_come_in_runs_widen_the_range():
    """Tired people and full boxes make slow repeats follow slow ones. Such repeats say less."""
    mixed, runs = [4, 5, 4, 5, 4, 5, 4, 5], [4, 4, 4, 4, 5, 5, 5, 5]
    assert like_before(mixed) == 0 and like_before(runs) == pytest.approx(.625)
    a, b = (time_error(t)["range"] for t in (mixed, runs))
    assert b / a == pytest.approx(math.sqrt(1.625 / .375))
    assert like_before([4, 4, None, 5, 5, 5]) == pytest.approx(.68 / 1.2)
    assert like_before([4, 4, 4]) == 0 and like_before([4]) == 0


def test_the_range_holds_the_truth_when_repeats_come_in_runs():
    rng, held, plain = np.random.default_rng(0), [], []
    for _ in range(1500):
        e = rng.normal(size=90)
        for i in range(1, 90):
            e[i] = .4 * e[i - 1] + math.sqrt(1 - .4 ** 2) * e[i]
        t = 5 + .5 * e[50:]
        r = time_error(t)["range"]
        a = like_before(t)
        held.append(abs(t.mean() - 5) <= r)
        plain.append(abs(t.mean() - 5) <= r / math.sqrt((1 + a) / (1 - a)))
    assert np.mean(plain) < .83 and np.mean(held) > .9


def studies(count, constant, share=1.0, seed=3):
    """Made-up studies of one step of 4 s: (times in the sheet, errors seen in the exam)."""
    r = np.random.default_rng(seed)
    for _ in range(count):
        c = r.choice([-1, 1]) * constant
        times = r.normal(4, .5, 30)
        by_program = r.random(30) < share
        yield (times + by_program * (c + r.normal(0, .3, 30)), c + r.normal(0, .3, 20),
               float(by_program.mean()))


@pytest.mark.parametrize("constant, share", [(0, 1), (.1, 1), (.3, 1), (.3, .5), (.3, 0)])
def test_the_range_holds_the_true_step_time_at_least_95_times_in_100(constant, share):
    held = [abs(np.mean(t) - 4) <= time_error(t, off, s)["range"]
            for t, off, s in studies(2000, constant, share)]
    assert np.mean(held) > .94


def test_without_the_error_of_the_program_the_range_would_be_an_empty_promise():
    held = [abs(np.mean(t) - 4) <= time_error(t)["range"] for t, *_ in studies(2000, .3)]
    assert np.mean(held) < .31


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


def test_the_range_between_people_by_hand():
    # Means of 4, 5 and 6: spread 1, t for 2 degrees is 4.3027.
    times, people = [4., 4, 5, 5, 6, 6], list("aabbcc")
    assert between_people(times, people) == pytest.approx(4.3027 / 3**.5)
    assert between_people([4., 5], ["a", "a"]) is None and between_people([], []) is None
    assert between_people([None, *times], ["d", *people]) == pytest.approx(4.3027 / 3**.5)


@pytest.mark.parametrize("people, uneven", [(2, False), (3, True), (6, False), (6, True)])
def test_the_range_for_any_worker_holds_for_workers_who_were_not_filmed(people, uneven):
    """Repeats of one person are no independent news. Taken as such, the range held in half."""
    r, held, plain = np.random.default_rng(5), [], []
    for _ in range(1500):
        counts = r.integers(12, 28, people) if uneven else [20] * people
        who = np.repeat(np.arange(people), counts)
        t = 5 + r.normal(0, .5, people)[who] + r.normal(0, .5, len(who))
        e = time_error(t, others=between_people(t, who))
        held.append(abs(t.mean() - 5) <= e["anyone"])
        plain.append(abs(t.mean() - 5) <= e["range"])
    assert np.mean(held) > .93 and np.mean(plain) < .75
