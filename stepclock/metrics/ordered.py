"""The five tests of the paper, in their fixed order. The first failure ends them.

    1.  10 labels: less than 5% of the time of the typical job is booked on the wrong step
    2.  10 labels: the edges inside a repeat are closer than those of the plain average
    3.   5 labels: as test 1
    4.   3 labels: as test 1
    5.   1 label:  as test 1

Because they stop at the first failure, all five may use the usual 5% risk. Each factory counts as
one number, and the limit is a one-sided 95% t limit on logarithms, so it speaks of the typical
job. Tests 1, 3, 4 and 5 also need the repeats to be found.
"""
import math

import numpy as np

from ..pilot import t95

ORDER = ((10, "misbooked"), (10, "closer than the plain average"), (5, "misbooked"),
         (3, "misbooked"), (1, "misbooked"))
BELOW = {"misbooked": 5.0, "closer than the plain average": 1.0}
FOUND, WORST_JOB, FALSE = 90, 50, 5         # percent, percent, for every 100 real repeats
FACTORIES = 10                              # with fewer, report the numbers and claim nothing


def upper(values, least=.01) -> float:
    """The 95% upper limit of the typical value. least: a perfect 0 has no logarithm."""
    x = np.asarray(values, float)
    if len(x) < 2 or not np.isfinite(x).all():
        return math.inf             # a job without a number must never look like a good one
    z = np.log(np.maximum(x, least))
    return float(np.exp(z.mean() + t95(len(z) - 1) * z.std(ddof=1) / math.sqrt(len(z))))


def finding(scores) -> dict:
    """Are the repeats found? Without this, a tool could time only the easy ones."""
    of = sum(s["of"] for s in scores)
    return {"found_pct": 100 * sum(s["found"] for s in scores) / of,
            "worst_job_found_pct": 100 * min(s["found"] / s["of"] for s in scores),
            "false_per_100": 100 * sum(s["false"] for s in scores) / of}


def _found(scores) -> dict:
    f = finding(scores)
    return f | {"ok": f["found_pct"] >= FOUND and f["worst_job_found_pct"] >= WORST_JOB
                and f["false_per_100"] <= FALSE}


def _by_factory(jobs, value) -> list[float]:
    """One number for each factory. Two jobs of one factory are no two factories."""
    parts: dict[str, list[float]] = {}
    for (factory, _), scores in jobs.items():
        parts.setdefault(factory, []).append(value(scores))
    return [float(np.exp(np.mean(np.log(np.maximum(v, .01))))) for v in parts.values()]


def _closer(pair) -> float:
    tool, plain = pair
    return tool["inner_median"] / plain["inner_median"] if plain["inner_median"] > 0 else math.inf


def _test(question, own, plain) -> dict:
    """own, plain: {(factory, job): scores} of the method and of the plain average."""
    if question != "misbooked":
        limit = upper(_by_factory({k: (s, plain[k]) for k, s in own.items()}, _closer))
        return {"limit": limit, "ok": limit < BELOW[question]}
    limit = upper(_by_factory(own, lambda s: s["misbooked_pct"]))
    found = _found(list(own.values()))
    return {"limit": limit, "finding": found, "ok": limit < BELOW[question] and found["ok"]}


def _by_person(own) -> dict:
    """The same limit with the labels of each person alone, for a look and not for a test."""
    people = [set(s.get("by_person", ())) for s in own.values()]
    return {who: upper(_by_factory(own, lambda s, who=who: s["by_person"][who]))
            for who in sorted(set.intersection(*people))}


def five_tests(records, method: str) -> dict:
    """records: what `factories.evaluate` made. method: the one picked on the tuning factories."""
    def of(labels, name):
        jobs = {(r["factory"], r["job"]): r["scores"] for r in records
                if r["labels"] == labels and r["method"] == name}
        if not jobs:
            raise ValueError(f"no results of {name} with {labels} labels")
        return jobs

    tests, stopped, fewest = [], False, None
    for labels, question in ORDER:
        test = {"labels": labels, "question": question, "below": BELOW[question]}
        if stopped:
            tests.append(test | {"verdict": "not tested"})
            continue
        own, plain = of(labels, method), of(labels, "plain average")
        result = _test(question, own, plain)
        names = sorted({factory for factory, _ in own})
        test |= {k: v for k, v in result.items() if k != "ok"}
        test["without_one_factory"] = {
            f: _test(question, {k: s for k, s in own.items() if k[0] != f}, plain)["ok"]
            for f in names} if len(names) > 1 else {}
        if question == "misbooked":
            test["by_person"] = _by_person(own)
        test["verdict"] = "passed" if result["ok"] else "failed"
        tests.append(test)
        stopped = not result["ok"]
        if result["ok"] and question == "misbooked":
            fewest = labels
    factories = len({r["factory"] for r in records})
    return {"method": method, "factories": factories, "claim": factories >= FACTORIES,
            "fewest_labels": fewest, "tests": tests}
