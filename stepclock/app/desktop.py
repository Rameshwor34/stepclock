"""What a double click starts on Windows: the program without a black window next to it.

pythonw.exe runs this. It starts the real program with a console that nobody sees, because
otherwise ffmpeg would flash up a black window for every video. If something goes wrong, a small
message says what.
"""
import subprocess
import sys
from pathlib import Path

from .. import place, words
from ..words import say
from . import window
from .trouble import of_log

NO_BLACK_WINDOW, OWN_BLACK_WINDOW = 0x08000000, 0x00000010      # words of Windows
LOG = Path("stepclock.log")


def tell(text: str):
    import ctypes
    user32 = getattr(ctypes, "windll").user32       # noqa: B009, mypy on Linux has no windll
    user32.MessageBoxW(None, text, "Stepclock", 0x10)


def main(more=None) -> int:
    more = list(sys.argv[1:] if more is None else more)
    if "--data" not in more and (folder := place.chosen()):
        more += ["--data", str(folder)]
    program = [str(Path(sys.executable).with_name("python.exe")), "-m", "stepclock.cli", "app"]
    if not window.possible():
        # In the browser. Closing the black window is then the only way to stop the program.
        return subprocess.call([*program, *more, "--open"], creationflags=OWN_BLACK_WINDOW,
                               stdin=subprocess.DEVNULL)
    old = LOG.exists() and LOG.stat().st_size < 1_000_000
    with LOG.open("a" if old else "w", encoding="utf-8") as log:
        code = subprocess.call([*program, "--window", *more], stdout=log,
                               stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                               creationflags=NO_BLACK_WINDOW)
    if code:
        what, last = of_log(LOG.read_text(encoding="utf-8", errors="replace"))
        tell("\n\n".join(str(words.tell(t, words.of_computer())) for t in [
            say("Stepclock has stopped."), what or last,
            say("More in {file}", file=str(LOG.resolve()))] if t))
    return code


if __name__ == "__main__":
    sys.exit(main())
