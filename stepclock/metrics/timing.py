"""From step times to a standard time. The rating is typed by a person and never computed."""
import math

import numpy as np

from .bootstrap import t975

Z = 1.96            # 95% confidence


def precision(times) -> float:
    """How far the mean may be off, as a share of it, at 95% confidence."""
    return float(Z * np.std(times, ddof=1) / np.sqrt(len(times)) / np.mean(times))


def cycles_needed(times, within=.05) -> int:
    """Repeats you need for a mean that is within 5% at 95% confidence."""
    share = np.std(times, ddof=1) / np.mean(times)
    return int(np.ceil(round(float((Z * share / within) ** 2), 6)))


def standard_time(observed: float, rating=1.0, allowance=.12) -> float:
    return observed * rating * (1 + allowance)


def _half(values) -> float:
    """Half of the 95% range of a mean."""
    return t975(len(values) - 1) * float(np.std(values, ddof=1)) / math.sqrt(len(values))


def time_error(times, offs=None, share=0.0) -> dict:
    """How far the mean of these times may be from the true mean of the job, with 95% confidence.

    offs: found minus true time of this same step, for each repeat of the exam.
    share: the part of `times` that the program measured. The rest was labelled by a person.

    More repeats shrink what differs from repeat to repeat. The spread of `times` holds that
    already, the random error of the program included, so it is not added again. An error that is
    always the same stays, however many repeats there are. It is known from the exam only, so its
    own uncertainty counts too. None means that nobody tested it, which is not the same as zero.
    """
    offs = [] if offs is None else list(offs)
    constant = float(np.mean(offs)) if offs else None
    if len(times) < 2 or (share and len(offs) < 2):
        return {"constant": constant, "range": None}
    if constant is None or not share:
        return {"constant": constant, "range": _half(times)}
    return {"constant": constant, "range": share * abs(constant)
            + math.hypot(_half(times), share * _half(offs))}


def summary(times) -> dict:
    x = np.asarray(times, float)
    many = len(x) > 1
    return {"n": len(x), "mean": float(x.mean()), "median": float(np.median(x)),
            "spread_pct": float(100 * x.std(ddof=1) / x.mean()) if many else None,
            "within_pct": 100 * precision(x) if many else None,
            "needed": cycles_needed(x) if many else None}
