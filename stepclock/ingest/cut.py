"""Cut long videos into parts, and make the small copies that people look at.

Parts are only start times. The video is not written a second time, which saves 1.6 GB an hour.
A part is 320 seconds and not 300, because 320 s hold a whole number of 8-frame hops. That way
the features of the parts, put side by side, are the same as those of the uncut video.
"""
from . import program
from .probe import length, probe

PART = 320.0
# How each kind of file is written again without touching its pictures. The others become .mkv,
# which holds nearly every kind of picture.
AS_IT_WAS = {".mp4": "mp4", ".m4v": "mp4", ".mov": "mov", ".mkv": "matroska", ".avi": "avi"}
KINDS = (*AS_IT_WAS, ".webm", ".mts", ".m2ts", ".ts", ".3gp", ".3g2", ".wmv", ".asf", ".mpg",
         ".mpeg", ".vob", ".flv", ".ogv", ".mxf", ".dav")


def usual_kind(ending: str) -> str:
    return ending if ending in AS_IT_WAS else ".mkv"


def _ffmpeg(src, *args, seconds: float | None = None):
    """seconds: the length of what is encoded. A slow laptop needs less than ten times that."""
    limit = program.size_limit(src) + (0 if seconds is None else 10 * seconds)
    program.run(["ffmpeg", "-v", "error", "-y", *args], src, limit)


def parts(seconds: float, least: float = 1.0) -> list[tuple[float, float | None]]:
    """(start, length) of each part. The last one has length None: read to the end."""
    n = max(1, int((seconds - least) // PART) + 1)
    return [(i * PART, PART if i < n - 1 else None) for i in range(n)]


def make_proxy(src, dst, height=360):
    """A small H.264 copy that every browser plays. No sound, no place or phone data. height: at
    most so many lines, because more than the video has would only cost room."""
    _ffmpeg(src, "-i", src, "-map", "0:v:0", "-map_metadata", "-1", "-an",
            "-vf", f"setpts=PTS-STARTPTS,scale=-2:'trunc(min({height},ih)/2)*2'",
            "-fps_mode", "passthrough", "-enc_time_base", "1:90000", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "26", "-g", "30",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst,
            seconds=length(src))


def only_pictures(src, dst, kind: str):
    """The same pictures with their times, and nothing else: no sound, subtitles, place, title or
    name of the phone. kind: the ending of a name, which says what kind of file it will be."""
    _ffmpeg(src, "-i", src, "-map", "0:v:0", "-map_metadata", "-1", "-map_metadata:s:v", "-1",
            "-map_chapters", "-1", "-an", "-sn", "-dn", "-c", "copy", "-fflags", "+bitexact",
            "-f", AS_IT_WAS[kind], dst)


def contact_sheet(src, dst, every=2.0, columns=10, width=192):
    """One picture with a small frame every few seconds, to judge a job in a minute."""
    seconds = probe(src).seconds
    rows = max(1, -int(-seconds // (every * columns)))
    _ffmpeg(src, "-i", src, "-vf", f"fps=1/{every},scale={width}:-2,tile={columns}x{rows}",
            "-frames:v", "1", "-q:v", "4", dst, seconds=seconds)


def clip(src, dst, at: float, around=1.0):
    """The seconds around one edge, so that every number leads to something you can watch."""
    start = max(0.0, at - around)
    _ffmpeg(src, "-ss", f"{start:.3f}", "-i", src, "-t", f"{at + around - start:.3f}", "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", dst, seconds=2 * around + start / 10)
