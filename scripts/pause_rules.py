"""What should the step model learn about the pause between two labelled repeats?

A person labels the repeats and says nothing about the pause. If the pause stays unknown, the model
never sees what follows the last step, and lets that step run on into the pause. If the pause is
called background, a repeat that nobody labelled may hide in it, and the model learns to overlook
such repeats. This compares four rules, on made-up jobs or on your own learning and tuning labels.
It never reads an exam label, because a rule that was chosen on the exam would spoil it.
The results so far and the test that can decide are in docs/PAUSES.md.

  python scripts/pause_rules.py                        made-up jobs, about half an hour
  python scripts/pause_rules.py --jobs job_a job_b     your jobs, from data/
"""
import argparse
import math
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from stepclock import HZ
from stepclock.metrics.bootstrap import t975
from stepclock.metrics.edges import match, score
from stepclock.repeats import UNKNOWN, Repeat, row, to_path
from stepclock.steps.model import StepModel

RULES = {
    "half": "background up to half of the usual repeat",
    "shortest": "background if shorter than the shortest repeat",
    "all": "always background",
    "near": "only the second beside each repeat is background, the rest stays unknown",
}


def targets(repeats, n, rule) -> np.ndarray:
    """One label for each row, with the pauses filled in by this rule and nothing else changed."""
    y = to_path(repeats, n)
    rs = sorted(repeats, key=lambda r: r.start)
    lengths = [r.end - r.start for r in rs if r.kind == "normal"]
    for a, b in zip(rs, rs[1:]):
        i, j, pause = row(a.end), row(b.start), b.start - a.end
        known = (rule == "all" or (rule == "half" and pause <= .5 * np.median(lengths))
                 or (rule == "shortest" and pause < min(lengths)))
        y[i:j] = 0 if known else UNKNOWN
        if rule == "near":
            m = min(round(HZ), (j - i + 1) // 2)
            y[i:min(i + m, j)] = 0
            y[max(j - m, i):j] = 0
    return y


def measure(found, truth, last) -> dict:
    """Errors in seconds or percent. The time of a repeat runs from its start to the next start."""
    s = score(found, truth)
    pair = {j: found[i] for i, j in match(found, truth)}
    cycles = [abs((pair[j + 1].start - pair[j].start) / (truth[j + 1].start - truth[j].start) - 1)
              for j in range(len(truth) - 1) if j in pair and j + 1 in pair]
    ends = [abs(p.ends[last] - truth[j].ends[last]) for j, p in pair.items()
            if last in p.ends and last in truth[j].ends]
    return {"last step ends, s": float(np.mean(ends)) if ends else math.nan,
            "repeat time, %": 100 * float(np.mean(cycles)) if cycles else math.nan,
            "edges inside, s": s["inner_median"], "misbooked, %": s["misbooked_pct"],
            "not found, %": 100 * (1 - s["found"] / s["of"]), "false": float(s["false"])}


def one(job, rule, seed, rounds) -> tuple:
    """job: (name, features, learn, test), the last two as [(index into features, repeats)].

    The training stops at a fixed round, so that the test repeats decide nothing here.
    """
    import torch
    torch.set_num_threads(1)
    name, x, learn, test = job
    steps = max(k for _, rs in learn for r in rs for k in r.ends)
    model = StepModel.train([(x[i], targets(rs, len(x[i]), rule)) for i, rs in learn], steps,
                            rounds=rounds, seed=seed)
    parts = []
    for i, truth in test:
        a, b = truth[0].start - .5, truth[-1].end + .5
        found = [r for r in model.repeats(x[i]) if a <= (r.start + r.end) / 2 <= b]
        parts.append(measure(found, truth, steps))
    return name, rule, seed, {k: float(np.mean([p[k] for p in parts])) for k in parts[0]}


def paired(old: dict, new: dict) -> dict:
    """new minus old. Each job counts once, because repeats of one job are alike."""
    d = [new[k] - old[k] for k in old if math.isfinite(new[k] - old[k])]
    mean = float(np.mean(d)) if d else math.nan
    if len(d) < 2:
        return {"mean": mean, "low": None, "high": None, "jobs": len(d)}
    half = t975(len(d) - 1) * float(np.std(d, ddof=1)) / math.sqrt(len(d))
    return {"mean": mean, "low": mean - half, "high": mean + half, "jobs": len(d)}


def studies(work, jobs):
    """[(job, features, learning labels, tuning labels)]. Exam labels are not even asked for."""
    out = []
    for job in jobs:
        x: list[np.ndarray] = []
        parts: dict[str, list] = {"learn": [], "tune": []}
        for v in work.store.videos():
            found = {s: [r for _, r in work.store.repeats(v["id"], job, split=s, approved=1)
                         if r.kind == "normal"] for s in parts}
            if any(found.values()):
                x.append(work.x(v["id"]))
                for s, rs in found.items():
                    if rs:
                        parts[s].append((len(x) - 1, rs))
        if not all(parts.values()):
            raise ValueError(f"{job} needs labels for learning and for tuning")
        out.append((job, x, parts["learn"], parts["tune"]))
    return out


# Each case: how long the pause is (1 = one repeat), how much it looks like the last step, whether
# quick repeats that nobody labelled hide in two pauses, whether one labelled repeat is very short.
CASES = {
    "short pauses": {"pause": .3},
    "longer pauses": {"pause": .7},
    "pauses longer than a repeat": {"pause": 1.5},
    "the pause looks like the last step": {"pause": .7, "like": .7},
    "one labelled repeat is very short": {"pause": .7, "short": True},
    "quick repeats that nobody labelled": {"pause": .3, "hidden": True},
}


def made_up(seed, pause, like=0.0, hidden=False, short=False, noise=1.0, steps=4, n=26, width=32):
    """Features and true times of a job with pauses. The first 10 repeats are for learning."""
    r = np.random.default_rng(seed)
    usual = r.uniform(1.6, 4, steps)
    truth: list[Repeat] = []
    unlabelled: list[Repeat] = []
    t = 1.0

    def add(where, start, speed, vary):
        ends, now = {}, start
        for k in range(steps):
            now += float(speed * usual[k] * r.lognormal(0, vary))
            ends[k + 1] = now
        where.append(Repeat(start, ends))
        return now

    for i in range(n):
        t = add(truth, t, .55 if short and i == 3 else 1, .12)
        rest = float(pause * usual.sum() * r.lognormal(0, .4))
        t = add(unlabelled, t + .4, .6, .05) + .4 if hidden and i in (2, 5) else t + rest
    r = np.random.default_rng([seed, 1])
    shape = r.normal(size=(steps + 1, width))
    idle = shape[0] + like * (shape[steps] - shape[0])
    at, look = [0.0], [idle]
    every = sorted(truth + unlabelled, key=lambda x: x.start)
    for a, after in zip(every, [*(b.start for b in every[1:]), t + 1]):
        begin = a.start
        for k in sorted(a.ends):
            for share in (.12, .88):
                at.append(begin + share * (a.ends[k] - begin))
                look.append(shape[k] + (share - .5) * .6 * shape[(k + 1) % (steps + 1)])
            begin = a.ends[k]
        if after - a.end > .2:
            m = min(.25, (after - a.end) / 4)
            at += [a.end + m, after - m]
            look += [idle, idle]
    rows, looks = int((t + 1) * HZ), np.array(look)
    when = np.arange(rows) / HZ + .5 / HZ
    x = np.stack([np.interp(when, at, looks[:, d]) for d in range(width)], 1)
    e = np.random.default_rng([seed, 2]).normal(size=x.shape)
    for i in range(1, rows):
        e[i] = .6 * e[i - 1] + .8 * e[i]
    return (x + noise * e).astype(np.float32), truth


def table(results, old="half"):
    """results: [(job, rule, seed, numbers)]. Seeds are averaged first: they are no new jobs."""
    names = list(results[0][3])
    mean: dict[str, dict] = {rule: {m: {} for m in names} for rule in RULES}
    for job in sorted({r[0] for r in results}):
        for rule in RULES:
            part = [r[3] for r in results if r[:2] == (job, rule)]
            for m in names:
                mean[rule][m][job] = float(np.mean([p[m] for p in part]))
    print(f"| Rule | {' | '.join(names)} |\n|---|{'---|' * len(names)}")
    for rule in RULES:
        print(f"| {rule} | " + " | ".join(
            f"{np.nanmean(list(mean[rule][m].values())):.2f}" for m in names) + " |")
    print(f"\nAgainst `{old}`, 95% range over the jobs. Below zero is better.")
    for rule in RULES:
        for m in names[:4] if rule != old else []:
            d = paired(mean[old][m], mean[rule][m])
            wide = "" if d["low"] is None else f", {d['low']:+.2f} to {d['high']:+.2f}"
            print(f"- {rule}, {m}: {d['mean']:+.2f}{wide} ({d['jobs']} jobs)")
    luck = [np.std([r[3][names[1]] for r in results if r[:2] == (job, old)], ddof=1)
            for job in {r[0] for r in results}] if len({r[2] for r in results}) > 1 else []
    if luck:
        print(f"- Training luck alone moves `{names[1]}` of one job by {np.nanmean(luck):.2f}")


def main():
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--jobs", nargs="+", help="jobs with learning and tuning labels")
    p.add_argument("--data", default="data")
    p.add_argument("--encoder", default="vitl")
    p.add_argument("--seeds", type=int, default=3, help="trainings of each rule")
    p.add_argument("--studies", type=int, default=6, help="made-up jobs for each case")
    p.add_argument("--cases", nargs="+", choices=list(CASES), default=list(CASES))
    p.add_argument("--rounds", type=int, default=150)
    p.add_argument("--processes", type=int, default=4)
    a = p.parse_args()
    groups = {}
    if a.jobs:
        from stepclock.app.work import Work
        groups["your jobs, tuning labels only"] = studies(Work(a.data, encoder=a.encoder), a.jobs)
    else:
        for case in a.cases:
            groups[case] = []
            for s in range(a.studies):
                x, truth = made_up(s, **CASES[case])
                groups[case].append((str(s), [x], [(0, truth[:10])], [(0, truth[14:])]))
    with ProcessPoolExecutor(a.processes) as pool:
        for case, jobs in groups.items():
            waiting = [pool.submit(one, job, rule, seed, a.rounds)
                       for job in jobs for rule in RULES for seed in range(a.seeds)]
            print(f"\n## {case}\n")
            table([w.result() for w in waiting])
            sys.stdout.flush()


if __name__ == "__main__":
    main()
