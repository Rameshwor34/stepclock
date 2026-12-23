"""The five tests of the paper, in their fixed order."""
import numpy as np
import pytest

from stepclock.metrics.ordered import five_tests, upper


def study(misbooked=2.0, ratio=.5, found=1.0, false=0, factories=12, spread=.4, seed=1, **other):
    """Made-up results of one method and the plain average. other: misbooked by labels, l5=..."""
    r = np.random.default_rng(seed)
    out = []
    for f in range(factories):
        for labels in (1, 3, 5, 10):
            typical = other.get(f"l{labels}", misbooked)
            s = {"misbooked_pct": typical * np.exp(r.normal(0, spread)), "of": 20,
                 "found": round(20 * found), "false": false, "inner_median": .3 * ratio,
                 "by_person": {"A": typical, "B": typical * 1.1}}
            out += [{"factory": f"f{f}", "job": f"j{f}", "labels": labels, "method": "step model",
                     "scores": s},
                    {"factory": f"f{f}", "job": f"j{f}", "labels": labels,
                     "method": "plain average", "scores": {"inner_median": .3}}]
    return out


def verdicts(records):
    return [t["verdict"] for t in five_tests(records, "step model")["tests"]]


def test_the_upper_limit_is_a_t_limit_on_logarithms():
    x = [1.0, 2.0, 4.0, 8.0, 3.0, 5.0]
    z = np.log(x)
    assert upper(x) == pytest.approx(np.exp(z.mean() + 2.015 * z.std(ddof=1) / 6**.5), rel=1e-3)
    assert upper([1.0, float("nan")]) == float("inf")       # a job without a number proves nothing
    assert upper([3.0]) == float("inf")
    assert 0 < upper([0.0, .5, .2]) < float("inf")          # a perfect job has no logarithm


def test_a_good_tool_passes_all_five():
    result = five_tests(study(), "step model")
    assert [(t["labels"], t["question"]) for t in result["tests"]] == [
        (10, "misbooked"), (10, "closer than the plain average"), (5, "misbooked"),
        (3, "misbooked"), (1, "misbooked")]
    assert all(t["verdict"] == "passed" for t in result["tests"])
    assert result["fewest_labels"] == 1


def test_it_stops_at_the_first_failure_and_never_looks_further():
    assert verdicts(study(l3=9.0, l1=.5)) == ["passed", "passed", "passed", "failed", "not tested"]
    result = five_tests(study(l3=9.0, l1=.5), "step model")
    assert result["fewest_labels"] == 5 and "limit" not in result["tests"][4]
    assert verdicts(study(ratio=1.2)) == ["passed", "failed"] + ["not tested"] * 3
    assert five_tests(study(l10=9.0), "step model")["fewest_labels"] is None


@pytest.mark.parametrize("wrong", [{"found": .85}, {"false": 2}])
def test_missing_or_invented_repeats_fail_the_first_test(wrong):
    result = five_tests(study(**wrong), "step model")
    assert result["tests"][0]["verdict"] == "failed"
    assert result["tests"][0]["limit"] < 5 and result["tests"][0]["finding"]["ok"] is False


def test_one_job_that_was_hardly_found_fails_it_too():
    records = study()
    records[6]["scores"]["found"] = 9           # 10 labels, the first factory
    assert records[6]["labels"] == 10
    assert five_tests(records, "step model")["tests"][0]["verdict"] == "failed"


def test_a_tool_exactly_at_the_limit_passes_1_time_in_20():
    passed = [verdicts(study(misbooked=5.0, seed=s))[0] == "passed" for s in range(1500)]
    assert .03 < np.mean(passed) < .07


def test_it_also_says_whether_one_factory_or_one_person_carries_the_result():
    first = five_tests(study(), "step model")["tests"][0]
    assert first["without_one_factory"] == {f"f{i}": True for i in range(12)}
    assert first["by_person"] == {"A": pytest.approx(2.0), "B": pytest.approx(2.2)}
    records = study()
    for r in records:
        if r["factory"] == "f3" and r["method"] == "step model" and r["labels"] == 10:
            r["scores"]["misbooked_pct"] = 200.0
    [first, *_] = five_tests(records, "step model")["tests"]
    assert first["verdict"] == "failed"
    assert [f for f, ok in first["without_one_factory"].items() if ok] == ["f3"]


def test_two_jobs_of_one_factory_count_once():
    records = study()
    twin = [r | {"job": r["job"] + "b"} for r in records if r["factory"] == "f0"]
    one, two = (five_tests(rs, "step model")["tests"][0]["limit"] for rs in (records,
                                                                             records + twin))
    assert two == pytest.approx(one)


def test_fewer_than_ten_factories_carry_no_claim():
    assert five_tests(study(factories=9), "step model")["claim"] is False
    assert five_tests(study(factories=10), "step model")["claim"] is True
