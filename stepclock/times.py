"""From reviewed repeats to the times on the sheet. Excel, the PDF and the page all ask here.

A repeat keeps the times that were seen. The rating of an engineer turns them into the time of the
normal pace, and an allowance is added. How far each number may be off is worked out beside it.
"""
import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .metrics.timing import (
    between_people,
    cycles_needed,
    like_before,
    summary,
    time_error,
    uneven,
    unusual,
)
from .practice import PACED, UNITS, Practice, outputs
from .repeats import Repeat
from .sheet import JobSheet

NO_ERRORS: dict[str, Any] = {"offs": None, "share": {}, "why": None}
# A median or a trimmed mean of the same repeats is a little less certain than their mean.
WIDER = {"mean": 1., "median": 1.2533, "trimmed": 1.05}


@dataclass
class Case:
    """One repeat of the study. Nothing in the files that leave the study names the worker."""
    id: int
    repeat: Repeat
    worker: str = ""
    video: int = 0
    setup: bool = False


@dataclass
class Study:
    """The normal repeats of one job with everything that belongs to them, in one order."""
    sheet: JobSheet
    normal: list[Repeat]
    errors: dict[str, Any] = field(default_factory=lambda: NO_ERRORS)
    practice: Practice = field(default_factory=Practice)
    people: list = field(default_factory=list)
    videos: list = field(default_factory=list)

    def seen(self, step: int) -> list[float | None]:
        """The same thousandths of a second as in the Excel file. None: this step was left out."""
        return [round(t[step], 3) if step in t else None
                for t in (r.step_times() for r in self.normal)]

    def ratings(self, step: int) -> list[float]:
        where = self.videos or [None] * len(self.normal)
        return [self.practice.rating(step, v) for v in where]


def cases(rows) -> list[Case]:
    return [c if isinstance(c, Case) else Case(*c) for c in rows]


def study(sheet, rows, method) -> Study:
    normal = [c for c in cases(rows) if c.repeat.kind == "normal"]
    return Study(sheet, [c.repeat for c in normal], method.get("errors") or NO_ERRORS,
                 method.get("practice") or Practice(), [c.worker for c in normal],
                 [c.video for c in normal])


def offs_of(errors, step) -> list[float]:
    return [round(o[step], 3) for o in errors["offs"] or [] if step in o]


def filled(cells) -> list[float]:
    return [float(t or 0.) for t in cells]


def middle_of(values, how: str) -> float:
    if how == "median":
        return float(np.median(values))
    if how == "trimmed":            # as TRIMMEAN(…, 0.2) in Excel
        cut = int(len(values) * .1 + 1e-9)
        values = sorted(values)[cut:len(values) - cut]
    return float(np.mean(values))


def _uneven_share(a, b) -> float:
    """How much more the times at the normal pace differ than the times that were seen."""
    if len(a) < 2 or not np.std(b):
        return 1.
    return float(np.std(a) / np.mean(a) / (np.std(b) / np.mean(b)))


def _factor(a, b) -> float:
    """The same for the range of a mean, which also looks at how crooked the spread is."""
    a, b = ([t for t in x if t is not None] for x in (a, b))
    if len(a) < 2 or np.std(b) < 1e-9:
        return 1.
    return float(np.std(a) * uneven(a) / (np.std(b) * uneven(b)))


