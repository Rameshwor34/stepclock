"""Compare independent stopwatch readings with approved video cycles from one pilot."""
import csv
import math
from pathlib import Path

import numpy as np

NEED = 40           # pairs. With 20, a tool that is right passes in less than half of all pilots
LIMIT = 5.0         # percent


def t95(df: int) -> float:
    """Student's t for a one-sided 95% limit (series of Fisher and Cornish, good from 5 up)."""
    z = 1.644854
    return (z + (z**3 + z) / 4 / df + (5 * z**5 + 16 * z**3 + 3 * z) / 96 / df**2
            + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / 384 / df**3)


def agreement(timed, watch) -> dict:
    """Does the program agree with the stopwatch within 5%, and is that proven?

    A small difference of the means proves nothing: with few cycles, a tool that is 5% wrong shows
    less than 5% half the time. So this asks the other way round. The whole range of what the true
    difference may be has to lie within 5%. A tool that is 5% wrong then passes 1 time in 20.
    The pairs are compared as ratios, because a long cycle may be off by more seconds.
    """
    gaps = np.log(np.asarray(timed, float)) - np.log(np.asarray(watch, float))
    mean, wide = float(gaps.mean()), None
    if len(gaps) > 1:
        half = t95(len(gaps) - 1) * float(gaps.std(ddof=1)) / math.sqrt(len(gaps))
        wide = [100 * math.expm1(mean - half), 100 * math.expm1(mean + half)]
    return {"difference_pct": 100 * math.expm1(mean), "range_pct": wide,
            "proven_within_5_pct": wide is not None and wide[0] >= -LIMIT and wide[1] <= LIMIT}


def compare_watch(store, job, video, path):
    if not store.approved_by(job):
        raise ValueError("approve the reviewed study before comparing with the stopwatch")
    store.video(video)
    repeats = store.repeats(video, job, approved=1)
    cycles = {}
    for (key, first), (_, second) in zip(repeats, repeats[1:]):
        if first.kind != "normal" or second.kind != "normal":
            continue
        if abs(second.start - first.end) > .5 * (first.end - first.start):
            continue
        if second.start > first.start:
            cycles[key] = second.start - first.start
    pairs = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        for r in csv.DictReader(source):
            key = int(r["repeat"])
            value = float(r["seconds"])
            if not math.isfinite(value) or value <= 0:
                raise ValueError("stopwatch times must be positive finite seconds")
            if key in pairs or key not in cycles:
                raise ValueError(f"repeat {key} is duplicated or lacks a normal following cycle")
            pairs[key] = value
    if not pairs:
        raise ValueError("expected a CSV with repeat,seconds and one row per cycle")
    watch = np.array(list(pairs.values()))
    timed = np.array([cycles[k] for k in pairs])
    result = agreement(timed, watch)
    return {"pairs": len(pairs), "stopwatch_mean_s": float(watch.mean()),
            "video_mean_s": float(timed.mean()), "bias_s": float((timed - watch).mean()),
            "mean_absolute_difference_s": float(np.abs(timed - watch).mean()),
            **result, "pairs_needed": NEED,
            "pilot_target_met": len(pairs) >= NEED and result["proven_within_5_pct"]}
