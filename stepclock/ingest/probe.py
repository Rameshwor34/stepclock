"""Read what a video file is, without decoding it."""
import hashlib
import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


@dataclass(frozen=True)
class Video:
    path: str
    sha256: str
    seconds: float
    fps: float
    variable_rate: bool     # phones slow down in bad light
    width: int
    height: int
    codec: str


def _ffprobe(path, *args) -> str:
    r = subprocess.run(["ffprobe", "-v", "error", *args, str(path)], capture_output=True, text=True)
    if r.returncode:
        raise ValueError(f"cannot read {Path(path).name} as a video: {r.stderr.strip()[:200]}")
    return r.stdout


def fingerprint(path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def frame_times(path) -> list[float]:
    """The time stamp of every picture, in seconds and in order."""
    out = _ffprobe(path, "-select_streams", "v:0", "-show_entries", "packet=pts_time",
                   "-of", "csv=p=0")
    return sorted(float(x.strip(",")) for x in out.split() if x.strip(",") != "N/A")


def probe(path) -> Video:
    d = json.loads(_ffprobe(path, "-select_streams", "v:0", "-show_streams", "-show_format",
                            "-of", "json"))
    if not d.get("streams"):
        raise ValueError(f"cannot read {Path(path).name} as a video: no picture in it")
    s = d["streams"][0]
    top, mean = (Fraction(s[k]) if not s[k].endswith("/0") else Fraction(0)
                 for k in ("r_frame_rate", "avg_frame_rate"))
    seconds = float(s.get("duration") or d["format"].get("duration") or 0)
    return Video(str(path), fingerprint(path), seconds, float(mean or top),
                 bool(mean) and abs(top - mean) / mean > Fraction(1, 50),
                 s["width"], s["height"], s["codec_name"])