def of_step(st: Study, step) -> dict:
    """The statistics of one step. See step_statistics for the names."""
    p, rule = st.practice, st.practice.rule(step.id)
    cells, share = st.seen(step.id), st.errors["share"].get(step.id, 0.0)
    values = [t for t in cells if t is not None]
    per = 1 / rule.every if rule.every else len(values) / len(cells) if cells else 0.
    out: dict[str, Any] = {
        "id": step.id, "name": step.name, "label": step.label, "times": step.times,
        "n": len(values), "mean": None, "median": None, "spread_pct": None, "needed": None,
        "standard": None, "range": None, "anyone": None, "with_rating": None, "constant": None,
        "low": None, "high": None, "quarters": None, "by_program_pct": 100 * share, "per": per,
        "rating": rule.rating, "allowance": rule.allowance, "by": rule.by, "value": rule.value,
        "like_before": like_before(cells if rule.every else filled(cells), st.videos or None),
        "stretch": 1., "factor": 1., "unusual": []}
    if not sum(values):
        return out | ({"mean": 0., "median": 0., "standard": 0.} if values else {})
    # Each time at the normal pace of its own video, on the scale of the times that were seen.
    rates = st.ratings(step.id)
    rating = sum(t * r for t, r in zip(filled(cells), rates)) / sum(values)
    same = [None if t is None else t * r / rating for t, r in zip(cells, rates)]
    known = [t for t in same if t is not None]
    weight = rating * (1 + rule.allowance)
    base = summary(values, p.within, p.confidence)
    out |= {k: base[k] for k in ("mean", "median", "spread_pct")}
    out |= {"needed": cycles_needed(known, p.within, p.confidence) if len(known) > 1 else None,
            "rating": rating, "stretch": _uneven_share(known, values), "low": min(values),
            "like_before": like_before(same if rule.every else filled(same), st.videos or None),
            "high": max(values), "unusual": unusual(cells),
            "quarters": [float(q) for q in np.quantile(values, [.25, .75])],
            "standard": middle_of(known, p.middle) * per * weight}
    offs, common = offs_of(st.errors, step.id), {
        "videos": st.videos or None, "level": p.confidence,
        "hand": abs(st.errors.get("hand", {}).get(step.id, 0.))}
    if rule.every:
        e, scale = time_error(same, offs, share, between_people(
            same, st.people, p.confidence), **common), per * weight
    else:       # 0 where it did not happen, so not knowing how often widens the range too
        common["hand"] *= per
        e, scale = time_error(filled(same), offs, share * per, between_people(
            filled(same), st.people, p.confidence), **common), weight
    scale *= WIDER[p.middle]
    out["factor"] = _factor(*((same, cells) if rule.every else (filled(same), filled(cells))))
    out |= e | {k: None if e[k] is None else scale * e[k] for k in ("range", "anyone")}
    if out["range"] is not None:
        out["with_rating"] = math.hypot(
            out["range"], p.unsure * out["standard"] if rule.by in PACED else 0.)
    return out


def step_statistics(sheet, normal, errors=None, practice=None, people=None, videos=None):
    """errors: what the exam says about the program that measured these times. See Work.errors_of.

    practice: what the engineer entered. Without it, rating 1.00 and 12%.
    per: how often the step happens in one repeat. A box that is changed in every fifth repeat
    counts for a fifth of its time.
    range: the true standard time lies within plus or minus this, if rating and allowance are right.
    people: who did each repeat. anyone: the same range for a trained person who was not filmed.
    with_rating: the range with what the engineer said about how exact the rating is.
    stretch: how much more the times differ once each video has its own rating.
    """
    st = Study(sheet, normal, errors or NO_ERRORS, practice or Practice(), people or [],
               videos or [])
    return [of_step(st, step) for step in sheet.steps]


def stated(sheet, practice) -> bool:
    """Did a person say how often a step happens, in place of the video?"""
    return any(practice.rule(s.id).every for s in sheet.steps)


