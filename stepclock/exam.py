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
from .words import Listed, say, tell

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
        raise ValueError(say("the exam needs repeats to learn from and repeats to tune with"))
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


def percent(x):
    return say("{x:.1f}%", x=float(x))


def seconds(x):
    return say("{x:.2f} s", x=float(x))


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
        (say("Repeats found"), say("{found} of {all}, {false} false", found=s["found"],
                                   all=s["of"], false=s["false"]), found),
        (say("Error in the time of one repeat"), percent(s["repeat_error_pct"]),
         grade(s["repeat_error_pct"], 5, 8)),
        (say("Step edge, median error"), seconds(s["edge_median"]),
         grade(s["edge_median"], .5, .8)),
        (say("Against the plain average"), say("{better:.0f}% better", better=100 * better),
         "pass" if better >= .25 else "again" if better > 0 else "stop"),
        (say("Video you had to label"), say("{minutes:.0f} min", minutes=float(label_minutes)),
         grade(label_minutes, 30, 45)),
    ]
    order = ["pass", "again", "stop"]
    return rows, max((v for *_, v in rows), key=order.index)


VERDICT = {"pass": say("PASS"), "again": say("ONE MORE WEEKEND"), "stop": say("STOP")}
GRADE = {"pass": say("pass"), "again": say("again"), "stop": say("stop")}
METHOD = {"matching": say("matching"), "step model": say("step model"),
          "plain average": say("plain average")}


def _table(*rows) -> list:
    head, *rest = (Listed(["| ", Listed(r, " | "), " |"], "") for r in rows)
    return [head, "|" + "---|" * len(rows[0]), *rest]


def report(result: dict, sheet: JobSheet, noise: float | None, language="en") -> str:
    out: list = [say("# Exam of {job}, version {version}: {verdict}", job=sheet.job,
                     version=sheet.version, verdict=VERDICT[result["verdict"]]), ""]
    if noise is None:
        out += [say("Your own noise floor is unknown. Label some repeats again, a day later."), ""]
    elif noise > .3:
        out += [say("**Your two labellings differ by {noise:.2f} s in the median, more than "
                    "{most:.1f} s. Fix the step sheet first, not the model.**", noise=float(noise),
                    most=.3), ""]
    else:
        out += [say("Your two labellings differ by {noise:.2f} s in the median.",
                    noise=float(noise)), ""]
    chosen = result["exam"][result["chosen"]]
    wrong = [say("{step} comes out {p:.0f}% too long", step=sheet.names[k], p=abs(p)) if p > 0 else
             say("{step} comes out {p:.0f}% too short", step=sheet.names[k], p=abs(p))
             for k, p in chosen["step_error_pct"].items()
             if abs(p) > 10 and abs(chosen["step_error_s"][k]) > .1]
    if wrong:
        out += [say("**Do not trust every step time yet: {wrong}.** The five limits below do not "
                    "see this, because the whole repeat can still be right.",
                    wrong=Listed(wrong)), ""]
    out += [say("Method: {method}, picked on the tuning repeats before the exam was read. It "
                "learned from {n} repeats.", method=METHOD.get(result["chosen"], result["chosen"]),
                n=result["learned_from"]), "",
            *_table((say("Measure"), say("Result"), say("Verdict")),
                    *((a, b, GRADE[c]) for a, b, c in result["rows"])), "",
            say("## All methods"), ""]
    rows = []
    for name, s in result["exam"].items():
        found = [say("{found} of {all}", found=s["found"], all=s["of"]), s["false"],
                 percent(s["repeat_error_pct"])]
        if name == "plain average":             # it was told where each repeat starts and ends
            found = [say("given")] * 3
        rows.append((METHOD.get(name, name), *found, seconds(s["inner_median"]),
                     seconds(s["edge_worst_tenth"])))
    out += _table((say("Method"), say("Found"), say("False"), say("Repeat time"),
                   say("Edges inside, median"), say("Edge, worst tenth")), *rows)
    if chosen["in_pauses"]:
        out += ["", say("It found {n} more in a pause between your exam repeats, starting at "
                        "{where}. Nobody labelled that pause, so they count neither way. Look "
                        "whether they are real.", n=len(chosen["in_pauses"]),
                        where=Listed([say("{t:.0f} s", t=float(t)) for t in chosen["in_pauses"]]))]
    known = {k: time_error([o[k] for o in chosen["step_offs"]])["range"] for k in sheet.names}
    out += ["", say("## Is each step time right?"), "", *_table(
        (say("Step"), say("Mean error"), say("Known within"), say("Share")),
        *((sheet.names[k], say("{x:+.2f} s", x=float(chosen["step_error_s"][k])),
           say("one repeat only") if known[k] is None else say("±{x:.2f} s", x=float(known[k])),
           say("{p:+.0f}%", p=float(p))) for k, p in chosen["step_error_pct"].items()))]
    out += ["", say("{p:.1f}% of the time is booked on the wrong step.",
                    p=float(chosen["misbooked_pct"]))]
    names = {0: say("Start of the repeat")} | {k: say("End of {step}", step=v)
                                               for k, v in sheet.names.items()}
    out += ["", say("## Always early or always late?"), "", *_table(
        (say("Edge"), say("Mean error")),
        *((names[k], say("{x:+.2f} s", x=float(v))) for k, v in chosen["bias"].items()))]
    return "\n".join(tell(out, language)) + "\n"


def compare(x, learn, test_x, truth, sheet, counts=(1, 3, 5, 10), rounds=300, dev="cpu",
            transfer=None, alone=None):
    """Train only on the support clip. Test can come from another worker or camera.

    alone: {person: their own labels of the same stretch}, for one more look at the main number.
    """
    learn = [r for r in learn if r.kind == "normal"]
    if not counts or min(counts) < 1 or max(counts) > min(10, len(learn)):
        raise ValueError(say("need enough normal learning repeats for each count (maximum 10)"))
    if not any(r.kind == "normal" for r in truth):
        raise ValueError(say("need normal evaluation repeats"))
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
        raise ValueError(say("learning and evaluation repeats overlap"))
    rows = compare(x, learn, x, exam, sheet, counts, rounds, dev, transfer)
    return [{k: v["inner_median"] if isinstance(v, dict) else v for k, v in result.items()
             if k != "labelled means"} for result in rows]      # those have no edges
