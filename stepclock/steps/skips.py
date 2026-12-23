"""Ask about a missing internal step only when an ordered path improves enough."""
import numpy as np

from ..repeats import row


def ordered_score(logp, trans, steps, dwell=2):
    """Best score using every listed step for at least dwell rows, in order."""
    if len(logp) < len(steps) * dwell:
        return -np.inf
    # dp[t] is the best score up to but excluding t. Factor each segment sum
    # into two prefix sums so a running maximum covers every allowed start.
    dp = np.full(len(logp) + 1, -np.inf)
    dp[0] = 0
    for i, k in enumerate(steps):
        stay = trans[k, k]
        prefix = np.r_[0., np.cumsum(logp[:, k] + stay)]
        starts = dp[:-dwell] - prefix[:-dwell] - stay
        if i:
            starts += trans[steps[i - 1], k]
        dp[:dwell] = -np.inf
        dp[dwell:] = prefix[dwell:] + np.maximum.accumulate(starts)
    return dp[-1]


def question(logp, trans, repeat, required, margin=3., penalty=4.):
    """Compare the full sequence with a single jump. Never change the original labels."""
    steps = sorted(required | set(repeat.ends))
    if len(steps) < 3 or not {steps[0], steps[-1]} <= set(repeat.ends):
        return None
    block = logp[row(repeat.start):row(repeat.end)]
    normal = ordered_score(block, trans, steps)
    if not np.isfinite(normal):
        return None
    best, missing = normal + margin, None
    for i, k in enumerate(steps[1:-1], 1):
        if k not in required:
            continue
        # Replace an unseen transition's smoothing floor with a fixed jump cost.
        jump = trans.copy()
        jump[steps[i - 1], steps[i + 1]] = trans[steps[i - 1], k] - penalty
        value = ordered_score(block, jump, steps[:i] + steps[i + 1:])
        if value > best:
            best, missing = value, k
    return missing