def whole_repeat(sheet, normal, errors=None, practice=None, people=None, videos=None) -> dict:
    """The same for the whole repeat. A late edge makes one step longer and the next one shorter,
    so the total is safer than its steps. If a person said how often a step happens, the ranges
    are added, which is an upper limit."""
    st = Study(sheet, normal, errors or NO_ERRORS, practice or Practice(), people or [],
               videos or [])
    p, errors = st.practice, st.errors
    timed = [s for s in (of_step(st, step) for step in sheet.steps) if s["n"]]
    standard = sum(s["standard"] for s in timed) if timed else None
    tested = timed and all(s["constant"] is not None for s in timed)
    out: dict[str, Any] = {
           "standard": standard,
           "constant": sum(float(s["constant"] * s["per"]) for s in timed) if tested else None,
           "range": None, "anyone": None, "with_rating": None, "needed": None, "stretch": 1.,
           "factor": 1., "like_before": 0., "hand": 0.,
           "added": p.added, "unit": p.unit} | outputs(standard, p, timed)
    if not timed:
        return out
    rows = {s["id"]: (filled(st.seen(s["id"])), st.ratings(s["id"]), s) for s in timed}
    plain = [float(sum(v)) for v in zip(*(
        [t * s["rating"] * (1 + s["allowance"]) for t in cells] for cells, _, s in rows.values()))]
    total = [float(sum(v)) for v in zip(*(
        [t * r * (1 + s["allowance"]) for t, r in zip(cells, rates)]
        for cells, rates, s in rows.values()))]
    out["stretch"] = _uneven_share(total, plain) if sum(plain) else 1.
    if len(total) > 1 and sum(total) > 0:
        out["needed"] = cycles_needed(total, p.within, p.confidence)
    out["like_before"] = like_before(total, st.videos or None)
    out["factor"] = _factor(total, plain)
    weight = {s["id"]: s["rating"] * (1 + s["allowance"]) for s in timed}
    out["hand"] = abs(sum(weight[k] * errors.get("hand", {}).get(k, 0.) for k in weight))
    if any(s["range"] is None for s in timed):
        return out
    if stated(sheet, p):
        out |= {"range": sum(s["range"] for s in timed),
                "anyone": None if any(s["anyone"] is None for s in timed)
                else sum(s["anyone"] for s in timed)}
    else:
        share = {k: errors["share"].get(k, 0.0) for k in weight}
        offs = [sum(weight[k] * share[k] * round(o.get(k, 0.0), 3) for k in weight)
                for o in errors["offs"] or []]
        e = time_error(total, offs, float(any(share.values())),
                       between_people(total, st.people, p.confidence), videos=st.videos or None,
                       hand=out["hand"], level=p.confidence)
        out |= {k: e[k] and WIDER[p.middle] * e[k] for k in ("range", "anyone")}
    paced = sum(s["standard"] for s in timed if s["by"] in PACED)
    out["with_rating"] = math.hypot(out["range"], p.unsure * paced)     # one eye rates all steps
    return out


# ---- jobs that belong together ----
def in_order_of(main: JobSheet, variant: JobSheet, r: Repeat) -> Repeat:
    """A repeat of a variant with its times on the steps of the main job. Each step keeps its
    seconds, and the repeat keeps its start and its length."""
    number = {name.casefold(): k for k, name in main.names.items()}
    times = {number[variant.names[k].casefold()]: t for k, t in r.step_times().items()}
    at, ends = r.start, {}
    for k in sorted(times):
        at += times[k]
        ends[k] = at
    return Repeat(r.start, ends, r.kind, {})


def _overlap(a: Case, b: Case) -> float:
    """The seconds that two repeats share, as a part of the shorter one."""
    x, y = a.repeat, b.repeat
    return (min(x.end, y.end) - max(x.start, y.start)) / min(x.end - x.start, y.end - y.start)


def together(lanes: dict[str, list[Case]]) -> list[dict[str, Case]]:
    """Repeats of several lanes that happened at the same time, as [{lane: repeat}]."""
    first, *others = lanes
    out = []
    for c in lanes[first]:
        one = {first: c}
        for name in others:
            meet = [o for o in lanes[name] if o.video == c.video and _overlap(c, o) > .5]
            if meet:
                one[name] = max(meet, key=lambda o: _overlap(c, o))
        if len(one) == len(lanes):
            out.append(one)
    return out


