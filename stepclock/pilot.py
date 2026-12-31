"""Compare independent stopwatch readings with approved video cycles from one pilot."""
import csv
import math
from pathlib import Path

import numpy as np

from .metrics.timing import like_before

NEED = 40           # pairs. With 20, a tool that is right passes in less than half of all pilots
LIMIT = 5.0         # percent


def t95(df: int) -> float:
    """Student's t for a one-sided 95% limit (series of Fisher and Cornish, good from 5 up)."""
    z = 1.644854
    return (z + (z**3 + z) / 4 / df + (5 * z**5 + 16 * z**3 + 3 * z) / 96 / df**2
            + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / 384 / df**3)


def agreement(timed, watch, limit=LIMIT) -> dict:
    """Does the program agree with the stopwatch within the limit, and is that proven?

    A small difference of the means proves nothing: with few cycles, a tool that is 5% wrong shows
    less than 5% half the time. So this asks the other way round. The whole range of what the true
    difference may be has to lie within the limit. A tool that is just outside then passes 1 time
    in 20. The pairs are compared as ratios, because a long cycle may be off by more seconds.

    The pairs stand in the order of the video. None: no reading for this cycle. Where one error
    resembles the one before it, 40 cycles say less than 40 independent ones, and the range is
    wider by the same rule as in the standard times.
    """
    gaps = [None if a is None or b is None else math.log(a) - math.log(b)
            for a, b in zip(timed, watch)]
    known, runs = [g for g in gaps if g is not None], like_before(gaps)
    mean, wide = float(np.mean(known)), None
    if len(known) > 1:
        half = (t95(len(known) - 1) * float(np.std(known, ddof=1)) / math.sqrt(len(known))
                * math.sqrt((1 + runs) / (1 - runs)))
        wide = [100 * math.expm1(mean - half), 100 * math.expm1(mean + half)]
    return {"difference_pct": 100 * math.expm1(mean), "range_pct": wide, "like_before": runs,
            "limit_pct": limit,
            "proven": wide is not None and wide[0] >= -limit and wide[1] <= limit}


def set_limit(store, percent: float, who: str) -> float:
    """Written down with a date, so that everybody can see if it came after the readings."""
    if not math.isfinite(percent) or not 0 < percent <= 25:
        raise ValueError("the limit is a number of percent above 0, up to 25")
    store.change_setting("pilot_limit", percent, who)
    return percent


def _read(path, cycles, names) -> dict:
    """{step, or None for the whole cycle: {repeat: seconds}}"""
    found: dict[int | None, dict[int, float]] = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        for r in csv.DictReader(source):
            key, value = int(r["repeat"]), float(r["seconds"])
            step = int(r["step"]) if (r.get("step") or "").strip() else None
            if not math.isfinite(value) or value <= 0:
                raise ValueError("stopwatch times must be positive finite seconds")
            if step is not None and step not in names:
                raise ValueError(f"this job has no step {step}")
            mine = found.setdefault(step, {})
            if key in mine or key not in cycles:
                raise ValueError(f"repeat {key} is duplicated or lacks a normal following cycle")
            mine[key] = value
    if not found:
        raise ValueError("expected a CSV with repeat,seconds and one row per cycle")
    return found


def _row(timed: dict, watch: dict, limit) -> dict:
    """timed holds every cycle in the order of the video, watch the ones with a reading."""
    both = [(timed[k], watch[k]) for k in timed if k in watch]
    a, b = (np.array(v) for v in zip(*both))
    result = agreement([timed[k] if k in watch else None for k in timed],
                       [watch.get(k) for k in timed], limit)
    return {"pairs": len(both), "stopwatch_mean_s": float(b.mean()),
            "video_mean_s": float(a.mean()), "bias_s": float((a - b).mean()),
            "mean_absolute_difference_s": float(np.abs(a - b).mean()), **result,
            "pairs_needed": NEED, "pilot_target_met": len(both) >= NEED and result["proven"]}


