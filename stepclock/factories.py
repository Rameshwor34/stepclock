"""Reproducible whole-factory partitions and held-out job comparisons."""
import hashlib
import json
import math
from pathlib import Path

from .exam import compare
from .metrics.bootstrap import by_factory
from .steps.transfer import Transfer


def split(factories):
    names = sorted({f.strip() for f in factories})
    if len(names) != 18 or not names[0] or len(factories) != 18:
        raise ValueError("supply exactly 18 distinct nonempty factory codes")
    names.sort(key=lambda f: hashlib.sha256(("stepclock-v1/" + f).encode()).digest())
    return {"learn": names[:10], "tune": names[10:13], "exam": names[13:]}


def load_split(path):
    groups = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(groups, dict) or not all(isinstance(g, list) for g in groups.values()):
        raise ValueError("expected lists of factory codes")
    if groups != split([f for group in groups.values() for f in group]):
        raise ValueError("factory split differs from the fixed rule")
    return groups


def _cases(work, groups, part):
    """One support video and one evaluation video per job within each target factory."""
    cases = []
    for factory in groups[part]:
        videos = [v for v in work.store.videos() if v["factory"] == factory]
        count = len(cases)
        for job in work.store.jobs():
            def labelled(which, job=job, videos=videos):
                return [(v, rs) for v in videos
                        if (rs := work.store.repeats(v["id"], job, split=which, approved=1))]

            support, target = labelled("learn"), labelled(part)
            if not target and not support:
                continue
            if len(support) != 1 or len(target) != 1:
                raise ValueError(f"{factory}/{job} needs one learn and one {part} video")
            (a, learn), (b, truth) = support[0], target[0]
            if len(learn) != 10 or any(r.kind != "normal" for _, r in learn):
                raise ValueError(f"{factory}/{job} needs exactly ten normal support repeats")
            if not any(r.kind == "normal" for _, r in truth):
                raise ValueError(f"{factory}/{job} has no normal evaluation repeats")
            if a["id"] == b["id"] and learn[-1][1].end > truth[0][1].start:
                raise ValueError(f"{factory}/{job} evaluation must follow the learning block")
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
        if len(cases) == count:
            raise ValueError(f"missing labelled jobs for {factory}")
    return cases


def aggregate(records):
    """Keep undefined scores visible. Never silently drop a job which found nothing."""
    result = []
    for count, method in sorted({(r["labels"], r["method"]) for r in records}):
        selected = [r for r in records if r["labels"] == count and r["method"] == method]
        summary = {"labels": count, "method": method, "jobs": len(selected)}
        for metric in ("repeat_error_pct", "edge_median", "inner_median", "edge_worst_tenth"):
            scores = {(r["factory"], r["job"]): r["scores"][metric] for r in selected}
            if len(scores) != len(selected):
                raise ValueError("duplicate job in a factory")
            valid = all(map(math.isfinite, scores.values()))
            above_zero = min(scores.values()) > 0
            summary[metric] = by_factory(scores, typical=above_zero) if valid else None
        summary["within_limits"] = sum(r["scores"]["repeat_error_pct"] <= 5
                                       and r["scores"]["edge_median"] <= .5 for r in selected)
        result.append(summary)
    return result


def evaluate(work, groups, part, rounds, commit):
    if part not in ("tune", "exam") or rounds < 1:
        raise ValueError("choose tune or exam and at least one training round")
    store = work.store
    training = []
    for v in store.videos():
        if v["factory"] in groups["learn"]:
            labels = [r for job in store.jobs() for split_name in ("learn", "work")
                      for _, r in store.repeats(v["id"], job, split=split_name, approved=1)]
            training.append((work.x(v["id"]), labels))
    missing = set(groups["learn"]) - {v["factory"] for v in store.videos()}
    if missing:
        raise ValueError(f"missing learning factories: {sorted(missing)}")
    shared = Transfer.train(training, rounds=rounds, dev=work.dev)
    cases = _cases(work, groups, part)
    run_ids = {}
    if part == "exam":
        # Reserve every factory and label together before predicting any held-out job.
        run_ids = store.reserve_factories(groups[part], cases, commit)
    records = []
    for factory, job, a, b, learn, truth in cases:
        sheet = store.job(job)
        rows = compare(work.x(a["id"]), [r for _, r in learn], work.x(b["id"]),
                       [r for _, r in truth], sheet, rounds=rounds, dev=work.dev, transfer=shared)
        excluded = [{"repeat": i, "kind": r.kind, "reason": store.repeat_row(i)["reason"]}
                    for i, r in truth if r.kind != "normal"]
        noise = store.noise_floor(job, videos={b["id"]})
        for row in rows:
            count = row.pop("labels")
            for method, scores in row.items():
                records.append({"factory": factory, "job": job, "version": sheet.version,
                                "labels": count, "method": method, "scores": scores,
                                "excluded": excluded, "camera": [a["camera"], b["camera"]],
                                "noise_floor": noise,
                                "different_worker": a["worker"] != b["worker"]})
    return {"split": groups, "part": part, "commit": commit, "encoder": work.encoder,
            "rounds": rounds, "runs": run_ids, "summary": aggregate(records), "jobs": records}


def clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: clean(v) for key, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value
