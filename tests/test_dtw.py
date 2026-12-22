import numpy as np
import pytest

from stepclock import HZ
from stepclock.repeats import Repeat
from stepclock.steps.dtw import Warp, accumulate, average, dtw_edges, find
from stepclock.steps.period import period
from stepclock.synthetic import made_up_features


def slow(c, free):
    n, m = c.shape
    D = np.full((n + 1, m + 1), np.inf)
    D[0, 0] = 0
    if free:
        D[0] = 0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            w = c[i - 1, j - 1]
            both = 2 * w if free else w
            D[i, j] = min(D[i - 1, j - 1] + both, D[i - 1, j] + w, D[i, j - 1] + w)
    return D


@pytest.mark.parametrize("shape", [(5, 9), (9, 5), (1, 4), (6, 6)])
@pytest.mark.parametrize("free", [False, True])
def test_the_fast_table_equals_the_plain_loop(shape, free):
    c = np.random.default_rng(1).random(shape)
    assert np.allclose(accumulate(c, free), slow(c, free))


def test_edges_are_carried_over_to_a_slower_repeat():
    a = np.eye(3)[np.repeat([0, 1, 2], [4, 4, 4])]
    b = np.eye(3)[np.repeat([0, 1, 2], [8, 3, 6])]
    assert dtw_edges(a, [4, 8], b) == [8, 11]


def test_find_marks_every_repeat_once():
    x, truth = made_up_features(repeats=12, steps=4, noise=.5, seed=2)
    r = truth[3]
    tmpl = x[round(r.start * HZ):round(r.end * HZ)]
    got = find(tmpl, x)
    starts = np.array([a for a, _ in got]) / HZ
    assert len(got) == 12
    late = starts - [t.start for t in truth]
    assert np.median(np.abs(late)) < .3
    assert abs(late.mean()) < .3            # a plain search starts every match seconds too late


def test_warp_times_unseen_repeats_from_three_labelled_ones():
    x, truth = made_up_features(repeats=15, steps=4, noise=.5, seed=3)
    w = Warp.train([(x, truth[:3])])
    got = [r for r in w.repeats(x[round(truth[3].start * HZ):])]
    assert 11 <= len(got) <= 13
    assert all(set(r.ends) == {1, 2, 3, 4} for r in got)


def test_the_average_of_warped_repeats_is_cleaner_than_one_of_them():
    x, truth = made_up_features(repeats=9, steps=4, noise=1.2, seed=4)
    clean, _ = made_up_features(repeats=9, steps=4, noise=0, seed=4)
    cut = [(x[round(r.start * HZ):round(r.end * HZ)], r) for r in truth]
    tmpl, base = average(cut)
    r = cut[base][1]
    want = clean[round(r.start * HZ):round(r.end * HZ)]
    assert np.abs(tmpl - want).mean() < .6 * np.abs(cut[base][0] - want).mean()


def test_period_finds_the_length_of_a_repeat_without_labels():
    x, truth = made_up_features(repeats=20, steps=5, noise=.5, seed=5)
    want = np.mean([b.start - a.start for a, b in zip(truth, truth[1:])])
    assert period(x) == pytest.approx(want, rel=.08)


def test_period_says_nothing_when_nothing_repeats():
    assert period(np.random.default_rng(0).normal(size=(40, 8))) is None


def test_warp_needs_a_label():
    with pytest.raises(ValueError, match="label"):
        Warp.train([(np.zeros((9, 2)), [Repeat(0, {1: 1}, kind="odd")])])


@pytest.mark.parametrize("blend", [False, True])
def test_noisy_repeats_are_found_from_three_labels(blend):
    x, truth = made_up_features(repeats=20, steps=5, noise=1.5, seed=2)
    got = Warp.train([(x, truth[:3])], blend=blend).repeats(x)
    assert 19 <= len(got) <= 21
