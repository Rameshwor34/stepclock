import math

import pytest

from stepclock.metrics.edges import score
from stepclock.metrics.ranges import calibrate, check
from stepclock.repeats import Repeat


def edges(size, doubt=.1, n=10):
    """n edges whose errors are 1, 2, ... n tenths of `size`."""
    return [(size * i / n, doubt) for i in range(1, n + 1)]


def test_the_worst_calibration_factory_sets_the_range():
    rule = calibrate({"a": edges(.2), "b": edges(.5), "c": edges(.3)})
    # Nine of ten edges of factory b are within 0.45 s, which is 4.5 times their doubt.
    assert rule["kind"] == "doubt" and rule["size"] == pytest.approx(4.5)
    assert rule["factories"] == {"a": pytest.approx(1.8), "b": pytest.approx(4.5),
                                 "c": pytest.approx(2.7)}


def test_the_number_is_the_smallest_one_that_covers_nine_in_ten():
    rule = calibrate({"a": edges(1, n=15)})
    assert check(rule, edges(1, n=15))["inside"] == pytest.approx(14 / 15)
    smaller = rule | {"size": rule["size"] - 1e-6}
    assert check(smaller, edges(1, n=15))["inside"] < .9


def test_a_method_without_doubt_gets_one_fixed_width():
    rule = calibrate({"a": edges(.5, doubt=None), "b": edges(.4, doubt=None)})
    assert rule["kind"] == "seconds" and rule["size"] == pytest.approx(.45)
    seen = check(rule, edges(1, doubt=None))
    assert seen == {"inside": pytest.approx(.4), "width_s": pytest.approx(.9), "edges": 10}


def test_an_edge_without_a_doubt_value_never_counts_as_covered():
    rule = calibrate({"a": edges(.1)})
    assert check(rule, [(0.0, None), (0.0, .1)])["inside"] == .5


def test_a_factory_where_nothing_was_found_leaves_no_promise():
    rule = calibrate({"a": edges(.2), "b": []})
    assert rule["size"] is None
    assert math.isnan(check(rule, edges(.2))["inside"])
    assert math.isnan(check(calibrate({"a": edges(.2)}), [])["inside"])


def test_the_score_keeps_each_error_with_its_doubt():
    truth = [Repeat(0, {1: 2, 2: 5}), Repeat(5, {1: 7, 2: 10})]
    found = [Repeat(.1, {1: 2.3, 2: 5}, doubt={0: .05, 1: .2, 2: .1})]
    assert score(found, truth)["edges"] == [
        (pytest.approx(.1), .05), (pytest.approx(.3), .2), (0, .1)]
