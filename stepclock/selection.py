"""Offline experiment. Compare label requests against random sampling on identical pools."""
import numpy as np

from .exam import PlainAverage, _inside, decide
from .metrics.edges import match, score
from .repeats import row, to_path
from .steps.model import StepModel


def propose(guesses, blocked):
    """Rank predictions by total boundary uncertainty without reading the pool's labels."""
    available = [r for r in guesses if r.doubt and r.kind == "normal" and
                 not any(min(r.end, t.end) - max(r.start, t.start) > .3 * (r.end - r.start)
                         for t in blocked)]
    return sorted(available, key=lambda r: -sum(r.doubt.values()))


def simulate(x, pool, test, steps, rounds, dev, active, seed):
    """The annotator oracle returns the true repeat overlapping a requested prediction."""
    if len(pool) < 10 or len(test) < 2 or pool[-1].end > test[0].start:
        raise ValueError("need ten pool repeats followed by a separate evaluation block")
    rng = np.random.default_rng(seed)
    chosen, remaining = list(pool[:3]), list(pool[3:])
    end = row(pool[-1].end)
    block = x[:end]
    results = []
    for n in range(3, 11):
        net = StepModel.train([(block, to_path(chosen, end))], steps, rounds=rounds, dev=dev)
        guesses = net.repeats(x)
        scores = score(_inside(guesses, test), test)
        plain = PlainAverage.train(chosen)
        baseline = score([plain.place(r.start, r.end) for r in test], test)
        minutes = sum(r.end - r.start for r in chosen) / 60
        _, verdict = decide(scores, baseline["inner_median"], minutes)
        results.append({"labels": n, "verdict": verdict, "median": scores["inner_median"],
                        "requests": [r.start for r in chosen]})
        if n == 10:
            break
        index = None
        if active:
            # Do not let future evaluation frames affect which label is requested.
            for candidate in propose(net.repeats(block), chosen):
                pairs = match([candidate], remaining)
                if pairs:
                    index = pairs[0][1]
                    break
        if index is None:
            index = int(rng.integers(len(remaining)))
        chosen.append(remaining.pop(index))
    return results


def first_pass(rows):
    """Eleven denotes no pass within the ten-label budget."""
    return next((r["labels"] for r in rows if r["verdict"] == "pass"), 11)


def experiment(jobs, rounds, dev, noise=1.25):
    from .synthetic import made_up_features
    if jobs < 1 or rounds < 1:
        raise ValueError("jobs and rounds must be positive")
    savings = []
    print("Synthetic labels to first pass. 11 means no pass within 10 labels.")
    print("| Job | Random | Highest doubt |")
    print("|---|---|---|")
    for seed in range(jobs):
        x, truth = made_up_features(repeats=42, seed=100 + seed, noise=noise)
        counts = [first_pass(simulate(x, truth[:20], truth[22:], 5, rounds, dev, flag, seed))
                  for flag in (False, True)]
        savings.append(counts[0] - counts[1])
        print(f"| {seed + 1} | {counts[0]} | {counts[1]} |")
    print(f"Mean labels saved (capped): {np.mean(savings):.2f}.")
    print("Meets the two-label target." if np.mean(savings) >= 2 else "Keep random selection.")
