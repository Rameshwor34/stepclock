"""From step times to a standard time. The rating is typed by a person and never computed."""
import functools
import math

import numpy as np

from .bootstrap import t975


def _inside(t: float, df: int) -> float:
    """The share of Student's t between -t and t. For whole degrees of freedom it is a short sum."""
    angle = math.atan(t / math.sqrt(df))
    s, c = math.sin(angle), math.cos(angle)
    term = total = c if df % 2 else 1.
    for k in range(3 if df % 2 else 2, df - 1, 2):
        term *= c * c * (k - 1) / k
        total += term
    if df % 2:
        return 2 / math.pi * (angle + (s * total if df > 1 else 0.))
    return s * total


@functools.lru_cache(maxsize=512)
def t_for(df: int, level=.95) -> float:
    """Student's t for a range that holds the truth this often."""
    if level == .95:
        return t975(df)
    low, high = 0., 200.
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (mid, high) if _inside(mid, df) < level else (low, mid)
    return high


def _t(times, level=.95) -> float:
    """Student's t, because the spread itself is only known from these few repeats."""
    return t_for(len(times) - 1, level)


def precision(times) -> float:
    """How far the mean may be off, as a share of it, at 95% confidence."""
    return float(_t(times) * np.std(times, ddof=1) / np.sqrt(len(times)) / np.mean(times))


def cycles_needed(times, within=.05, level=.95) -> int:
    """Repeats you need for a mean that is within 5% at 95% confidence."""
    share = np.std(times, ddof=1) / np.mean(times)
    return int(np.ceil(round(float((_t(times, level) * share / within) ** 2), 6)))


def standard_time(observed: float, rating=1.0, allowance=.12) -> float:
    return observed * rating * (1 + allowance)


def like_before(times, videos=None) -> float:
    """From 0 to 0.9: how much a repeat resembles the one before it, in how slow it is.

    The usual range takes each repeat as new information. Where slow ones come in runs, 40 repeats
    say as much as 10, and the usual range is too narrow. None marks a repeat without this step.
    videos: where each repeat was filmed. The last repeat of one video and the first of the next
    are no neighbours, and a fast person who was filmed before a slow one makes no run.
    """
    videos = [0] * len(times) if videos is None else videos
    known = [t for t in times if t is not None]
    if len(known) < 2 or not np.ptp(known):
        return 0.
    mean = {v: float(np.mean([t for t, w in zip(times, videos) if w == v and t is not None] or [0]))
            for v in set(videos)}
    away = [None if t is None else t - mean[v] for t, v in zip(times, videos)]
    square = sum(a * a for a in away if a is not None)
    pairs = sum(a * b for a, b, v, w in zip(away, away[1:], videos, videos[1:])
                if a is not None and b is not None and v == w)
    return float(min(.9, max(0., pairs / square))) if square > 1e-12 else 0.


def uneven(values) -> float:
    """How much wider the range has to be if a few repeats are much slower than the rest.

    A step that is usually quick and sometimes slow has a crooked spread, and then the usual range
    held the truth in 87 to 93 of 100 made-up studies with 10 repeats. This factor makes it 93 to
    98. It fades as repeats are added. A slow case that was never filmed stays unknown.
    """
    x, n = np.asarray(values, float), len(values)
    if n < 3 or np.ptp(x) < 1e-9:
        return 1.
    skew = n / (n - 1) / (n - 2) * float((((x - x.mean()) / x.std(ddof=1)) ** 3).sum())
    return 1 + abs(skew) / math.sqrt(n)


def _half(values, level=.95) -> float:
    """Half of the 95% range of a mean."""
    return _t(values, level) * float(np.std(values, ddof=1)) / math.sqrt(len(values))