def lanes_chart(sheets: dict[str, JobSheet], lanes: dict[str, list[Case]]) -> dict | None:
    """Who does what at which moment of an average cycle, and how long each one waits.

    A cycle lasts from the first start to the last end of its lanes. The next cycle may begin
    before that, so this says how the lanes fit together, not how many pieces come out.
    """
    sets = together(lanes)
    if not sets:
        return None
    begins = [min(c.repeat.start for c in one.values()) for one in sets]
    cycle = [max(c.repeat.end for c in one.values()) - b for one, b in zip(sets, begins)]
    out = []
    for name, sheet in sheets.items():
        bars = []
        for s in sheet.steps:
            at = [(one[name].repeat.ends[s.id] - one[name].repeat.step_times()[s.id] - b,
                   one[name].repeat.step_times()[s.id])
                  for one, b in zip(sets, begins) if s.id in one[name].repeat.ends]
            if at:
                bars.append({"step": s.id, "name": s.label, "n": len(at),
                             "at": float(np.mean([a for a, _ in at])),
                             "long": float(np.mean([t for _, t in at]))})
        busy = [one[name].repeat.end - one[name].repeat.start for one in sets]
        out.append({"job": sheet.job, "lane": sheet.lane, "bars": bars,
                    "busy": float(np.mean(busy)), "share": float(np.sum(busy) / np.sum(cycle))})
    return {"cycles": len(sets), "cycle": float(np.mean(cycle)), "lanes": out}


# ---- two studies side by side ----
def welch(a, b, level=.95) -> dict:
    """How far two means are apart, and how sure that is, when both spreads may differ."""
    from .metrics.timing import t_for
    va, vb = (float(np.var(x, ddof=1)) / len(x) for x in (a, b))
    apart = float(np.mean(b) - np.mean(a))
    if va + vb < 1e-15:
        return {"difference": apart, "range": 0.}
    df = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
    return {"difference": apart, "range": t_for(max(1, int(df)), level) * math.sqrt(va + vb)}


def compare(one: Study, two: Study) -> dict:
    """Before and after, step by step by name, in standard seconds of one repeat."""
    def standard(st):
        out = {}
        for s in st.sheet.steps:
            rule = st.practice.rule(s.id)
            often = 1 / rule.every if rule.every else 1.
            cells = st.seen(s.id)
            values = [t for t in cells if t is not None] if rule.every else filled(cells)
            rates = [r for t, r in zip(cells, st.ratings(s.id)) if t is not None or not rule.every]
            out[s.name.casefold()] = (s.name, [t * r * (1 + rule.allowance) * often
                                               for t, r in zip(values, rates)])
        return out
    a, b = standard(one), standard(two)
    level = min(one.practice.confidence, two.practice.confidence)
    rows = []
    for key in [*a, *(k for k in b if k not in a)]:
        x, y = a.get(key, (None, []))[1], b.get(key, (None, []))[1]
        row = {"name": (a.get(key) or b[key])[0], "before": float(np.mean(x)) if x else None,
               "after": float(np.mean(y)) if y else None, "difference": None, "range": None}
        if len(x) > 1 and len(y) > 1:
            row |= welch(x, y, level)
        rows.append(row)
    wholes = [[sum(v) for v in zip(*(x for _, x in d.values() if len(x) == len(st.normal)))]
              for d, st in ((a, one), (b, two))]
    whole: dict[str, Any] = {"before": sum(r["before"] or 0 for r in rows),
             "after": sum(r["after"] or 0 for r in rows)}
    if all(len(w) > 1 for w in wholes):
        whole |= welch(wholes[0], wholes[1], level)
        whole["difference"] = whole["after"] - whole["before"]
    else:
        whole |= {"difference": whole["after"] - whole["before"], "range": None}
    sure = whole["range"] is not None and abs(whole["difference"]) > whole["range"]
    return {"steps": rows, "whole": whole, "certain": sure}


def in_unit(seconds: float, unit: str) -> float:
    return seconds / UNITS[unit]



def counts(all_: list[Case]) -> Counter:
    return Counter("setup" if c.setup else c.repeat.kind for c in all_)
