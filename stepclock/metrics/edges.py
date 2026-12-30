"""How far off are the found times? In seconds, because that is what an engineer needs."""
import numpy as np

from ..repeats import Repeat, segments


def _overlap(a: Repeat, b: Repeat) -> float:
    shared = min(a.end, b.end) - max(a.start, b.start)
    return max(0.0, shared) / (max(a.end, b.end) - min(a.start, b.start))


def match(pred, truth, least=.5) -> list[tuple[int, int]]:
    """Pair each found repeat with a true one, best overlap first. Nobody is used twice."""
    all_pairs = sorted(((_overlap(p, t), i, j) for i, p in enumerate(pred)
                        for j, t in enumerate(truth)), key=lambda x: -x[0])
    out, used_p, used_t = [], set(), set()
    for share, i, j in all_pairs:
        if share >= least and i not in used_p and j not in used_t:
            out.append((i, j))
            used_p.add(i)
            used_t.add(j)
    return sorted(out, key=lambda x: x[1])


def step_times(pred, true) -> dict:
    """Is the mean time of each step right? Both are lists of {step: seconds}, one per repeat.

    An edge that is always late by the same amount makes one step too long and the next too short.
    The time of the whole repeat stays right, and so does the median over all edges. Only the mean
    of each step shows it, and that mean is what goes into the sheet.
    """
    if not pred or not true:
        return {"step_error_s": {}, "step_error_pct": {}, "misbooked_pct": float("nan")}
    steps = sorted(set.intersection(*map(set, pred), *map(set, true)))
    mean = {k: float(np.mean([t[k] for t in true])) for k in steps}
    off = {k: float(np.mean([p[k] for p in pred])) - mean[k] for k in steps}
    return {"step_error_s": off, "step_error_pct": {k: 100 * off[k] / mean[k] for k in steps},
            # Each misplaced second is missing in one step and too much in another: count it once.
            "misbooked_pct": 50 * sum(map(abs, off.values())) / sum(mean.values())}


def score(pred: list[Repeat], truth: list[Repeat]) -> dict:
    """Compare found repeats with labels made by hand. Errors are signed: + means too late.

    Odd repeats are neither a hit nor a false alarm, because no one asks the program to time them.
    """
    truth = sorted(truth, key=lambda r: r.start)
    pairs = match(pred, truth)
    normal = [(i, j) for i, j in pairs if truth[j].kind == "normal"]
    odd = {i for i, j in pairs if truth[j].kind != "normal"}
    odd |= {i for i, p in enumerate(pred) for t in truth
            if t.kind != "normal" and t.start <= (p.start + p.end) / 2 <= t.end}

    off: dict[int, list[float]] = {}
    inner, edges, missed, invented = [], [], 0, 0
    for i, j in normal:
        p, t = pred[i], truth[j]
        off.setdefault(0, []).append(p.start - t.start)
        edges.append((abs(p.start - t.start), p.doubt.get(0)))
        last = max(t.ends)
        for k in t.ends:
            if k not in p.ends:
                missed += 1
                continue
            off.setdefault(k, []).append(p.ends[k] - t.ends[k])
            edges.append((abs(p.ends[k] - t.ends[k]), p.doubt.get(k)))
            if k != last:
                inner.append(p.ends[k] - t.ends[k])
        invented += len(set(p.ends) - set(t.ends))

    # The time of a repeat runs from its start to the start of the next one.
    times, partner = [], {j: i for i, j in normal}
    for j in range(len(truth) - 1):
        rest = truth[j + 1].start - truth[j].end
        if j in partner and j + 1 in partner and rest <= .5 * (truth[j].end - truth[j].start):
            true = truth[j + 1].start - truth[j].start
            times.append((pred[partner[j + 1]].start - pred[partner[j]].start - true) / true)

    every = np.abs([e for v in off.values() for e in v])
    used = {i for i, _ in normal}
    missed += sum(len(t.ends) for j, t in enumerate(truth)
                  if j not in partner and t.kind == "normal")
    invented += sum(len(p.ends) for i, p in enumerate(pred) if i not in used | odd)
    count = sum(t.kind == "normal" for t in truth)
    whole = [(pred[i], truth[j]) for i, j in normal if set(pred[i].ends) == set(truth[j].ends)]
    offs = [{k: p.step_times()[k] - t for k, t in true.step_times().items()} for p, true in whole]
    return {
        "missed_per_100": 100 * missed / count if count else float("nan"),
        "invented_per_100": 100 * invented / count if count else float("nan"),
        "found": len(normal), "of": count,
        "false": len(pred) - len(used | odd),
        "repeat_error_pct": 100 * float(np.mean(np.abs(times))) if times else float("nan"),
        "edge_median": float(np.median(every)) if len(every) else float("nan"),
        "edge_worst_tenth": float(np.quantile(every, .9)) if len(every) else float("nan"),
        "inner_median": float(np.median(np.abs(inner))) if inner else float("nan"),
        **step_times([p.step_times() for p, _ in whole], [t.step_times() for _, t in whole]),
        "step_offs": offs,              # found minus true time of each step, for each repeat
        "bias": {k: float(np.mean(v)) for k, v in sorted(off.items())},
        "missed_steps": missed, "invented_steps": invented,
        "edges": edges,                 # (how far off, the doubt that the method gave)
    }


def f1(pred_path, true_path, least=.5) -> float:
    """The overlap score that research papers report, so that others can compare."""
    pred, true = segments(pred_path), segments(true_path)
    used, hits = set(), 0
    for k, s, e in pred:
        shares = [((min(e, q) - max(s, p)) / (max(e, q) - min(s, p)), i)
                  for i, (d, p, q) in enumerate(true) if d == k and i not in used]
        best = max(shares, default=(0, None))
        if best[0] >= least:
            used.add(best[1])
            hits += 1
    return 2 * hits / (len(pred) + len(true)) if pred or true else 0.0
