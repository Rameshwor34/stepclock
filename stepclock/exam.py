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
from .repeats import PAUSE, Repeat, row, spans, to_path
from .sheet import JobSheet
from .steps.dtw import Warp
from .steps.long import LongModel, suits
from .steps.model import SIZES, StepModel
from .words import Listed, say, tell

FAR = 1e6       # seconds between two videos, so that their repeats never meet
TRIES = 3       # networks of the step model that decide together
FOLDS = 3       # parts of the learning repeats that take turns to help with the choice
MOST_MINUTES = 30       # of labelled video. A job with long repeats may need more, see `allowed`
WRONG = 10, .1  # a step whose mean time is off by more than this share, in percent, and seconds


def allowed(repeats) -> float:
    """Minutes of labelled video that are fair. Fifteen repeats of three minutes take 45."""
    long = [r.end - r.start for r in repeats if r.kind == "normal"]
    return max(MOST_MINUTES, 1.3 * 15 * float(np.median(long)) / 60) if long else MOST_MINUTES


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
    return [(v["x"], to_path(v[which], len(v["x"]), PAUSE)) for v in videos if v[which]]


def run(videos: list[dict], sheet: JobSheet, rounds=300, dev="cpu", before_exam=lambda: None):
    """videos: [{"x": features, "learn": repeats, "tune": repeats, "exam": repeats}], and
    "alone": True if nothing but the labelled repeats is in that video.

    before_exam is called after the last choice and before the first look at the exam.
    """
    learn = [r for v in videos for r in v["learn"]]
    if not learn or not any(v["tune"] for v in videos):
        raise ValueError(say("the exam needs repeats to learn from and repeats to tune with"))
    seen = [_before_exam(v) for v in videos]
    methods = _learn(seen, sheet, rounds, dev, TRIES, SIZES)

    def finds(m):
        return lambda v, true: m.repeats(v["x"])
    rounds_of = {name: [_score(seen, "tune", finds(m))] for name, m in methods.items()}
    # Five repeats for tuning are few, and one bad one could decide. So parts of the learning
    # repeats take turns: each method learns without them and is asked for them.
    for part in _parts(seen, FOLDS):
        for name, m in _learn(part, sheet, rounds, dev).items():
            rounds_of[name].append(_score(part, "ask", finds(m)))
    tune = {name: _together(scores) for name, scores in rounds_of.items()}
    chosen = min(methods, key=lambda name: _rank(tune[name]))
    before_exam()

    plain = PlainAverage.train(learn)
    result = {name: _score(videos, "exam", finds(m)) for name, m in methods.items()}
    result["plain average"] = _score(
        videos, "exam", lambda v, true: [plain.place(r.start, r.end) for r in true])
    spent = minutes(videos, "learn", "tune")
    shortest = min((float(np.median([r.step_times()[k] for v in videos for r in v["exam"]
                                     if r.kind == "normal" and k in r.ends] or [math.inf]))
                    for k in sheet.names), default=math.inf)
    rows, verdict = decide(result[chosen], result["plain average"]["inner_median"], spent,
                           allowed(learn), shortest)
    return {"chosen": chosen, "tune": tune, "exam": result, "rows": rows, "verdict": verdict,
            "label_minutes": spent, "learned_from": len(learn), "model": methods[chosen],
            "chosen_on": tune[chosen]["of"]}


def _learn(videos, sheet: JobSheet, rounds, dev, tries=1, sizes=SIZES[:1]) -> dict:
    """Every method on the same repeats."""
    out: dict = {"matching": Warp.train([(v["x"], v["learn"]) for v in videos if v["learn"]],
                                        required=sheet.required)}
    if len(sheet.steps) > 1:
        out["step model"] = StepModel.train(
            _paths(videos, "learn"), len(sheet.steps), sheet.required, _paths(videos, "tune"),
            rounds, dev=dev, tries=tries, sizes=sizes)
        learn = [r for v in videos for r in v["learn"]]
        if suits(learn):
            out["long repeats"] = LongModel.train(
                [(v["x"], v["learn"], v.get("alone", False)) for v in videos if v["learn"]],
                len(sheet.steps), sheet.required, rounds, dev=dev, tries=tries)
    return out


def _parts(videos, n: int) -> list[list[dict]]:
    """n times the same videos, each time with another part of the learning repeats kept back."""
    all_ = [(i, r) for i, v in enumerate(videos)
            for r in sorted(v["learn"], key=lambda r: r.start)]
    if sum(r.kind == "normal" for _, r in all_) < 2 * n:
        return []
    cuts = np.linspace(0, len(all_), n + 1).astype(int)
    return [[v | {"learn": [r for j, r in all_[:a] + all_[b:] if j == i],
                  "ask": [r for j, r in all_[a:b] if j == i]} for i, v in enumerate(videos)]
            for a, b in zip(cuts, cuts[1:])]


