"""Reproducible whole-factory partitions and held-out job comparisons."""
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .exam import compare
from .metrics.bootstrap import by_factory
from .metrics.ordered import finding, five_tests
from .metrics.ranges import SHARE, calibrate, check
from .steps.transfer import Transfer
from .two_people import MOST, compare_people

PLANS = {       # number of factories: (prefix of the draw, size of each group in order)
    18: ("stepclock-v1/", {"learn": 10, "tune": 3, "exam": 5}),
    # The study for the paper. Nothing is shared between jobs, so no factory is needed to learn
    # from. Ten factories set the width of the error ranges instead, and more sit the exam.
    **{n: ("stepclock-paper1-split/", {"tune": 3, "calibrate": 10, "exam": n - 13})
       for n in range(23, 29)},
}
# These two are told where a repeat is, or never look at the video. They can find nothing.
GIVEN = ("plain average", "labelled means")
METHODS = ("matching", "average of matches", "step model")      # one of them sits the exam


# Videos under one of these names were drawn by a program. The paper marks their results.
MADE_UP = ("made up", "synthetic")


def split(factories):
    """Sort the codes by a fixed hash and cut the list, so nobody can pick favourites."""
    names = sorted({f.strip() for f in factories})
    if len(names) not in PLANS or len(names) != len(factories) or not names[0]:
        raise ValueError("supply 18, or 23 to 28, distinct nonempty factory codes")
    prefix, sizes = PLANS[len(names)]
    names.sort(key=lambda f: hashlib.sha256((prefix + f).encode()).digest())
    rest = iter(names)
    return {group: [next(rest) for _ in range(n)] for group, n in sizes.items()}


def load_split(path):
    groups = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(groups, dict) or not all(isinstance(g, list) for g in groups.values()):
        raise ValueError("expected lists of factory codes")
    if groups != split([f for group in groups.values() for f in group]):
        raise ValueError("factory split differs from the fixed rule")
    return groups


def two_people(work, factory, job, video):
    """(truth, {person: own labels}, why the job leaves the study or None)."""
    store = work.store
    r = compare_people(store, job, video)
    if r["open"]:
        raise ValueError(f"{factory}/{job}: the two people have to look again at "
                         f"{len(r['open'])} places in video {video}. The page lists them")
    if r["median"] is None or r["median"] > MOST:
        if not store.labelled_twice_before(job):
            raise ValueError(f"{factory}/{job}: the two people differ by {r['median']} s in the "
                             f"median, more than {MOST} s. Make the end cues clearer once, then "
                             "both label again")
        return [], {}, {"factory": factory, "job": job, "median": r["median"],
                        "reason": "two people do not agree, also after one fix of the step sheet"}
    names = ("first person", "second person")
    return r["truth"], dict(zip(names, r["alone"].values())), None


def _cases(work, groups, part):
    """Calibration labels carry the split "tune": like those, they are never the exam.

    One support video and one evaluation video per job within each target factory."""
    cases: list[tuple] = []
    people: dict[tuple, dict] = {}
    left_out: list[dict] = []
    wanted = "exam" if part == "exam" else "tune"
    for factory in groups[part]:
        videos = [v for v in work.store.videos() if v["factory"] == factory]
        count = len(cases) + len(left_out)
        for job in work.store.jobs():
            def labelled(which, job=job, videos=videos):
                return [(v, rs) for v in videos
                        if (rs := work.store.repeats(v["id"], job, split=which, approved=1))]

            support, target = labelled("learn"), labelled(wanted)
            if not target and not support:
                continue
            if len(support) != 1 or len(target) != 1:
                raise ValueError(f"{factory}/{job} needs one learn and one {wanted} video")
            (a, learn), (b, truth) = support[0], target[0]
            if len(learn) != 10 or any(r.kind != "normal" for _, r in learn):
                raise ValueError(f"{factory}/{job} needs exactly ten normal support repeats")
            if not any(r.kind == "normal" for _, r in truth):
                raise ValueError(f"{factory}/{job} has no normal evaluation repeats")
            if a["id"] == b["id"] and learn[-1][1].end > truth[0][1].start:
                raise ValueError(f"{factory}/{job} evaluation must follow the learning block")
            if part == "exam" and "calibrate" in groups:
                truth, people[factory, job], why = two_people(work, factory, job, b["id"])
                if why:
                    left_out.append(why)
                    continue
            if any(work.store.repeat_row(i)["source"] != "person" for i, _ in learn + truth):
                raise ValueError("evaluation labels must be human")
            if part == "exam" and work.store.exam_seen_by_a_model(job):
                raise ValueError(f"{job} exam labels were made after training")
            for block in (learn, truth):
                if any(r.end > s.start + .2 for (_, r), (_, s) in zip(block, block[1:])):
                    raise ValueError(f"{factory}/{job} has overlapping labels")
            for v in (a, b):
                if not work.feature_file(v["id"]).exists():
                    raise ValueError(f"missing features for video {v['id']}")
            cases.append((factory, job, a, b, learn, truth))
        if len(cases) + len(left_out) == count:
            raise ValueError(f"missing labelled jobs for {factory}")
    return cases, people, left_out


