"""What has to happen to a recording before it can be timed: the part, the place, the clock, the
kind of picture. All of it goes into the one copy that the study keeps, so labels, features and the
player always mean the same picture and the same second.
"""
import functools
import subprocess
from dataclasses import asdict, dataclass, replace
from datetime import date
from fractions import Fraction
from pathlib import Path

from ..words import Said, say
from . import program
from .probe import Video, about

# Bright and dark further apart than a normal screen shows. Without this the picture looks grey.
TONES = ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
         "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


@dataclass(frozen=True)
class Plan:
    """hide: blur faces. more: hide more by mistake, and miss fewer. start, end: seconds of the
    recording. area: (left, top, width, height) as shares of the picture. clock: real seconds in one
    second of the recording, such as 0.125 for slow motion that is eight times too slow."""
    hide: bool = True
    more: bool = False
    start: float = 0.
    end: float | None = None
    area: tuple[float, float, float, float] | None = None
    clock: float = 1.
    clock_day: str = ""         # when a person compared the clock of the camera with a stopwatch

    def check(self, seconds: float | None = None) -> "Plan":
        end = self.end
        if self.start < 0 or end is not None and end - self.start < 1:
            raise ValueError(say("the part has to begin before it ends, and hold a second or more"))
        if seconds is not None and self.start and self.start >= seconds - 1:
            raise ValueError(say("the recording has only {seconds:.0f} seconds", seconds=seconds))
        if not .01 <= self.clock <= 100:
            raise ValueError(say("one second of the video can be 0.01 to 100 real seconds"))
        if self.area is not None:
            x, y, w, h = self.area
            if not (0 <= x < 1 and 0 <= y < 1 and .05 <= w <= 1 and .05 <= h <= 1
                    and x + w <= 1.001 and y + h <= 1.001):
                raise ValueError(say("the area has to lie inside the picture and be larger than a "
                                     "twentieth of it"))
        if self.clock_day:
            try:
                date.fromisoformat(self.clock_day)
            except ValueError as e:
                raise ValueError(say("write the day as 2026-12-31")) from e
        return self

    def facts(self) -> dict:
        """What the study keeps of it: only what differs from the usual way."""
        usual = asdict(Plan())
        return {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(self).items()
                if v != usual[k]}

    def changes(self) -> bool:
        """Does it change more than the faces?"""
        return bool(set(self.facts()) - {"hide", "more", "clock_day"})


USUAL = Plan()


@functools.lru_cache
def _can(name: str) -> bool:
    """Has this ffmpeg got the filter? Small builds leave some out."""
    said = program.run(["ffmpeg", "-hide_banner", "-filters"], "ffmpeg", 60)
    return any(line.split()[1:2] == [name] for line in said.splitlines())


def filters(v: Video, plan: Plan) -> list[str]:
    """For ffmpeg, in the order in which they have to happen. An encoder needs even sizes, so one
    row of points may be cut off."""
    out = []
    if plan.start or plan.end is not None:
        end = "" if plan.end is None else f":end={plan.end:.6f}"
        out += [f"trim=start={plan.start:.6f}{end}"]
    if v.interlaced:
        out.append("yadif=mode=send_frame:deint=all")
    if v.hdr and _can("zscale"):
        out.append(TONES)
    x, y, w, h = plan.area or (0, 0, 1, 1)
    if plan.area or v.width % 2 or v.height % 2:
        out.append(f"crop=trunc(iw*{w:.6f}/2)*2:trunc(ih*{h:.6f}/2)*2:"
                   f"trunc(iw*{x:.6f}):trunc(ih*{y:.6f})")
    return out


def as_it_is(v: Video, plan: Plan) -> bool:
    """Can the pictures be taken over without making them again? That keeps every detail."""
    return not plan.hide and plan.clock == 1 and not filters(v, plan)


def hints(v: Video) -> list[tuple[str, Said]]:
    """What the file says that a person should know before the copy is made."""
    out = []
    if v.captured and abs(v.captured / v.fps - 1) > .1:
        out.append(("slow", say(
            "The camera took {taken:.0f} pictures a second and the file plays {shown:.0f}, so it "
            "is slow motion or a time lapse. One second of it is {real:.3g} real seconds.",
            taken=v.captured, shown=v.fps, real=v.fps / v.captured)))
    if v.hdr and not _can("zscale"):
        out.append(("hdr", say(
            "This is an HDR video, and this ffmpeg cannot change its colours. They may look grey. "
            "Switch HDR off in the camera, or install a full ffmpeg.")))
    return out


def plan_of(v: Video, plan: Plan) -> Plan:
    """The same plan with the clock that the file asks for, if nobody named another one."""
    slow = v.captured and abs(v.captured / v.fps - 1) > .1
    return replace(plan, clock=v.fps / v.captured) if slow and plan.clock == 1 else plan


# ---- several files of one recording ----
def joined(files: list[Path], out: Path, note=""):
    """One file from the parts that a camera cut its recording into, in the given order.

    note: what the file says about itself, such as who blurred it."""
    first, *rest = [about(f) for f in files]
    if not rest:
        raise ValueError(say("choose two files or more"))
    for f, v in zip(files[1:], rest):
        if (v.width, v.height, v.codec) != (first.width, first.height, first.codec) or abs(
                v.fps / first.fps - 1) > .02:
            raise ValueError(say("{name} has another size, picture rate or format than the first "
                                 "file, so they do not belong to one recording", name=f.name))
    def quoted(f):
        return str(f.resolve()).replace("'", "'\\''")
    names = "".join(f"file 'file:{quoted(f)}'\n" for f in files)
    limit = sum(program.size_limit(f) for f in files)
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-protocol_whitelist",
         "file,pipe", "-i", "pipe:0", "-map", "0:v:0", "-map_metadata", "-1", "-metadata",
         f"comment={note}", "-c", "copy", "-video_track_timescale", "90000", "-f", "mp4", str(out)],
        input=names.encode(), capture_output=True, timeout=limit)
    if r.returncode:
        raise ValueError(say("{program} failed on {name}: {why}", program="ffmpeg",
                             name=files[0].name, why=program.last_line(r.stderr)))


def from_text(text: str) -> tuple[float, float, float, float]:
    """An area as four percentages, such as 10,0,80,100: left, top, width, height."""
    try:
        x, y, w, h = (float(p) / 100 for p in text.split(","))
    except ValueError as e:
        raise ValueError(say("write the area as four percentages: left, top, width, height, such "
                             "as 10,0,80,100")) from e
    return x, y, w, h


def times_as(clock: float) -> Fraction:
    return Fraction(clock).limit_denominator(10**6)
