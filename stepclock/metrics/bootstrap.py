"""How much would the result change with other factories?

200 repeats by one worker are one worker. So the range comes from how far whole factories differ,
and it is wide when there are few of them. The file is named after the first version, which drew
factories at random again and again. With 5 factories that range held the truth only 83 times in
100, because 5 factories cannot show how different a sixth one may be.
"""
import math

import numpy as np

# Student's t for a 95% range, for 1 to 30 degrees of freedom.
T975 = (12.7062, 4.3027, 3.1824, 2.7764, 2.5706, 2.4469, 2.3646, 2.3060, 2.2622, 2.2281,
        2.2010, 2.1788, 2.1604, 2.1448, 2.1314, 2.1199, 2.1098, 2.1009, 2.0930, 2.0860,
        2.0796, 2.0739, 2.0687, 2.0639, 2.0595, 2.0555, 2.0518, 2.0484, 2.0452, 2.0423)


def t975(df: int) -> float:
    """Student's t for a 95% range."""
    return T975[df - 1] if df <= len(T975) else 1.96 + 2.4 / df


def by_factory(scores: dict, typical=False) -> dict:
    """scores: {(factory, job): one number for that job}. low to high is a 95% range.

    typical=True works on logarithms and describes the typical job (geometric mean). Use it for
    errors: they are never negative and a few jobs are much worse than the rest, and then the
    plain range holds the truth too rarely. One factory gives no range.
    """
    if typical and min(scores.values()) <= 0:
        raise ValueError("the typical job needs scores above zero")
    value, back = (math.log, math.exp) if typical else (float, float)
    factories = sorted({f for f, _ in scores})
    jobs = [[value(v) for (g, _), v in scores.items() if g == f] for f in factories]
    totals, counts = np.array([sum(j) for j in jobs]), np.array([len(j) for j in jobs])
    k, mean = len(factories), totals.sum() / counts.sum()
    low = high = math.nan
    if k > 1:
        # Each factory counts once, however many of its jobs were timed.
        spread = math.sqrt(k / (k - 1) * ((totals - mean * counts) ** 2).sum()) / counts.sum()
        low, high = mean - t975(k - 1) * spread, mean + t975(k - 1) * spread
    return {"kind": "typical" if typical else "mean", "mean": back(mean), "low": back(low),
            "high": back(high), "factories": k, "jobs": len(scores)}
