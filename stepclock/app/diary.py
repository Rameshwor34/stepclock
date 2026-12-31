"""A diary for finding a fault: what the program did, with which versions, and what went wrong.

It never holds a name, a path, a code of a worker or a word that somebody typed. An error is kept
as its kind, the place in the code, and our own sentence before the names were put into it.
"""
import logging
import platform
import traceback
from importlib.metadata import PackageNotFoundError, version
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .. import full_version
from ..words import Said

LOG = logging.getLogger("stepclock")
LOG.propagate = False
PACKAGES = ("torch", "numpy", "opencv-python-headless", "fastapi", "openpyxl", "reportlab",
            "pywebview")


def file_of(root) -> Path:
    return Path(root) / "logs" / "diary.txt"


def versions() -> dict[str, str]:
    out = {"Stepclock": full_version(), "Python": platform.python_version(),
           "system": f"{platform.system()} {platform.release()} {platform.machine()}"}
    for name in PACKAGES:
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            continue
    return out


def begin(root):
    """One file of at most half a megabyte, and the one before it."""
    file = file_of(root)
    end()
    file.parent.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(file, maxBytes=500_000, backupCount=1, encoding="utf-8", delay=True)
    h.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
    LOG.addHandler(h)
    LOG.setLevel(logging.INFO)
    write("start", **versions())


def end():
    for h in list(LOG.handlers):
        LOG.removeHandler(h)
        h.close()


def write(what: str, **facts):
    LOG.info("  ".join([what, *(f"{k}={v}" for k, v in facts.items())]))


def error(e: BaseException, during: str):
    """during: one of our own words, such as learn or features."""
    said = e.args[0] if e.args and isinstance(e.args[0], Said) else None
    frames = [f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(e.__traceback__)]
    LOG.info("  ".join(["error", f"during={during}", type(e).__name__,
                        f"at={' > '.join(frames[-6:])}", f"said={said.key!r}" if said else ""]
                       ).rstrip())


def report(root, checks, settings) -> str:
    """What a person may send with a question. Nothing is sent by the program itself."""
    lines = ["Stepclock report", "It holds versions, settings and errors. It holds no video, "
             "names, codes, times or file names.", "Read it before you send it.", ""]
    lines += [f"{k}: {v}" for k, v in versions().items()]
    lines += ["", "This computer"]
    lines += [f"  {'ok  ' if ok else 'open'}  {name}" for name, ok in checks]
    lines += ["", "This study", *(f"  {k}: {v}" for k, v in settings.items()), "", "Diary"]
    try:
        lines += file_of(root).read_text(encoding="utf-8").splitlines()[-300:]
    except OSError:
        lines.append("  empty")
    return "\n".join(lines) + "\n"
