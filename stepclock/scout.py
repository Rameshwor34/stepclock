"""Look for repeated motion before committing to a job. No labels or approval required."""
from pathlib import Path

import numpy as np

from . import HZ
from .features.extract import MODELS
from .steps.period import period
from .steps.transfer import discover


def inspect_features(x, seconds, name):
    width = MODELS[name][2] if name in MODELS else 256
    if x.ndim != 2 or x.shape[1] != width or not len(x):
        raise ValueError(f"expected rows of width {width}")
    if abs(len(x) - seconds * HZ) > 1.5:
        raise ValueError("feature count disagrees with the video clock")
    if not np.isfinite(x).all():
        raise ValueError("features include non-finite numbers")
    lag = period(x)
    spans = discover(x, lag) if lag else []
    durations = [(b - a) / HZ for a, b in spans]
    return {"rows": len(x), "width": width, "seconds": seconds, "period_s": lag,
            "windows": len(spans), "coverage": sum(durations) / seconds,
            "median_window_s": float(np.median(durations)) if spans else None,
            "matches_s": [[a / HZ, b / HZ] for a, b in spans]}


def scan(files, folder, name, weights, dev, batch):
    """Key the cache by file content so a changed copy cannot reuse earlier features."""
    from .features.extract import encoder, extract_video
    from .ingest.probe import fingerprint, probe

    folder = Path(folder)
    model = None
    key = "tiny" if name == "tiny" else fingerprint(weights)
    for path in map(Path, files):
        info = probe(path)
        stem = f"{info.sha256[:24]}-{key[:24]}"
        cache = folder / f"{stem}.{name}.npy"
        if not cache.exists():
            if model is None:
                model = encoder(name, weights, dev)
            extract_video(model, name, path, folder, batch, stem=stem)
        yield {"file": path.name, "sha256": info.sha256, "encoder": name, "weights": key,
               **inspect_features(np.load(cache), info.seconds, name)}
