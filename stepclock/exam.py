"""The test that decides whether to go on: three methods, unseen repeats, fixed limits.

The order matters. All methods learn from the learning repeats. The tuning repeats pick the
method. Only then are the exam repeats read, once.
"""
import math
from dataclasses import dataclass

import numpy as np

from . import HZ
from .metrics.edges import f1, score, step_times
from .metrics.timing import time_error
from .repeats import Repeat, row, spans, to_path
from .sheet import JobSheet
from .steps.dtw import Warp
from .steps.model import StepModel

FAR = 1e6       # seconds between two videos, so that their repeats never meet


@dataclass
class PlainAverage:
    """The opponent: every repeat gets the usual share of time for each step.

    It is told where each exam repeat starts and ends, which the other methods must find. So
    beating it on the edges in between is harder than it looks.
    """
    shares: dict[int, float]

    @classmethod
    def train(cls, repeats):
        rs = [r for r in repeats if r.kind == "normal"]
        steps = set.intersection(*(set(r.ends) for r in rs))
        return cls({k: float(np.mean([(r.ends[k] - r.start) / (r.end - r.start) for r in rs]))
                    for k in sorted(steps)})

    def place(self, start, end) -> Repeat:
        return Repeat(start, {k: start + s * (end - start) for k, s in self.shares.items()})


def labelled_means(learn, truth, sheet: JobSheet) -> dict:
    """The cheapest opponent: the mean step times of the labelled repeats, and no video at all.

    It cannot find a repeat or an edge, so only its step times get a score.
    """
    def times(repeats):
        return [r.step_times() for r in repeats if r.kind == "normal"
                and set(r.ends) == set(sheet.names)]
    return score([], truth) | step_times(times(learn), times(truth))


def _inside(found, truth):
    """Only what lies in the labelled stretches. Elsewhere nobody knows what is right."""
    groups = [(g[0].start, g[-1].end) for g in spans(truth)]
    return [r for r in found if any(a <= (r.start + r.end) / 2 <= b for a, b in groups)]


def _shift(r: Repeat, by: float) -> Repeat:
    return Repeat(r.start + by, {k: t + by for k, t in r.ends.items()}, r.kind)


def _score(videos, which, guess) -> dict:
    """guess(video, its true repeats) gives the found repeats."""
    pred, true, in_pauses = [], [], []
    for i, v in enumerate(videos):
        if v[which]:
            found = guess(v, v[which])
            counted = _inside(found, v[which])
            pred += [_shift(r, i * FAR) for r in counted]
            true += [_shift(r, i * FAR) for r in v[which]]
            first, last = min(r.start for r in v[which]), max(r.end for r in v[which])
            in_pauses += [r.start for r in found if r not in counted
                          and first <= (r.start + r.end) / 2 <= last]
    return score(pred, true) | {"in_pauses": in_pauses}


def minutes(videos, *which) -> float:
    return sum(g[-1].end - g[0].start for v in videos for w in which for g in spans(v[w])) / 60


def _before_exam(v: dict) -> dict:
    """The part of a video that the methods may see before the exam opens.

    Its pictures count too, not only its labels. Without this cut, they set the centre of the
    features and moved the first layers of the step model a little.
    """
    mine = [r for which in ("learn", "tune") for r in v[which]]
    if not mine:
        return v | {"x": v["x"][:0]}
    first, last = min(r.start for r in mine), max(r.end for r in mine)
    a = max((row(r.end) for r in v["exam"] if r.end <= first), default=0)
    b = min((row(r.start) for r in v["exam"] if r.start >= last), default=len(v["x"]))
    return {"x": v["x"][a:b], "exam": [],
            **{k: [_shift(r, -a / HZ) for r in v[k]] for k in ("learn", "tune")}}


def _paths(videos, which):
    return [(v["x"], to_path(v[which], len(v["x"]))) for v in videos if v[which]]


