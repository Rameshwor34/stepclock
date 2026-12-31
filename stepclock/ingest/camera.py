"""Record from a camera in the network of the firm, for a set time, into one file.

This films people at work, so the person who starts it is asked to have told them. Pictures only, no
sound. The pictures are taken as the camera sends them, with its own times.
"""
import re
from pathlib import Path
from urllib.parse import urlsplit

from ..words import say
from . import program

KNOWN = ("rtsp", "rtsps", "http", "https")


def without_password(text: str) -> str:
    """A camera has its password in its address. It must not stand in any message or file."""
    return re.sub(r"(\w+://)[^/@\s]*@", r"\1", text)


def record(address: str, out: Path, minutes: float):
    where = urlsplit(address)
    if where.scheme not in KNOWN or not where.hostname:
        raise ValueError(say("write the address of the stream as rtsp://camera/stream"))
    if not 0 < minutes <= 24 * 60:
        raise ValueError(say("record between a few seconds and 24 hours"))
    seconds = 60 * minutes
    # TCP, because a lost picture would be a hole in the time of a step.
    how = ["-rtsp_transport", "tcp"] if where.scheme.startswith("rtsp") else []
    try:
        program.run(["ffmpeg", "-v", "error", "-y", *how, "-i", address, "-t", f"{seconds:.3f}",
                     "-map", "0:v:0", "-map_metadata", "-1", "-c", "copy", "-f", "matroska",
                     str(out)], where.hostname, 60 + 1.5 * seconds)
    except ValueError as e:
        raise ValueError(say("the camera at {host} did not send a video: {why}",
                             host=where.hostname, why=without_password(str(e)))) from None