def aggregate(records):
    """Keep undefined scores visible. Never silently drop a job which found nothing."""
    result = []
    for count, method in sorted({(r["labels"], r["method"]) for r in records}):
        selected = [r for r in records if r["labels"] == count and r["method"] == method]
        summary = {"labels": count, "method": method, "jobs": len(selected)}
        for metric in ("misbooked_pct", "repeat_error_pct", "edge_median", "inner_median",
                       "edge_worst_tenth"):
            scores = {(r["factory"], r["job"]): r["scores"][metric] for r in selected}
            if len(scores) != len(selected):
                raise ValueError("duplicate job in a factory")
            valid = all(map(math.isfinite, scores.values()))
            above_zero = min(scores.values()) > 0
            summary[metric] = by_factory(scores, typical=above_zero) if valid else None
        summary["within_limits"] = sum(r["scores"]["repeat_error_pct"] <= 5
                                       and r["scores"]["edge_median"] <= .5 for r in selected)
        result.append(summary | _finding(method, [r["scores"] for r in selected]))
    return result


def _finding(method, scores):
    """The condition beside the main number: are the repeats found, and do the ranges hold?"""
    if method in GIVEN:
        return dict.fromkeys(("found_pct", "worst_job_found_pct", "false_per_100", "ranges_hold"))
    ranges = [s["range"]["inside"] for s in scores if "range" in s]
    return finding(scores) | {"ranges_hold": sum(v >= SHARE for v in ranges) if ranges else None}


def _shared_layers(work, groups, rounds):
    """The first plan keeps ten factories only to train layers that every job shares."""
    if "learn" not in groups:
        return None
    store, training = work.store, []
    for v in store.videos():
        if v["factory"] in groups["learn"]:
            labels = [r for job in store.jobs() for split_name in ("learn", "work")
                      for _, r in store.repeats(v["id"], job, split=split_name, approved=1)]
            training.append((work.x(v["id"]), labels))
    missing = set(groups["learn"]) - {v["factory"] for v in store.videos()}
    if missing:
        raise ValueError(f"missing learning factories: {sorted(missing)}")
    return Transfer.train(training, rounds=rounds, dev=work.dev)


def _rules(calibration, now):
    """{(labels, method): range}. The calibration must come from the very same frozen program."""
    if not calibration:
        raise ValueError("run the part `calibrate` first. It sets the error ranges for the exam")
    changed = [k for k, v in now.items() if calibration.get(k) != v]
    if changed:
        raise ValueError(f"the calibration used another {', '.join(changed)}. Run it again")
    return {(r["labels"], r["method"]): r for r in calibration["ranges"]}


def _ranges(records):
    """One range for each method and number of labels, from all calibration factories."""
    out = []
    for count, method in sorted({(r["labels"], r["method"]) for r in records}):
        if method in GIVEN:
            continue
        edges: dict[str, list] = {}
        for r in records:
            if (r["labels"], r["method"]) == (count, method):
                edges.setdefault(r["factory"], []).extend(r["scores"]["edges"])
        out.append({"labels": count, "method": method, **calibrate(edges)})
    return out


def evaluate(work, groups, part, rounds, commit, calibration=None, method=None):
    """calibration: what this returned for the part `calibrate`. The exam of a plan needs it.

    method: the one picked on the tuning factories. The calibration writes it down, so the exam
    can test only that one.
    """
    if part not in ("tune", "calibrate", "exam") or rounds < 1:
        raise ValueError("choose tune, calibrate or exam and at least one training round")
    if part not in groups:
        raise ValueError("this split has no calibration factories")
    if part == "calibrate" and method not in METHODS:
        raise ValueError(f"name the method that did best on the tuning factories: {METHODS}")
    now = {"split": groups, "commit": commit, "encoder": work.encoder, "rounds": rounds}
    rules = _rules(calibration, now) if part == "exam" and "calibrate" in groups else {}
    store = work.store
    shared = _shared_layers(work, groups, rounds)
    cases, people, left_out = _cases(work, groups, part)
    run_ids = {}
    if part == "exam":
        # Reserve every factory and label together before predicting any held-out job.
        run_ids = store.reserve_factories(groups[part], cases, commit)
    records = []
    for factory, job, a, b, learn, truth in cases:
        sheet = store.job(job)
        rows = compare(work.x(a["id"]), [r for _, r in learn], work.x(b["id"]),
                       [r for _, r in truth], sheet, rounds=rounds, dev=work.dev, transfer=shared,
                       alone=people.get((factory, job)))
        excluded = [{"repeat": i, "kind": r.kind, "reason": store.repeat_row(i)["reason"]}
                    for i, r in truth if r.kind != "normal"]
        noise = (compare_people(store, job, b["id"])["median"] if people
                 else store.noise_floor(job, videos={b["id"]}))
        usual = float(np.median([t for _, r in truth if r.kind == "normal"
                                 for t in r.step_times().values()]))
        for row in rows:
            count = row.pop("labels")
            for name, scores in row.items():
                if (count, name) in rules:
                    held = check(rules[count, name], scores["edges"])
                    scores["range"] = held | {"width_share": held["width_s"] / usual}
                records.append({"factory": factory, "job": job, "version": sheet.version,
                                "labels": count, "method": name, "scores": scores,
                                "excluded": excluded, "camera": [a["camera"], b["camera"]],
                                "noise_floor": noise,
                                "different_worker": a["worker"] != b["worker"]})
    result = now | {"part": part, "runs": run_ids, "summary": aggregate(records), "jobs": records,
                    "made_up": work.encoder == "tiny" or any(
                        v["consent"].lower() in MADE_UP for _, _, a, b, _, _ in cases
                        for v in (a, b))}
    if part == "calibrate":
        result |= {"ranges": _ranges(records), "method": method}
    if rules and calibration:
        result |= {"left_out": left_out,
                   "five_tests": five_tests(records, calibration["method"]) if records else None}
    return result


def clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: clean(v) for key, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value