def between_people(times, people, level=.95) -> float | None:
    """Half of the 95% range of the mean for everybody who could do this job, or None.

    Ten more repeats of the same two people say little about a third one. So each person counts as
    one piece of news, however many repeats were filmed. With two people the range is very wide,
    and that is the truth: nobody knows yet how far people differ. None: one person was filmed.
    """
    pairs = [(t, p) for t, p in zip(times, people) if t is not None]
    groups = [[t for t, p in pairs if p == who] for who in sorted({p for _, p in pairs})]
    k = len(groups)
    if k < 2:
        return None
    mean = float(np.mean([t for t, _ in pairs]))
    # Who was filmed longer weighs more in the mean, so also here.
    away = sum((len(g) / len(pairs) * (float(np.mean(g)) - mean)) ** 2 for g in groups)
    return t_for(k - 1, level) * math.sqrt(k / (k - 1) * away)


def time_error(times, offs=None, share=0.0, others=None, *, videos=None, hand=0.0,
               level=.95) -> dict:
    """How far the mean of these times may be from the true mean of the job, with 95% confidence.

    offs: found minus true time of this same step, for each repeat of the exam.
    share: the part of `times` that the program measured. The rest was labelled by a person.

    More repeats shrink what differs from repeat to repeat. The spread of `times` holds that
    already, the random error of the program included, so it is not added again. An error that is
    always the same stays, however many repeats there are. It is known from the exam only, so its
    own uncertainty counts too. None means that nobody tested it, which is not the same as zero.
    times holds None where a repeat left this step out.
    others: from between_people. Then `anyone` is the range for everybody who could do the job,
    and `range` stays the one for the people who were filmed.
    videos: see like_before.
    hand: how far this time differs between two labellings by hand. The labels teach the program,
    so its times lean the same way, and more repeats do not help.
    level: how often the range holds the truth.
    """
    runs = like_before(times, videos)
    wider, times = math.sqrt((1 + runs) / (1 - runs)), [t for t in times if t is not None]
    offs = [] if offs is None else list(offs)
    constant = float(np.mean(offs)) if offs else None
    if len(times) < 2 or (share and len(offs) < 2):
        return {"constant": constant, "range": None, "anyone": None}
    always = share * abs(constant) if constant is not None and share else 0.
    unsure = share * _half(offs, level) if constant is not None and share else 0.
    here = wider * uneven(times) * _half(times, level)
    return {"constant": constant, "range": always + math.hypot(here, unsure, hand),
            "anyone": None if others is None
            else always + math.hypot(max(here, others), unsure, hand)}


def summary(times, within=.05, level=.95) -> dict:
    x = np.asarray(times, float)
    many = len(x) > 1
    return {"n": len(x), "mean": float(x.mean()), "median": float(np.median(x)),
            "spread_pct": float(100 * x.std(ddof=1) / x.mean()) if many else None,
            "within_pct": 100 * precision(x) if many else None,
            "needed": cycles_needed(x, within, level) if many else None}


def unusual(times, far=3.5) -> list[int]:
    """Places of times that lie far from the median (rule of Iglewicz and Hoaglin). Somebody should
    look at them. Nothing is ever left out by itself."""
    known = [t for t in times if t is not None]
    if len(known) < 5:
        return []
    middle = float(np.median(known))
    usual = float(np.median([abs(t - middle) for t in known])) or .02 * middle
    return [i for i, t in enumerate(times)
            if t is not None and .6745 * abs(t - middle) / max(usual, .02 * middle, 1e-9) > far]


def trend(starts, times, videos, level=.95) -> dict | None:
    """How much a repeat changed from the first to the last one of a recording, if it is certain.

    Only repeats of the same video are compared, because another person has another pace.
    """
    groups = [np.array([(a, t) for a, t, w in zip(starts, times, videos) if w == v]).T
              for v in set(videos)]
    df = len(times) - len(groups) - 1
    if df < 6:
        return None
    x, y = (np.concatenate([g[k] - g[k].mean() for g in groups]) for k in (0, 1))
    square = float((x * x).sum())
    if square < 1e-9:
        return None
    slope = float((x * y).sum()) / square
    unsure = t_for(df, level) * math.sqrt(float(((y - slope * x) ** 2).sum()) / df / square)
    long = max(max(a for a, w in zip(starts, videos) if w == v)
               - min(a for a, w in zip(starts, videos) if w == v) for v in set(videos))
    return {"change": slope * long, "range": unsure * long, "certain": abs(slope) > unsure}
