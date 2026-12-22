"""How much would the result change with other factories?

200 repeats by one worker are one worker. So we draw whole factories at random, again and again,
and look at how far the average moves.
"""
import numpy as np


def by_factory(scores: dict, rounds=5000, seed=0) -> dict:
    """scores: {(factory, job): one number for that job}. The range holds 95% of the draws."""
    factories = sorted({f for f, _ in scores})
    jobs = {f: [v for (g, _), v in scores.items() if g == f] for f in factories}
    r = np.random.default_rng(seed)
    draws = [np.mean(np.concatenate([jobs[f] for f in r.choice(factories, len(factories))]))
             for _ in range(rounds)]
    low, high = np.quantile(draws, [.025, .975])
    return {"mean": float(np.mean(list(scores.values()))), "low": float(low), "high": float(high),
            "factories": len(factories), "jobs": len(scores)}
