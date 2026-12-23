from itertools import combinations

import numpy as np
import pytest

from stepclock import HZ
from stepclock.repeats import Repeat
from stepclock.steps.decode import transitions
from stepclock.steps.skips import ordered_score, question


def test_fast_ordered_score_matches_all_legal_partitions():
    rng = np.random.default_rng(17)
    logp = rng.normal(size=(15, 4))
    trans = rng.normal(size=(4, 4))
    brute = []
    for a, b in combinations(range(1, len(logp)), 2):
        lengths = (a, b - a, len(logp) - b)
        if min(lengths) >= 2:
            y = np.repeat([1, 2, 3], lengths)
            brute.append(logp[np.arange(len(y)), y].sum() + trans[y[:-1], y[1:]].sum())
    assert ordered_score(logp, trans, [1, 2, 3]) == pytest.approx(max(brute))


def test_only_confident_internal_omissions_raise_a_question():
    full = np.repeat([1, 2, 3], 10)
    trans = transitions([full], 4)
    rep = Repeat(0, {1: 1, 2: 3, 3: 30 / HZ})
    skip = np.repeat([1, 3], 15)
    scores = np.eye(4)[skip] * 9
    assert question(scores, trans, rep, {1, 2, 3}) == 2
    assert question(scores, trans, rep, {1, 3}) is None
    assert question(scores * .01, trans, rep, {1, 2, 3}) is None
    assert question(np.eye(4)[full] * 9, trans, rep, {1, 2, 3}) is None
    assert rep.kind == "normal" and rep.ends[2] == 3
