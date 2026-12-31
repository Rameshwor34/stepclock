"""Run ffmpeg and ffprobe so that they cannot wait for ever, and so that an error names the file."""
import functools
import re
import subprocess
import threading
import time
from pathlib import Path

from ..words import say

QUIET = 120.            # seconds without one new picture. Then the file is broken, not slow


def last_line(said, room=200) -> str:
    """What the program said at its end. ffmpeg writes the reason there."""
    text = said.decode(errors="replace") if isinstance(said, bytes) else said or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:room] if lines else ""


@functools.lru_cache
def version() -> str:
    """Which ffmpeg read the videos, such as 9.0.1. Another one may round a time in another way."""
    found = re.match(r"ffmpeg version (\S+)", run(["ffmpeg", "-version"], "ffmpeg", 60))
    return found[1] if found else "?"


def size_limit(path) -> float:
    """Seconds that reading through this file may take, also from a slow USB stick."""
    try:
        return 60 + Path(path).stat().st_size / 2e6
    except OSError:
        return 60


def run(command, file, limit: float, broken=False) -> str:
    """What the program printed. file: the video that the message names. broken: the program only
    reads, so an error of it says that this is no video."""
    name, words = Path(file).name, [str(c) for c in command]
    try:
        r = subprocess.run(words, capture_output=True, stdin=subprocess.DEVNULL, timeout=limit)
    except subprocess.TimeoutExpired as e:
        raise ValueError(say("{program} did not finish with {name}, so it was stopped. The file "
                             "may be damaged. Copy it again",
                             program=words[0], name=name)) from e
    if r.returncode and broken:
        raise ValueError(say("cannot read {name} as a video: {why}", name=name,
                             why=r.stderr.decode("utf-8", "replace").strip()[:200]))
    if r.returncode:
        raise ValueError(say("{program} failed on {name}: {why}", program=words[0], name=name,
                             why=last_line(r.stderr)))
    return r.stdout.decode("utf-8", "replace")


class Watch:
    """Stops a program that sends pictures when it sends none for a long time.

    Only the waiting counts: the video model may take as long as it likes with a picture.
    """
    def __init__(self, process, quiet: float | None = None):
        self.process, self.stopped = process, False
        self.quiet = QUIET if quiet is None else quiet
        self.since: float | None = None
        self.over = threading.Event()
        threading.Thread(target=self._look, daemon=True).start()

    def _look(self):
        while not self.over.wait(min(1., self.quiet / 4)):
            since = self.since
            if since is not None and time.monotonic() - since > self.quiet:
                self.stopped = True
                self.process.kill()
                return

    def read(self, pipe, size: int) -> bytes:
        self.since = time.monotonic()
        try:
            return pipe.read(size)
        finally:
            self.since = None

    def end(self):
        self.over.set()
