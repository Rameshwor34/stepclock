"""Every table and figure of the paper, rebuilt from the saved results of the factory study.

Nothing is typed by hand. The numbers are computed again from the results of each job, and have to
equal what the study wrote down when it ran. The same files always give the same bytes.
"""
import csv
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import __version__
from .factories import _ranges, aggregate, clean, split
from .ingest.probe import fingerprint
from .metrics.edges import score, step_times
from .metrics.ordered import BELOW, five_tests
from .metrics.ranges import check
from .repeats import Repeat

MARK = "MADE-UP DATA"
COUNTS = (1, 3, 5, 10)
MISSING = ("These files cannot hold everything that the paper has to report. Still to be added by "
           "hand: the person with a stopwatch, the general AI model, the minutes of human work for "
           "each job, and the factories that were rejected before the draw.")


@dataclass
class Table:
    name: str
    caption: str
    head: list[str]
    rows: list[list]

    def csv(self) -> str:
        f = io.StringIO()
        csv.writer(f, lineterminator="\n").writerows([self.head, *self.rows])
        return f.getvalue()

    def md(self) -> str:
        lines = [self.head, ["---"] * len(self.head), *self.rows]
        return f"**{self.caption}**\n\n" + "\n".join(
            "| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in lines)

    def tex(self, note: str) -> str:
        def line(row):
            return " & ".join(_tex(c) for c in row) + r" \\"
        caption = _tex(" ".join(filter(None, [note, self.caption])))
        return "\n".join([
            r"\begin{table}", rf"\caption{{{caption}}}\label{{tab:{self.name}}}",
            rf"\begin{{tabular}}{{l{'r' * (len(self.head) - 1)}}}", r"\hline", line(self.head),
            r"\hline", *map(line, self.rows), r"\hline", r"\end{tabular}", r"\end{table}", ""])


def _tex(text) -> str:
    text = str(text).replace("\\", r"\textbackslash{}")
    for c in "&%$#_{}":
        text = text.replace(c, "\\" + c) if c not in "{}" else text
    return text.replace("±", r"$\pm$")


# ---- reading ----
def _numbers(value):
    """JSON has no word for "not a number", so the study wrote null."""
    if isinstance(value, dict):
        return {k: _numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_numbers(v) for v in value]
    return math.nan if value is None else value


def _records(jobs) -> list[dict]:
    out = []
    for r in jobs:
        scores = _numbers({k: v for k, v in r["scores"].items() if k != "edges"})
        out.append(r | {"scores": scores | {"edges": [tuple(e) for e in r["scores"]["edges"]]}})
    return out


def _same(a, b) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    if isinstance(a, float) or isinstance(b, float):
        return None not in (a, b) and math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)
    return a == b


def _again(value):
    return json.loads(json.dumps(clean(value)))


def read(exam_file, calibration_file) -> dict:
    exam, calibration = (json.loads(Path(f).read_text(encoding="utf-8"))
                         for f in (exam_file, calibration_file))
    if exam.get("part") != "exam" or calibration.get("part") != "calibrate":
        raise ValueError("give the file of the exam first, then the one of the calibration")
    for key in ("commit", "split", "encoder", "rounds"):
        if exam[key] != calibration[key]:
            raise ValueError(f"the exam and the calibration have another {key}")
    records, method = _records(exam["jobs"]), calibration["method"]
    fits = (_same(_again(aggregate(records)), exam["summary"])
            and _same(_again(five_tests(records, method)), exam["five_tests"])
            and _same(_again(_ranges(_records(calibration["jobs"]))), calibration["ranges"]))
    if not fits:
        raise ValueError("the numbers in these files do not fit together. One of them was changed "
                         "after the study, or comes from another version of Stepclock")
    return {"exam": exam, "calibration": calibration, "records": records, "method": method,
            # A file that does not say where its videos come from is not taken for a real one.
            "made_up": exam.get("made_up", True) or calibration.get("made_up", True)}


# ---- tables ----
def _range(v) -> str:
    if v is None:
        return "n/a"
    if v["low"] is None or math.isnan(v["low"]):
        return f"{v['mean']:.2f}"
    return f"{v['mean']:.2f} ({v['low']:.2f} to {v['high']:.2f})"


def _n(value, digits=2) -> str:
    return "n/a" if value is None or not math.isfinite(value) else f"{value:.{digits}f}"


def _of(study, labels, method) -> dict:
    return {r["factory"]: r for r in study["records"]
            if r["labels"] == labels and r["method"] == method}


