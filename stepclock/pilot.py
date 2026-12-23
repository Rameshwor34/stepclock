"""Compare independent stopwatch readings with approved video cycles from one pilot."""
import csv
import math
from pathlib import Path

import numpy as np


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
    gap = float(100 * (timed.mean() - watch.mean()) / watch.mean())
    return {"pairs": len(pairs), "stopwatch_mean_s": float(watch.mean()),
            "video_mean_s": float(timed.mean()), "bias_s": float((timed - watch).mean()),
            "mean_absolute_difference_s": float(np.abs(timed - watch).mean()),
            "difference_pct": gap, "within_5_pct": abs(gap) <= 5,
            "pilot_target_met": len(pairs) >= 20 and abs(gap) <= 5}
