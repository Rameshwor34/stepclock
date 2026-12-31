"""Where the study lies, so that a command from another folder finds the same one.

A folder named by the person comes first, then a study in the folder where the command runs, then
the last one that was open. Only the path is remembered, in the settings of this user account.
"""
import os
import sys
from pathlib import Path

from .words import say

DATA = "data"


def _home() -> Path:
    if named := os.environ.get("STEPCLOCK_SETTINGS"):
        return Path(named)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Stepclock"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "stepclock"


def is_study(folder) -> bool:
    return (Path(folder) / "labels" / "stepclock.sqlite").is_file()


def _read(name: str) -> Path | None:
    try:
        text = (_home() / name).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Path(text) if text else None


def _write(name: str, folder):
    _home().mkdir(parents=True, exist_ok=True)
    (_home() / name).write_text(str(Path(folder).resolve()), encoding="utf-8")


def last() -> Path | None:
    """The study that was open last, if it is still there."""
    found = _read("last.txt")
    return found if found and is_study(found) else None


def remember(folder):
    """A computer that cannot write this down works all the same."""
    try:
        if is_study(folder) and _read("last.txt") != Path(folder).resolve():
            _write("last.txt", folder)
    except OSError:
        pass


def chosen() -> Path | None:
    """The folder that was picked on the page, for the program that a double click starts."""
    return _read("study.txt")


def fit(folder) -> Path:
    """May a study lie here? The folder is made if it is not there."""
    folder = Path(folder).expanduser()
    if not folder.is_absolute():
        raise ValueError(say("write the whole path of the folder, such as {example}",
                             example=r"D:\Stepclock"))
    if folder.is_file():
        raise ValueError(say("{path} is a file and not a folder", path=str(folder)))
    if folder.is_dir() and any(folder.iterdir()) and not is_study(folder):
        raise ValueError(say("{path} holds other files. Choose an empty folder or a study",
                             path=str(folder)))
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(say("the folder {path} cannot be made here", path=str(folder))) from e
    return folder


def choose(folder):
    """The program that a double click starts opens this folder from now on."""
    _write("study.txt", folder)


def study(given: str | None, may_begin: bool, tell=lambda text: None) -> Path:
    """may_begin: this command may start a new study in the present folder."""
    if given:
        return Path(given)
    here = Path(DATA)
    if is_study(here):
        return here
    if there := last():
        tell(say("Using the study in {path}", path=str(there)))
        return there
    if not may_begin:
        raise ValueError(say("there is no study in {path}. Go to its folder, or name it with "
                             "--data", path=str(Path.cwd())))
    return here
