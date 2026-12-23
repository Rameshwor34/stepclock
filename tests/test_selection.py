from stepclock.repeats import Repeat
from stepclock.selection import first_pass, propose, simulate
from stepclock.synthetic import made_up_features


def test_selection_uses_total_doubt_and_avoids_known_repeats():
    guesses = [Repeat(i * 10, {1: i * 10 + 5, 2: i * 10 + 10}, doubt=d)
               for i, d in enumerate([{1: 2}, {1: .9}, {1: .6, 2: .6}, {}])]
    assert propose(guesses, [guesses[0]]) == [guesses[2], guesses[1]]
    assert first_pass([{"labels": 3, "verdict": "again"}]) == 11


def test_label_choices_do_not_depend_on_evaluation_labels():
    x, truth = made_up_features(repeats=16, steps=3)
    rows = simulate(x, truth[:10], truth[11:], 3, 2, "cpu", True, 7)
    fewer = simulate(x, truth[:10], truth[12:], 3, 2, "cpu", True, 7)
    assert [r["requests"] for r in rows] == [r["requests"] for r in fewer]
    assert [r["labels"] for r in rows] == list(range(3, 11))
    assert all(r["verdict"] in {"pass", "again", "stop"} for r in rows)
