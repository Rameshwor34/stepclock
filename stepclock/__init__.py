"""Stepclock: times each step of a repeated job from video."""
from functools import lru_cache
from pathlib import Path

__version__ = "0.2.0"

FPS = 15          # every video is read at a constant 15 frames a second
HZ = FPS / 2      # one row of features covers 2 frames, so 7.5 rows a second


@lru_cache
def full_version() -> str:
    """0.2.0 for a release. Any other build names its commit, because many commits share a number.

    The build of the installer writes the file `commit.txt`. It is empty for a release.
    """
    try:
        commit = Path(__file__).with_name("commit.txt").read_text(encoding="utf-8").strip()
    except OSError:
        from .app.commit import git_commit
        commit = git_commit() or ""
    return f"{__version__}+{commit.rstrip('+')}" if commit else __version__
