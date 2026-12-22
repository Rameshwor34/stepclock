"""From step times to a standard time. The rating is typed by a person and never computed."""
import numpy as np

Z = 1.96            # 95% confidence


def precision(times) -> float:
    """How far the mean may be off, as a share of it, at 95% confidence."""
    return float(Z * np.std(times, ddof=1) / np.sqrt(len(times)) / np.mean(times))


def cycles_needed(times, within=.05) -> int:
    """Repeats you need for a mean that is within 5% at 95% confidence."""
    share = np.std(times, ddof=1) / np.mean(times)
    return int(np.ceil(round(float((Z * share / within) ** 2), 6)))


def standard_time(observed: float, rating=1.0, allowance=.12) -> float:
    return observed * rating * (1 + allowance)


def measuring_error(edge_error: float, bias: float, repeats: int) -> float:
    """Random errors shrink when you average many repeats. A constant error does not."""
    return edge_error / np.sqrt(repeats) + abs(bias)


def summary(times) -> dict:
    x = np.asarray(times, float)
    many = len(x) > 1
    return {"n": len(x), "mean": float(x.mean()), "median": float(np.median(x)),
            "spread_pct": float(100 * x.std(ddof=1) / x.mean()) if many else None,
            "within_pct": 100 * precision(x) if many else None,
            "needed": cycles_needed(x) if many else None}
