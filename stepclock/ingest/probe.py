"""Read what a video file is, without decoding it."""
import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from ..words import say
from . import program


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
    interlaced: bool = False        # two half pictures at a time, as old cameras do
    hdr: bool = False
    captured: float = 0.            # pictures a second that the camera took, if the file says so


def _ffprobe(path, *args) -> str:
    return program.run(["ffprobe", "-v", "error", *args, str(path)], path,
                       program.size_limit(path), broken=True)


def fingerprint(path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def length(path) -> float:
    """What the file says about its length, without reading it whole. 0 if it says nothing."""
    d = json.loads(_ffprobe(path, "-show_entries", "format=duration", "-of", "json"))
    return float(d.get("format", {}).get("duration") or 0)


def frame_times(path) -> list[float]:
    """The time stamp of every picture, in seconds and in order.

    An .avi says only when a picture is decoded. In order, that is the same clock.
    """
    out = _ffprobe(path, "-select_streams", "v:0", "-show_entries", "packet=pts_time,dts_time",
                   "-of", "csv=p=0")
    rows = [line.split(",")[:2] for line in out.split()]
    shown = [r[0] for r in rows if r[0] not in ("N/A", "")]
    return sorted(map(float, shown or [r[1] for r in rows if len(r) > 1 and r[1] != "N/A"]))


def holes(times: list[float]) -> list[tuple[float, float]]:
    """Where the recording stops for a while, in seconds from the first picture.

    Phones take fewer pictures in bad light, so a few missing ones are no hole.
    """
    steps = [b - a for a, b in zip(times, times[1:])]
    if not steps:
        return []
    limit = max(.25, 4 * sorted(steps)[len(steps) // 2])
    return [(round(a - times[0], 3), round(b - times[0], 3))
            for a, b in zip(times, times[1:]) if b - a > limit]


def begins(path) -> float:
    """Seconds until the first picture. A phone may start the sound before it.

    The clock of the program starts at the first picture, as in the copy that people look at.
    """
    d = json.loads(_ffprobe(path, "-select_streams", "v:0", "-show_entries",
                            "stream=start_time:format=start_time", "-of", "json"))
    first, whole = (float(part.get("start_time") or 0) for part in (d["streams"][0], d["format"]))
    return max(0., first - whole)


def _length(path, s, d) -> tuple[float, float]:
    """(seconds of picture that are there, how long the file says it is).

    Some kinds of file only say how long the whole is, and the sound may go on after the picture.
    A file that was not copied to its end still says its old length.
    """
    out = _ffprobe(path, "-select_streams", "v:0", "-show_entries",
                   "packet=pts_time,duration_time", "-of", "csv=p=0")
    rows = [line.split(",")[:2] for line in out.split()]
    known = [(float(at), float(long) if long != "N/A" else 0.) for at, long in rows if at != "N/A"]
    said = float(s.get("duration") or 0)
    if not known or not any(long for _, long in known):     # old kinds of file have no time stamps
        return (said or float(d["format"].get("duration") or 0),) * 2
    there = max(at + long for at, long in known) - min(at for at, _ in known)
    return min(there, said or there), said or there


INTERLACED = {"tt", "bb", "tb", "bt"}
HDR = {"smpte2084", "arib-std-b67"}


def _rate(text: str) -> Fraction:
    return Fraction(text) if text and not text.endswith("/0") else Fraction(0)


def about(path, seconds: float | None = None, sha256="") -> Video:
    """What the head of the file says, without reading the rest."""
    d = json.loads(_ffprobe(path, "-select_streams", "v:0", "-show_streams", "-show_format",
                            "-of", "json"))
    if not d.get("streams"):
        raise ValueError(say("cannot read {name} as a video: no picture in it",
                             name=Path(path).name))
    s = d["streams"][0]
    top, mean = _rate(s["r_frame_rate"]), _rate(s["avg_frame_rate"])
    notes = {k.lower(): v for k, v in
             {**d["format"].get("tags", {}), **s.get("tags", {})}.items()}
    try:                        # Android writes how fast the camera really was
        captured = float(notes.get("com.android.capture.fps", 0))
    except ValueError:
        captured = 0.
    turned = any(abs(int(x.get("rotation", 0))) % 180 == 90 for x in s.get("side_data_list", []))
    width, height = (s["height"], s["width"]) if turned else (s["width"], s["height"])
    return Video(str(path), sha256, seconds if seconds is not None else float(
                     s.get("duration") or d["format"].get("duration") or 0),
                 float(mean or top or 1),
                 bool(mean) and abs(top - mean) / mean > Fraction(1, 50), width, height,
                 s["codec_name"], s.get("field_order") in INTERLACED,
                 s.get("color_transfer") in HDR, captured)


def probe(path) -> Video:
    d = json.loads(_ffprobe(path, "-select_streams", "v:0", "-show_streams", "-show_format",
                            "-of", "json"))
    if not d.get("streams"):
        raise ValueError(say("cannot read {name} as a video: no picture in it",
                             name=Path(path).name))
    seconds, said = _length(path, d["streams"][0], d)
    if said - seconds > max(1, .01 * said):
        raise ValueError(say("{name} is damaged: only the first {seconds:.0f} of {said:.0f} "
                             "seconds are there. Copy it again",
                             name=Path(path).name, seconds=seconds, said=said))
    return about(path, seconds, fingerprint(path))