def run(videos: list[dict], sheet: JobSheet, rounds=300, dev="cpu", before_exam=lambda: None):
    """videos: [{"x": features, "learn": repeats, "tune": repeats, "exam": repeats}].

    before_exam is called after the last choice and before the first look at the exam.
    """
    learn = [r for v in videos for r in v["learn"]]
    if not learn or not any(v["tune"] for v in videos):
        raise ValueError("the exam needs repeats to learn from and repeats to tune with")
    seen = [_before_exam(v) for v in videos]
    methods: dict = {"matching": Warp.train([(v["x"], v["learn"]) for v in seen if v["learn"]])}
    if len(sheet.steps) > 1:
        methods["step model"] = StepModel.train(
            _paths(seen, "learn"), len(sheet.steps), sheet.required, _paths(seen, "tune"), rounds,
            dev=dev)

    def finds(m):
        return lambda v, true: m.repeats(v["x"])
    tune = {name: _score(seen, "tune", finds(m)) for name, m in methods.items()}

    def rank(name):
        s = tune[name]
        edge = s["edge_median"] if math.isfinite(s["edge_median"]) else math.inf
        return s["of"] - s["found"] + s["false"], edge
    chosen = min(methods, key=rank)
    before_exam()

    plain = PlainAverage.train(learn)
    result = {name: _score(videos, "exam", finds(m)) for name, m in methods.items()}
    result["plain average"] = _score(
        videos, "exam", lambda v, true: [plain.place(r.start, r.end) for r in true])
    spent = minutes(videos, "learn", "tune")
    rows, verdict = decide(result[chosen], result["plain average"]["inner_median"], spent)
    return {"chosen": chosen, "tune": tune, "exam": result, "rows": rows, "verdict": verdict,
            "label_minutes": spent, "learned_from": len(learn), "model": methods[chosen]}


def decide(s: dict, average: float, label_minutes: float):
    """The limits of the roadmap. Returns (name, value, verdict) for each row, and the worst."""
    def grade(value, good, fair):
        return "pass" if value <= good else "again" if value <= fair else "stop"

    share = s["found"] / s["of"] if s["of"] else 0
    found = "pass" if share >= .9 else "again" if share >= .8 else "stop"
    if found == "pass" and s["false"] > 1:
        found = "again"
    better = 1 - s["inner_median"] / average if average > 0 else math.nan
    rows = [
        ("Repeats found", f"{s['found']} of {s['of']}, {s['false']} false", found),
        ("Error in the time of one repeat", f"{s['repeat_error_pct']:.1f}%",
         grade(s["repeat_error_pct"], 5, 8)),
        ("Step edge, median error", f"{s['edge_median']:.2f} s", grade(s["edge_median"], .5, .8)),
        ("Against the plain average", f"{100 * better:.0f}% better",
         "pass" if better >= .25 else "again" if better > 0 else "stop"),
        ("Video you had to label", f"{label_minutes:.0f} min", grade(label_minutes, 30, 45)),
    ]
    order = ["pass", "again", "stop"]
    return rows, max((v for *_, v in rows), key=order.index)


def report(result: dict, sheet: JobSheet, noise: float | None) -> str:
    word = {"pass": "PASS", "again": "ONE MORE WEEKEND", "stop": "STOP"}[result["verdict"]]
    out = [f"# Exam of {sheet.job}, version {sheet.version}: {word}", ""]
    if noise is None:
        out += ["Your own noise floor is unknown. Label some repeats again, a day later.", ""]
    elif noise > .3:
        out += [f"**Your two labellings differ by {noise:.2f} s in the median, more than 0.3 s. "
                "Fix the step sheet first, not the model.**", ""]
    else:
        out += [f"Your two labellings differ by {noise:.2f} s in the median.", ""]
    chosen = result["exam"][result["chosen"]]
    wrong = [f"{sheet.names[k]} comes out {abs(p):.0f}% too {'long' if p > 0 else 'short'}"
             for k, p in chosen["step_error_pct"].items()
             if abs(p) > 10 and abs(chosen["step_error_s"][k]) > .1]
    if wrong:
        out += [f"**Do not trust every step time yet: {', '.join(wrong)}.** The five limits below "
                "do not see this, because the whole repeat can still be right.", ""]
    out += [f"Method: {result['chosen']}, picked on the tuning repeats before the exam was read. "
            f"It learned from {result['learned_from']} repeats.", "",
            "| Measure | Result | Verdict |", "|---|---|---|",
            *(f"| {a} | {b} | {c} |" for a, b, c in result["rows"]), "", "## All methods", "",
            "| Method | Found | False | Repeat time | Edges inside, median | Edge, worst tenth |",
            "|---|---|---|---|---|---|"]
    for name, s in result["exam"].items():
        found = [f"{s['found']} of {s['of']}", s["false"], f"{s['repeat_error_pct']:.1f}%"]
        if name == "plain average":             # it was told where each repeat starts and ends
            found = ["given", "given", "given"]
        out.append("| " + " | ".join(map(str, [name, *found, f"{s['inner_median']:.2f} s",
                                               f"{s['edge_worst_tenth']:.2f} s"])) + " |")
    if chosen["in_pauses"]:
        where = ", ".join(f"{t:.0f} s" for t in chosen["in_pauses"])
        out += ["", f"It found {len(chosen['in_pauses'])} more in a pause between your exam "
                f"repeats, starting at {where}. Nobody labelled that pause, so they count neither "
                "way. Look whether they are real."]
    out += ["", "## Is each step time right?", "",
            "| Step | Mean error | Known within | Share |", "|---|---|---|---|"]
    known = {k: time_error([o[k] for o in chosen["step_offs"]])["range"] for k in sheet.names}
    out += [f"| {sheet.names[k]} | {chosen['step_error_s'][k]:+.2f} s | "
            f"{'one repeat only' if known[k] is None else f'±{known[k]:.2f} s'} | {p:+.0f}% |"
            for k, p in chosen["step_error_pct"].items()]
    out += ["", f"{chosen['misbooked_pct']:.1f}% of the time is booked on the wrong step."]
    out += ["", "## Always early or always late?", "", "| Edge | Mean error |", "|---|---|"]
    names = {0: "Start of the repeat"} | {k: f"End of {v}" for k, v in sheet.names.items()}
    bias = chosen["bias"]
    out += [f"| {names[k]} | {v:+.2f} s |" for k, v in bias.items()]
    return "\n".join(out) + "\n"


