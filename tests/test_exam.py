import math

import numpy as np
import pytest

from stepclock.exam import PlainAverage, compare, decide, learning_curve, report, run
from stepclock.repeats import Repeat
from stepclock.sheet import parse
from stepclock.synthetic import made_up_features


def sheet(n):
    return parse({"job": "made_up", "version": 1, "repeat_starts": "x",
                  "steps": [{"id": k + 1, "name": f"S{k + 1}", "ends": "x"} for k in range(n)]})


def good(**change):
    s = {"found": 20, "of": 20, "false": 0, "repeat_error_pct": 3.0, "edge_median": .3,
         "inner_median": .3}
    return s | change


def verdicts(s, average=.6, minutes=20):
    return {name: v for name, _, v in decide(s, average, minutes)[0]}


def test_everything_good_is_a_pass():
    assert decide(good(), .6, 20)[1] == "pass"


@pytest.mark.parametrize("change, row, want", [
    ({"found": 17}, "Repeats found", "again"),
    ({"found": 15}, "Repeats found", "stop"),
    ({"false": 2}, "Repeats found", "again"),
    ({"repeat_error_pct": 5.0}, "Error in the time of one repeat", "pass"),
    ({"repeat_error_pct": 8.1}, "Error in the time of one repeat", "stop"),
    ({"edge_median": .8}, "Step edge, median error", "again"),
    ({"edge_median": .81}, "Step edge, median error", "stop"),
    ({"inner_median": .5}, "Against the plain average", "again"),
    ({"inner_median": .6}, "Against the plain average", "stop"),
    ({"repeat_error_pct": math.nan}, "Error in the time of one repeat", "stop"),
])
def test_the_limits_of_the_roadmap(change, row, want):
    assert verdicts(good(**change))[row] == want


def test_the_worst_row_decides():
    assert decide(good(edge_median=.9), .6, 20)[1] == "stop"
    assert decide(good(), .6, 40)[1] == "again"


def test_the_plain_average_stretches_the_usual_shares():
    m = PlainAverage.train([Repeat(0, {1: 2, 2: 10}), Repeat(10, {1: 14, 2: 20})])
    assert m.place(100, 120).ends == {1: pytest.approx(106), 2: 120}


@pytest.fixture(scope="module")
def result():
    x, t = made_up_features(repeats=40, steps=5, noise=.8, seed=7)
    video = {"x": x, "learn": t[:10], "tune": t[10:15], "exam": t[20:]}
    return run([video], sheet(5), rounds=120)


def test_a_whole_exam_on_a_made_up_job(result):
    assert set(result["exam"]) == {"plain average", "matching", "step model"}
    assert result["chosen"] in ("matching", "step model")
    assert result["verdict"] == "pass"
    assert result["exam"][result["chosen"]]["found"] == 20


def test_the_method_is_chosen_before_the_exam_is_read(result):
    # The choice rests on the tuning repeats, so its scores must be there to look at.
    assert set(result["tune"]) == {"matching", "step model"}


def test_the_report_starts_with_the_answer_and_names_every_step(result):
    text = report(result, sheet(5), noise=.1)
    assert text.splitlines()[0] == "# Exam of made_up, version 1: PASSED"
    assert "S3" in text and "plain average" in text


def test_sloppy_labels_are_called_out_first(result):
    assert "Fix the step sheet" in report(result, sheet(5), noise=.4)


def test_an_exam_without_tuning_repeats_is_refused():
    x, t = made_up_features(repeats=6, steps=2, seed=1)
    with pytest.raises(ValueError, match="tune"):
        run([{"x": x, "learn": t[:3], "tune": [], "exam": t[3:]}], sheet(2))


def test_the_curve_shows_what_each_label_buys():
    x, t = made_up_features(repeats=24, steps=4, noise=1, seed=3)
    c = learning_curve(x, t[:10], t[12:], sheet(4), counts=(1, 5), rounds=60)
    assert [r["labels"] for r in c] == [1, 5]
    assert set(c[0]) == {"labels", "plain average", "matching", "average of matches", "step model"}
    assert all(np.isfinite(v) for v in c[1].values())


def test_the_means_of_the_labelled_repeats_are_an_opponent_too():
    """Whoever labels 3 repeats has a mean for each step already. The tool has to beat that."""
    x, t = made_up_features(repeats=16, steps=4, seed=3)
    odd = Repeat(t[13].start, {1: t[13].ends[1]}, "odd")
    [row] = compare(x, t[:3], x, [*t[5:13], odd], sheet(4), counts=(3,), rounds=2)
    s = row["labelled means"]
    mean = [[np.mean([r.step_times()[k] for r in part]) for k in range(1, 5)]
            for part in (t[:3], t[5:13])]
    off = np.subtract(*mean)
    assert s["misbooked_pct"] == pytest.approx(50 * np.abs(off).sum() / sum(mean[1]))
    assert s["step_error_s"][2] == pytest.approx(off[1])
    # It says nothing about where an edge is, so it gets no score there.
    assert np.isnan([s["edge_median"], s["inner_median"], s["repeat_error_pct"]]).all()


def test_a_wrong_step_time_is_named_at_the_top_of_the_report(result):
    from copy import deepcopy
    bad = deepcopy(result)
    s = bad["exam"][bad["chosen"]]
    s["step_error_s"][3], s["step_error_pct"][3] = -.7, -17.2
    text = report(bad, sheet(5), noise=.1)
    top = text[:text.index("| Measure")]
    assert "S3" in top and "17%" in top and "too short" in top
    assert "too short" not in report(result, sheet(5), noise=.1)
    assert "## Is each step time right?" in text


def test_the_report_says_how_well_the_error_of_each_step_is_known(result):
    text = report(result, sheet(5), noise=.1)
    table = text[text.index("## Is each step time right?"):].split("\n\n")[1].splitlines()
    assert table[0] == "| Step | Mean error | Known within | Share |"
    known = [float(row.split("|")[3].strip(" ±s")) for row in table[2:]]
    assert len(known) == 5 and all(0 < k < 1 for k in known)


def test_a_repeat_found_in_a_long_pause_is_not_dropped_in_silence(result):
    """Nobody labelled the pause, so it is no false alarm yet. But someone has to look."""
    from copy import deepcopy

    from stepclock.exam import _score
    truth = [Repeat(0, {1: 4}), Repeat(4, {1: 8}), Repeat(30, {1: 34})]
    found = [*truth, Repeat(15, {1: 19}), Repeat(60, {1: 64})]
    s = _score([{"exam": truth}], "exam", lambda v, true: found)
    assert s["false"] == 0 and s["in_pauses"] == [15]
    bad = deepcopy(result)
    assert "in a pause" not in report(bad, sheet(5), noise=.1)
    bad["exam"][bad["chosen"]]["in_pauses"] = [15.0]
    assert "1 more in a pause" in report(bad, sheet(5), noise=.1)