def tables(study) -> list[Table]:
    exam, method = study["exam"], study["method"]
    typical = "The typical job (geometric mean), with the 95% range over whole factories"
    used = {"learn": "Training of shared layers", "tune": "Choosing the method",
            "calibrate": "Setting the width of the error ranges", "exam": "Opened once"}
    jobs = _of(study, 10, method)
    people = {f: r.get("noise_floor") for f, r in jobs.items()}
    odd = {f: len(r.get("excluded", [])) for f, r in jobs.items()}
    names = sorted({int(k) for r in jobs.values() for k in r["scores"]["bias"]})
    return [
        Table("study", "The factories and what each group was used for", ["Group", "Factories",
              "Used for"], [[g, len(fs), used[g]] for g, fs in exam["split"].items()]),
        Table("main", f"Results on the exam factories. {typical}",
              ["Labels", "Method", "Misbooked, %", "Error of a repeat, %", "Edge, median, s",
               "Edge, worst tenth, s", "Repeats found, %", "False per 100", "F1 at 50%",
               "Ranges hold"],
              [[s["labels"], s["method"], *(_range(s[k]) for k in (
                  "misbooked_pct", "repeat_error_pct", "edge_median", "edge_worst_tenth")),
                "given" if s["found_pct"] is None else _n(s["found_pct"], 0),
                "given" if s["false_per_100"] is None else _n(s["false_per_100"], 1),
                _n(_mean_f1(study, s["labels"], s["method"])),
                "n/a" if s["ranges_hold"] is None else f"{s['ranges_hold']} of {s['jobs']}"]
               for s in exam["summary"]]),
        Table("tests", f"The five tests for {method}, in their fixed order. The first failure "
              "ends them", ["Labels", "Question", "95% limit", "Has to be below",
                            "Fails without one factory", "Verdict"],
              [[t["labels"], t["question"], _n(t.get("limit")), f"{t['below']:g}",
                ", ".join(f for f, ok in t.get("without_one_factory", {}).items() if not ok)
                or ("none" if "limit" in t else "n/a"), t["verdict"]]
               for t in exam["five_tests"]["tests"]]),
        Table("jobs", f"Every exam job, with 10 labels and {method}",
              ["Factory", "Misbooked, %", "Repeats found", "False", "Edge, median, s",
               "Error of a repeat, %", "Two people differ, s", "Odd repeats left out",
               "Edges inside their range, %"],
              [[f, _n(s["misbooked_pct"]), f"{s['found']} of {s['of']}", s["false"],
                _n(s["edge_median"]), _n(s["repeat_error_pct"]), _n(people[f]), odd[f],
                _n(100 * s["range"]["inside"], 0) if "range" in s else "n/a"]
               for f, r in sorted(jobs.items()) for s in [r["scores"]]]),
        Table("constant", f"Constant error of each edge in seconds, with 10 labels and {method}. "
              "Plus means too late",
              ["Factory", *("Start" if k == 0 else f"End of step {k}" for k in names)],
              [[f, *(f"{r['scores']['bias'][str(k)]:+.2f}" if str(k) in r["scores"]["bias"] else ""
                     for k in names)] for f, r in sorted(jobs.items())]),
        Table("ranges", "How wide the error ranges must be, from the calibration factories",
              ["Labels", "Method", "Range", "Factories"],
              [[r["labels"], r["method"], "none" if r["size"] is None else
                f"{r['size']:.2f} times the doubt" if r["kind"] == "doubt"
                else f"±{r['size']:.2f} s", len(r["factories"])]
               for r in study["calibration"]["ranges"]]),
    ]


def _mean_f1(study, labels, method):
    values = [r["scores"]["f1"]["0.5"] for r in _of(study, labels, method).values()
              if "f1" in r["scores"]]
    return float(np.mean(values)) if values else math.nan


# ---- building ----
def build(exam_file, calibration_file, out) -> list[Path]:
    """Write everything into the folder `out`. Nothing is written if the files do not fit."""
    from .paper_figures import figures
    study = read(exam_file, calibration_file)
    note = MARK if study["made_up"] else ""
    start = "MADE-UP-" if note else ""
    files: dict[str, bytes] = {}
    parts = tables(study)
    for t in parts:
        files[f"table-{t.name}.csv"] = t.csv().encode()
        files[f"table-{t.name}.tex"] = t.tex(note and f"{note}.").encode()
    drawn = figures(study, note)
    for name, _, svg, pdf in drawn:
        files[f"figure-{name}.svg"], files[f"figure-{name}.pdf"] = svg, pdf
    files["results.md"] = _page(study, parts, drawn, note, start,
                                [exam_file, calibration_file]).encode()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (out / (start + name)).write_bytes(data)
    return [out / (start + name) for name in files]