def compare_watch(store, job, video, path):
    if not store.approved_by(job):
        raise ValueError("approve the reviewed study before comparing with the stopwatch")
    store.video(video)
    limit, names = store.setting("pilot_limit", LIMIT), store.job(job).names
    repeats = store.repeats(video, job, approved=1)
    cycles, steps = {}, {}
    for (key, first), (_, second) in zip(repeats, repeats[1:]):
        if first.kind != "normal" or second.kind != "normal":
            continue
        if abs(second.start - first.end) > .5 * (first.end - first.start):
            continue
        if second.start > first.start:
            cycles[key], steps[key] = second.start - first.start, first.step_times()
    read = _read(path, cycles, names)
    whole = read.pop(None, None)
    by_step = []
    for step, watch in sorted((k, w) for k, w in read.items() if k is not None):
        timed = {k: s[step] for k, s in steps.items() if step in s}
        if lost := sorted(set(watch) - set(timed)):
            raise ValueError(f"repeat {lost[0]} has no step {step}")
        by_step.append({"step": step, "name": names[step], **_row(timed, watch, limit)})
    out = {"job": job, "video": video, "limit_pct": limit,
           "limit_set": next((n["made"] for n in reversed(store.notes("setting", "pilot_limit"))),
                             None),
           "steps": by_step}
    if whole:
        out |= _row(cycles, whole, limit)
    earlier = store.notes("pilot", job)
    out["earlier"] = len(earlier)
    out["limit_changed_after_a_result"] = any(n["new"]["limit_pct"] != limit for n in earlier)
    store.note("pilot", job, None, new={"video": video, "limit_pct": limit,
                                        "pairs": out.get("pairs"),
                                        "difference_pct": out.get("difference_pct")})
    return out


def rows_of(result: dict) -> list[dict]:
    """The whole cycle first, then each step that was read."""
    whole = [{"name": "Whole cycle", **result}] if "pairs" in result else []
    return whole + [{**s, "name": f"{s['step']}  {s['name']}"} for s in result["steps"]]


def said(row: dict) -> str:
    if row["pilot_target_met"]:
        return "agrees"
    if row["pairs"] < NEED:
        return f"too few, {NEED} are needed"
    low, high = row["range_pct"]
    return "differs" if low > row["limit_pct"] or high < -row["limit_pct"] else "not proven"


HEAD = ("", "Pairs", "Stopwatch, s", "Video, s", "Difference", "It lies between", "Result")


def cells(row: dict) -> list[str]:
    wide = row["range_pct"]
    return [row["name"], str(row["pairs"]), f"{row['stopwatch_mean_s']:.2f}",
            f"{row['video_mean_s']:.2f}", f"{row['difference_pct']:+.1f}%",
            f"{wide[0]:+.1f}% and {wide[1]:+.1f}%" if wide else "unknown", said(row)]


def notes_of(result: dict) -> list[str]:
    out = [f"Agrees means: with 95% confidence, the difference lies within "
           f"{result['limit_pct']:g}% to both sides, shown by at least {NEED} cycles."]
    if result["limit_set"]:
        out.append(f"This limit was written down on {result['limit_set'][:10]}.")
    if result["earlier"]:
        out.append(f"This job was compared {result['earlier']} times before.")
    if result["limit_changed_after_a_result"]:
        out.append("The limit was changed after an earlier result.")
    if any(r["like_before"] > .1 for r in rows_of(result)):
        out.append("Errors that resemble the one before came in runs. The range is wider for it.")
    return out


def table(result: dict) -> str:
    """The same as on the PDF, for a terminal."""
    rows = [HEAD, *(cells(r) for r in rows_of(result))]
    wide = [max(len(r[i]) for r in rows) for i in range(len(HEAD))]
    lines = ["  ".join(c.ljust(w) if i in (0, 6) else c.rjust(w)
                       for i, (c, w) in enumerate(zip(r, wide))).rstrip() for r in rows]
    return "\n".join([*lines, "", *notes_of(result)])


def pdf(result: dict, title: str) -> bytes:
    from io import BytesIO

    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Spacer

    from .app import pdf as page
    out = BytesIO()
    rows = [HEAD, *(cells(r) for r in rows_of(result))]
    body = [[page.line(c, 9, i == 0, page.WHITE if i == 0 else page.INK) for c in row]
            for i, row in enumerate(rows)]
    SimpleDocTemplate(out, pagesize=landscape(A4), title=f"{title}, stopwatch", leftMargin=40,
                      rightMargin=40, topMargin=40, bottomMargin=40).build([
                          page.line(title, 18, True),
                          page.line("Compared with an independent stopwatch", 12), Spacer(1, 12),
                          page.table(body, [190, 45, 85, 75, 80, 150, 135]), Spacer(1, 12),
                          *(page.line(n) for n in notes_of(result))])
    return out.getvalue()
