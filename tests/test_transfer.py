import numpy as np
import pytest

from stepclock.exam import compare, learning_curve
from stepclock.sheet import load
from stepclock.steps.transfer import Transfer, discover
from stepclock.synthetic import made_up_features

SHEET = load("configs/jobs/made_up_box.yaml")


def test_unlabelled_discovery_abstains_without_a_pattern():
    assert discover(np.ones((400, 8))) == []
    with pytest.raises(ValueError, match="recurring"):
        Transfer.train([(np.ones((400, 8)), [])])


def test_shared_training_freezes_and_only_moves_internal_edges():
    train = made_up_features(repeats=12, seed=1)
    assert len(discover(train[0])) >= 6
    shared = Transfer.train([train], rounds=4)
    x, truth = made_up_features(repeats=8, seed=42)
    z = shared.transform(x)
    assert z.shape == (len(x), 32) and np.isfinite(z).all()
    assert all(not p.requires_grad for p in shared.lower.parameters())
    refined = shared.refine(x, truth)
    for original, changed in zip(truth, refined):
        assert (original.start, original.end) == (changed.start, changed.end)
        assert min(changed.step_times().values()) > 0
        assert len(changed.doubt) == 4 and not original.doubt
    result = learning_curve(x, truth[:3], truth[3:], SHEET, counts=(3,), rounds=4, transfer=shared)
    assert {"augmented", "shared", "edge detector"} <= result[0].keys()
    assert np.array_equal(z, shared.transform(x))


def test_invalid_label_budgets_and_overlapping_exams_are_rejected():
    x, truth = made_up_features()
    with pytest.raises(ValueError, match="overlap"):
        learning_curve(x, truth[:10], truth[9:], SHEET)
    with pytest.raises(ValueError, match="maximum"):
        compare(x, truth[:11], x, truth[12:], SHEET, counts=(11,))
    with pytest.raises(ValueError, match="enough"):
        compare(x, truth[:3], x, truth[12:], SHEET)