def _together(scores: list[dict]) -> dict:
    """Counts added up, and errors as the mean over all repeats that were asked for."""
    def mean(key):
        known = [(s[key], s["found"]) for s in scores if math.isfinite(s[key]) and s["found"]]
        total = sum(n for _, n in known)
        return sum(x * n for x, n in known) / total if known else math.nan
    return {**{k: sum(s[k] for s in scores) for k in ("found", "of", "false")},
            **{k: mean(k) for k in ("edge_median", "misbooked_pct")}}


def _rank(s: dict) -> tuple:
    """Missed and false repeats first, then time on the wrong step, then the edges."""
    return (s["of"] - s["found"] + s["false"],
            *(s[k] if math.isfinite(s[k]) else math.inf
              for k in ("misbooked_pct", "edge_median")))


def percent(x):
    return say("{x:.1f}%", x=float(x))


def seconds(x):
    return say("{x:.2f} s", x=float(x))


def wrong_steps(s: dict) -> dict[int, float]:
    """The steps whose mean time cannot be trusted: {step: percent too long or too short}."""
    return {k: p for k, p in s.get("step_error_pct", {}).items()
            if abs(p) > WRONG[0] and abs(s["step_error_s"][k]) > WRONG[1]}


def share_range(found: int, of: int) -> tuple[float, float]:
    """The true share lies in here with 95% confidence (Wilson). 20 of 20 is not 100% for ever."""
    if not of:
        return 0., 1.
    z, p = 1.96, found / of
    middle = (p + z * z / 2 / of) / (1 + z * z / of)
    half = z * math.sqrt(p * (1 - p) / of + z * z / 4 / of / of) / (1 + z * z / of)
    return max(0., middle - half), min(1., middle + half)


def decide(s: dict, average: float, label_minutes: float, most=MOST_MINUTES, shortest=math.inf):
    """The limits of the roadmap. Returns (name, value, verdict) for each row, and the worst.

    most: minutes of labelled video that are fair for this job. shortest: seconds of its shortest
    step. Half a second is little in a step of ten seconds and a lot in one of one second.
    """
    def grade(value, good, fair):
        return "pass" if value <= good else "again" if value <= fair else "stop"

    share = s["found"] / s["of"] if s["of"] else 0
    found = "pass" if share >= .9 else "again" if share >= .8 else "stop"
    if found == "pass" and s["false"] > 1:
        found = "again"
    better = 1 - s["inner_median"] / average if average > 0 else math.nan
    good, fair = min(.5, shortest / 4), min(.8, .4 * shortest)
    edge = seconds(s["edge_median"]) if good == .5 else say(
        "{x:.2f} s. The limit is {most:.2f} s, a quarter of the shortest step",
        x=float(s["edge_median"]), most=good)
    wrong = wrong_steps(s)
    rows = [
        (say("Repeats found"), say("{found} of {all}, {false} false", found=s["found"],
                                   all=s["of"], false=s["false"]), found),
        (say("Error in the time of one repeat"), percent(s["repeat_error_pct"]),
         grade(s["repeat_error_pct"], 5, 8)),
        (say("Step edge, median error"), edge, grade(s["edge_median"], good, fair)),
        (say("Against the plain average"), say("{better:.0f}% better", better=100 * better),
         "pass" if better >= .25 else "again" if better > 0 else "stop"),
        (say("Video you had to label"), say("{minutes:.0f} min", minutes=float(label_minutes)),
         grade(label_minutes, most, 1.5 * most)),
        (say("Steps whose mean time is more than 10% off"), str(len(wrong)),
         "again" if wrong else "pass"),
    ]
    order = ["pass", "again", "stop"]
    return rows, max((v for *_, v in rows), key=order.index)


VERDICT = {"pass": say("PASSED"), "again": say("NOT YET"), "stop": say("NOT SUITABLE")}
GRADE = {"pass": say("passed"), "again": say("not yet"), "stop": say("not suitable")}
METHOD = {"matching": say("matching"), "step model": say("step model"),
          "long repeats": say("step model for long repeats"),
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
             for k, p in wrong_steps(chosen).items()]
    if wrong:
        out += [say("**Do not trust every step time yet: {wrong}.** The whole repeat can still be "
                    "right.", wrong=Listed(wrong)), ""]
    low, high = share_range(chosen["found"], chosen["of"])
    out += [say("Method: {method}, picked on {asked} repeats before the exam was read. It learned "
                "from {n} repeats.", method=METHOD.get(result["chosen"], result["chosen"]),
                asked=result["chosen_on"], n=result["learned_from"]), "",
            say("With {n} repeats in the exam, the program finds between {low:.0f}% and "
                "{high:.0f}% of all repeats in the long run (95% confidence).", n=chosen["of"],
                low=100 * low, high=100 * high), "",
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
