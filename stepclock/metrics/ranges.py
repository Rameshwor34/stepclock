"""How wide must the range around a found edge be, so that it can be trusted in a new factory?

The model gives a doubt in seconds for each edge, but nothing says that this doubt is right. So
the calibration factories decide. In each one, take the smallest multiplier of the doubt that puts
90% of the edges inside. Then use the largest of them all. With 10 calibration factories, a new
factory that resembles them gets 90% of its edges inside in at least 10 of 11 cases.
"""
import math

import numpy as np

SHARE = .9


def _sizes(edges, kind):
    """How far each edge is off, counted in the unit of the range."""
    if kind == "seconds":
        return [error for error, _ in edges]
    # Without a doubt value there is no range, so such an edge is never inside.
    return [error / doubt if doubt else math.inf for error, doubt in edges]


def _needed(sizes) -> float | None:
    """The smallest size that has 90% of the edges inside."""
    return sorted(sizes)[math.ceil(SHARE * len(sizes) - 1e-9) - 1] if sizes else None


def calibrate(factories: dict) -> dict:
    """factories: {code: [(error of a found edge in seconds, its doubt or None)]}.

    A method that gives no doubt at all, such as matching, gets one fixed width in seconds.
    """
    some_doubt = any(doubt is not None for edges in factories.values() for _, doubt in edges)
    kind = "doubt" if some_doubt else "seconds"
    each = {code: _needed(_sizes(edges, kind)) for code, edges in factories.items()}
    found = [v for v in each.values() if v is not None and math.isfinite(v)]
    # One factory without an answer may be the worst one. Then nothing can be promised.
    size = max(found) if found and len(found) == len(each) else None
    return {"kind": kind, "size": size, "factories": each}


def check(rule: dict, edges) -> dict:
    """The share of these edges inside their range, and how wide the usual range is."""
    if rule["size"] is None or not edges:
        return {"inside": math.nan, "width_s": math.nan, "edges": len(edges)}
    inside = [s <= rule["size"] for s in _sizes(edges, rule["kind"])]
    half = [rule["size"] if rule["kind"] == "seconds" else rule["size"] * (doubt or math.nan)
            for _, doubt in edges]
    known = [h for h in half if math.isfinite(h)]
    return {"inside": float(np.mean(inside)),
            "width_s": 2 * float(np.median(known)) if known else math.nan, "edges": len(edges)}
