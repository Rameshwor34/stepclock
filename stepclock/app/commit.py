"""Which code is this?"""
import subprocess
from pathlib import Path


def git_commit() -> str | None:
    """Which code made this result? '+' means that there were changes not committed yet."""
    here = Path(__file__).parent

    def git(*args):
        return subprocess.run(["git", *args], cwd=here, capture_output=True, text=True,
                              check=True, stdin=subprocess.DEVNULL).stdout.strip()
    try:
        return git("rev-parse", "--short", "HEAD") + ("+" if git("status", "--porcelain") else "")
    except (OSError, subprocess.CalledProcessError):
        return None
