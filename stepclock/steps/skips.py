"""Ask whether a step was skipped, but only when the order without it fits clearly better."""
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


MARGIN = 3.         # how much better the order without the step has to fit. From made-up jobs


def doubtful(logp, trans, repeat, required, margin=MARGIN, penalty=4.) -> tuple[int, float] | None:
    """(step that may be missing, how much better the repeat fits without it), or None.

    Compares the full order with the order without one step. At the ends, the moments of that step
    then belong to no step, as in a pause. Never changes the original labels."""
    steps = sorted(required | set(repeat.ends))
    if len(steps) < 3 or not required & set(repeat.ends):
        return None
    block = logp[row(repeat.start):row(repeat.end)]
    normal = ordered_score(block, trans, steps)
    if not np.isfinite(normal):
        return None
    best = None
    for i, k in enumerate(steps):
        if k not in required or k not in repeat.ends:
            continue
        # Replace an unseen transition's smoothing floor with a fixed jump cost.
        jump, order = trans.copy(), steps[:i] + steps[i + 1:]
        if 0 < i < len(steps) - 1:
            jump[steps[i - 1], steps[i + 1]] = trans[steps[i - 1], k] - penalty
            orders = [order]
        elif i:
            jump[steps[i - 1], 0], orders = trans[steps[i - 1], k] - penalty, [[*order, 0]]
        else:
            jump[0, steps[1]], orders = trans[k, steps[1]] - penalty, [[0, *order]]
        gain = max(ordered_score(block, jump, o) for o in orders) - normal
        if gain > margin and (best is None or gain > best[1]):
            best = k, float(gain)
    return best


def question(logp, trans, repeat, required, margin=MARGIN, penalty=4.) -> int | None:
    """Only the step."""
    found = doubtful(logp, trans, repeat, required, margin, penalty)
    return found[0] if found else None


def better_margin(answers: list[tuple[float, bool]], least=20) -> tuple[float, int, int] | None:
    """(margin, wrong questions with it, wrong questions now), from what people answered.

    answers: (how much better it fitted without the step, was it really skipped). Only the
    questions that were asked are known, so the margin can only go up. Skipped steps that nobody
    was asked about stay unknown. Fewer than `least` answers are no reason to change anything."""
    if len(answers) < least:
        return None
    wrong_now = sum(not skipped for _, skipped in answers)

    def cost(m):
        # A skipped step that nobody asks about is worse than a question for nothing.
        return sum((3 if skipped else 0) if gain <= m else (0 if skipped else 1)
                   for gain, skipped in answers)
    best = min([MARGIN, *(gain for gain, skipped in answers if not skipped)], key=cost)
    if cost(best) >= wrong_now:
        return None
    return best, sum(not skipped and gain > best for gain, skipped in answers), wrong_now