def _page(study, parts, drawn, note, start, sources) -> str:
    exam, five = study["exam"], study["exam"]["five_tests"]
    text = ["# Results of the factory study", ""]
    if note:
        text += [f"**{note}. This only shows what the paper will look like. It says nothing about "
                 "real factories.**", ""]
    if not five["claim"]:
        text += [f"Only {five['factories']} exam factories, so this makes no claim.", ""]
    elif five["fewest_labels"]:
        n = five["fewest_labels"]
        many = "repeats are" if n > 1 else "repeat is"
        text += [f"For the typical job, {n} labelled {many} enough: the 95% limit of the "
                 f"misbooked time is below {BELOW['misbooked']:g}%.", ""]
    else:
        text += ["Ten labelled repeats are not shown to be enough.", ""]
    for t in parts:
        text += [t.md(), ""]
    text += ["**Jobs that left the study**", ""]
    text += [f"- {r['factory']}/{r['job']}: {r['reason']} ({r['median']:.2f} s)"
             for r in exam.get("left_out", [])] or ["None."]
    text += [""]
    for name, caption, *_ in drawn:
        text += [f"![{caption}]({start}figure-{name}.svg)", "", caption, ""]
    text += ["## Where this comes from", "", MISSING, "",
             f"- Program that ran the study: commit {exam['commit']}, features {exam['encoder']}, "
             f"{exam['rounds']} training rounds",
             f"- Program that made this page: Stepclock {__version__}",
             *(f"- {Path(f).name}: SHA-256 {fingerprint(f)}" for f in sources), ""]
    return "\n".join(text)


# ---- made-up results, to try all this before the study exists ----
def _made_up_job(rng, repeats, error, doubt=True):
    """(true repeats, found repeats) of one job. error: seconds that an edge is usually off."""
    usual, constant = rng.uniform(1.8, 5, 5), rng.normal(0, error / 3, 6)
    truth, found, t = [], [], 5.
    for _ in range(repeats):
        ends = t + np.cumsum(usual * rng.lognormal(0, .13, 5))
        off = constant + rng.normal(0, error, 6)
        edges = np.maximum.accumulate(np.r_[t, ends] + off) + .001 * np.arange(6)
        truth.append(Repeat(t, {k + 1: float(e) for k, e in enumerate(ends)}))
        sure = {k: float(error * rng.uniform(.5, 1.3)) for k in range(6)} if doubt else {}
        if rng.random() > .02:
            found.append(Repeat(float(edges[0]), {k: float(edges[k]) for k in range(1, 6)},
                                doubt=sure))
        t = float(ends[-1])
    return truth, found


def made_up_results(seed=0) -> dict[str, dict]:
    """What `stepclock benchmark` would save for 25 factories. All of it is drawn at random."""
    groups = split([f"made_up_{i:02d}" for i in range(25)])
    rng, out = np.random.default_rng(seed), {}
    usual = {"step model": .22, "matching": .3, "average of matches": .27, "plain average": .34}
    base = {"split": groups, "commit": "made up", "encoder": "made up", "rounds": 300,
            "made_up": True}
    rules: dict[tuple, dict] = {}
    for part in ("calibrate", "exam"):
        records = []
        for i, factory in enumerate(groups[part]):
            hard = rng.lognormal(0, .25)
            for labels in COUNTS:
                rows = {}
                for m, e in usual.items():
                    truth, found = _made_up_job(rng, 20, hard * e * (1 + 1.2 / labels),
                                                m == "step model")
                    rows[m] = score(found, truth) | {"f1": {"0.1": .99, "0.25": .98, "0.5": .95}}
                    if m == "plain average":
                        rows[m] |= {"found": 20, "of": 20, "false": 0}
                times = [r.step_times() for r in truth]
                few = [{k: v * rng.lognormal(0, .13) for k, v in times[n].items()}
                       for n in range(labels)]
                rows["labelled means"] = score([], truth) | step_times(few, times)
                for m, s in rows.items():
                    s["by_person"] = dict.fromkeys(("first person", "second person"),
                                                   s["misbooked_pct"])
                    if (labels, m) in rules:
                        held = check(rules[labels, m], s["edges"])
                        s["range"] = held | {"width_share": held["width_s"] / 3.4}
                    records.append({"factory": factory, "job": f"job_{i:02d}", "version": 1,
                                    "labels": labels, "method": m, "scores": s, "excluded": [],
                                    "camera": ["head", "head"], "different_worker": False,
                                    "noise_floor": float(rng.uniform(.08, .28))})
        result: dict = base | {"part": part, "runs": {}, "summary": aggregate(records),
                               "jobs": records}
        if part == "calibrate":
            result |= {"ranges": _ranges(records), "method": "step model"}
            rules = {(r["labels"], r["method"]): r for r in result["ranges"]}
        else:
            result |= {"left_out": [], "five_tests": five_tests(records, "step model")}
        out[part] = result
    return out