def compare(x, learn, test_x, truth, sheet, counts=(1, 3, 5, 10), rounds=300, dev="cpu",
            transfer=None, alone=None):
    """Train only on the support clip. Test can come from another worker or camera.

    alone: {person: their own labels of the same stretch}, for one more look at the main number.
    """
    learn = [r for r in learn if r.kind == "normal"]
    if not counts or min(counts) < 1 or max(counts) > min(10, len(learn)):
        raise ValueError("need enough normal learning repeats for each count (maximum 10)")
    if not any(r.kind == "normal" for r in truth):
        raise ValueError("need normal evaluation repeats")
    out = []
    for c in counts:
        rs = learn[:c]
        a = max(0, row(rs[0].start) - 1)
        b = min(len(x), row(rs[-1].end) + 1)
        support = x[a:b]
        labels = to_path(rs, len(x))[a:b]
        cut = [(support, [_shift(r, -a / HZ) for r in rs])]
        plain = PlainAverage.train(rs)
        guesses = {"plain average": [plain.place(r.start, r.end) for r in truth],
                   "matching": Warp.train(cut).repeats(test_x),
                   "average of matches": Warp.train(cut, blend=True).repeats(test_x)}

        def fit(inputs, target, augment=False, labels=labels):
            net = StepModel.train([(inputs, labels)], len(sheet.steps), sheet.required,
                                  rounds=rounds, dev=dev, augment=augment)
            return net.repeats(target)

        guesses["step model"] = fit(support, test_x)
        if transfer is not None:
            guesses["augmented"] = fit(support, test_x, True)
            guesses["shared"] = fit(transfer.transform(support), transfer.transform(test_x))
            guesses["edge detector"] = transfer.refine(test_x, guesses["step model"])
        result = {"labels": c}
        reference = to_path(truth, len(test_x))
        for name, pred in guesses.items():
            found = _inside(pred, truth)
            scores = score(found, truth)
            predicted = to_path([Repeat(r.start, r.ends) for r in found], len(test_x))
            predicted[reference < 0] = -1
            if alone:
                scores["by_person"] = {who: score(_inside(pred, rs), rs)["misbooked_pct"]
                                       for who, rs in alone.items()}
            scores["f1"] = {str(q): f1(predicted, reference, q) for q in (.1, .25, .5)}
            result[name] = scores
        result["labelled means"] = labelled_means(rs, truth, sheet)
        out.append(result)
    return out


def learning_curve(x, learn, exam, sheet: JobSheet, counts=(1, 3, 5, 10), rounds=300, dev="cpu",
                   transfer=None):
    """Internal edge errors for one video with disjoint learning and evaluation stretches."""
    if any(min(r.end, t.end) > max(r.start, t.start) for r in learn for t in exam):
        raise ValueError("learning and evaluation repeats overlap")
    rows = compare(x, learn, x, exam, sheet, counts, rounds, dev, transfer)
    return [{k: v["inner_median"] if isinstance(v, dict) else v for k, v in result.items()
             if k != "labelled means"} for result in rows]      # those have no edges
