import itertools

import numpy as np
import pytest
import torch

from stepclock import HZ
from stepclock.repeats import Repeat, from_path, row, to_path
from stepclock.steps.decode import edge_moments, transitions, viterbi
from stepclock.steps.model import StepModel, loss


def random_problem(seed, T=7, C=3):
    r = np.random.default_rng(seed)
    return np.log(r.dirichlet(np.ones(C), T)), np.log(r.dirichlet(np.ones(C), C))


@pytest.mark.parametrize("seed", range(5))
def test_viterbi_finds_the_same_path_as_trying_all_of_them(seed):
    logp, trans = random_problem(seed)

    def score(p):
        return sum(logp[t, c] for t, c in enumerate(p)) + sum(trans[a, b] for a, b in zip(p, p[1:]))
    best = max(itertools.product(range(3), repeat=7), key=score)
    assert viterbi(logp, trans).tolist() == list(best)


def test_doubt_equals_the_spread_over_all_paths():
    logp, trans = random_problem(3)
    weight = np.zeros(7)
    for p in itertools.product(range(3), repeat=7):
        w = np.exp(sum(logp[t, c] for t, c in enumerate(p))
                   + sum(trans[a, b] for a, b in zip(p, p[1:])))
        for t in range(1, 7):
            if p[t - 1] == 1 and p[t] == 2:
                weight[t] += w
    q = weight / weight.sum()
    t = np.arange(7)
    want = np.sqrt((q * (t - (q * t).sum()) ** 2).sum()) / HZ
    assert edge_moments(logp, trans, [(1, 2, 3)])[0][1] == pytest.approx(want)


def test_a_blurry_edge_gets_more_doubt_than_a_sharp_one():
    def ramp(width):
        p = 1 / (1 + np.exp(-(np.arange(60) - 30) / width))
        return np.log(np.c_[1 - p, p] + 1e-9)
    trans = np.log([[.9, .1], [1e-6, 1]])
    sharp, blurry = (edge_moments(ramp(w), trans, [(0, 1, 30)])[0][1] for w in (.3, 5))
    assert blurry > 3 * sharp


def test_transitions_are_counted_and_unseen_ones_stay_very_unlikely():
    t = np.exp(transitions([np.array([1, 1, 1, 2, 2, 1])], 3))
    assert t[1, 1] == pytest.approx(2 / 3, abs=.01)
    assert t[1, 0] < 1e-3
    assert np.allclose(t.sum(1), 1)


def test_transitions_do_not_jump_over_unlabelled_time():
    t = np.exp(transitions([np.array([1, 1, -100, 2, 2])], 3))
    assert t[1, 2] < 1e-3


def test_repeats_survive_the_trip_to_a_path_and_back():
    r = [Repeat(2, {1: 4, 2: 6}), Repeat(6, {1: 8.4, 2: 10})]
    path = to_path(r, 100)
    assert path[0] == -100 and path[15] == 1 and path[74] == 2 and path[75] == -100
    path[path == -100] = 0
    back = from_path(path, required={1, 2})
    assert [b.start for b in back] == [2, 6]
    assert [b.kind for b in back] == ["normal", "normal"]
    assert back[1].ends == {1: pytest.approx(8.4), 2: 10}


def test_a_rest_between_two_repeats_is_background():
    path = to_path([Repeat(0, {1: 2}), Repeat(2.8, {1: 4.8})], 60)
    assert set(path[15:21]) == {0} and path[21] == 1


def test_a_long_pause_is_background_only_if_no_repeat_can_hide_in_it():
    def between(start):
        path = to_path([Repeat(0, {1: 4}), Repeat(start, {1: start + 4})], 150)
        return set(path[row(4):row(start)])
    assert between(7.5) == {0}          # more than half a repeat, less than a whole one
    assert between(8) == {-100}
    assert between(12) == {-100}


def test_a_pause_beside_an_odd_repeat_is_background_and_the_odd_one_is_not():
    path = to_path([Repeat(0, {1: 4}), Repeat(7, {1: 9}, "odd"), Repeat(12, {1: 16})], 150)
    assert set(path[row(4):row(7)]) == {0} and set(path[row(9):row(12)]) == {0}
    assert set(path[row(7):row(9)]) == {-100}


def test_a_repeat_with_a_required_step_missing_is_unfinished():
    path = np.repeat([1, 2, 1, 1, 2, 3], 10)
    a, b = from_path(path, required={1, 2, 3})
    assert (a.kind, b.kind) == ("unfinished", "normal")


def test_unlabelled_time_does_not_change_the_loss():
    torch.manual_seed(0)
    logit, y = torch.randn(1, 3, 20), torch.randint(0, 3, (1, 20))
    y[0, 10:] = -100
    a = loss(logit, y, lam=0)
    logit[:, :, 10:] += torch.randn(1, 3, 10)
    assert loss(logit, y, lam=0) == a


def test_the_step_model_learns_an_easy_job_and_can_be_saved(tmp_path):
    from stepclock.synthetic import made_up_features
    x, truth = made_up_features(repeats=14, steps=3, noise=.6, seed=1)
    y = to_path(truth[:8], len(x))
    m = StepModel.train([(x, y)], steps=3, rounds=60, seed=0)
    found = [r for r in m.repeats(x) if r.kind == "normal"]
    assert len(found) == 14
    errors = [abs(f.ends[k] - t.ends[k]) for f, t in zip(found, truth) for k in (1, 2, 3)]
    assert np.median(errors) < .3
    assert all(d >= 0 for f in found for d in f.doubt.values())

    m.save(tmp_path / "m.pt", trained_on=["made-up"])
    again = StepModel.load(tmp_path / "m.pt")
    assert [r.ends for r in again.repeats(x) if r.kind == "normal"] == [r.ends for r in found]
    assert again.trained_on == ["made-up"]


def test_training_without_any_label_is_refused():
    with pytest.raises(ValueError, match="label"):
        StepModel.train([(np.zeros((50, 4)), np.full(50, -100))], steps=2)
