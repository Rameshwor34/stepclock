"""Everything around the study: its space on the disk, its folder, a newer version, ffmpeg."""
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from .. import __version__, place
from ..words import Said, say
from . import schema
from .diary import report

RELEASES = "https://api.github.com/repos/Rameshwor34/stepclock/releases/latest"
PAGE = "https://github.com/Rameshwor34/stepclock/releases"
PARTS = {"raw": say("videos"), "proxy": say("small copies"), "feat": say("features"),
         "runs": say("models"), "approved": say("approved sheets"), "labels": say("labels")}
AN_HOUR = 3.0       # GB for one hour of video, until this study shows its own number


def size(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


def used(work) -> dict:
    """Bytes in each part of the data folder, and what one more hour of video will need."""
    parts = {name: size(work.root / name) for name in PARTS}
    hours = sum(v["seconds"] or 0 for v in work.store.videos()) / 3600
    most = parts["raw"] + parts["proxy"] + parts["feat"]
    return parts | {"all": size(work.root),
                    "hour": most / hours if hours > .05 else AN_HOUR * 1e9}


def space(work) -> tuple[Said, bool, Said]:
    u = used(work)
    free = shutil.disk_usage(work.root).free
    return say("space"), free > 3 * u["hour"], say(
        "this study uses {all:.1f} GB. One hour of video needs about {hour:.1f} GB more",
        all=u["all"] / 1e9, hour=u["hour"] / 1e9)


def _numbers(text: str) -> tuple[int, ...]:
    return tuple(map(int, re.findall(r"\d+", text)[:3]))


def newer(web) -> dict:
    """Asks GitHub once, on the order of the person. It sends nothing but the question."""
    r = web.get(RELEASES, headers={"accept": "application/vnd.github+json"})
    if r.status_code == 404:
        return {"newer": False, "tell": say("Nothing has been released yet.")}
    r.raise_for_status()
    there = str(r.json()["tag_name"])
    if _numbers(there) > _numbers(__version__):
        return {"newer": True, "page": PAGE, "tell": say(
            "Version {there} is out. This is {here}. Your study stays when you install it.",
            there=there.lstrip("v"), here=__version__)}
    return {"newer": False, "tell": say("This is the newest version, {here}.", here=__version__)}


def get_ffmpeg():
    """Windows installs it with its own program, in a window where the person says yes."""
    if sys.platform != "win32":
        raise ValueError(say("install ffmpeg with the package program of this computer, for "
                             "example: brew install ffmpeg, or: sudo apt install ffmpeg"))
    if not shutil.which("winget"):
        raise ValueError(say("this Windows has no winget. Get ffmpeg from ffmpeg.org and put its "
                             "folder on the path"))
    from .desktop import NO_BLACK_WINDOW
    # start gives winget a window of its own, with its own input.
    code = subprocess.call(["cmd", "/c", "start", "/wait", "", "winget", "install", "--id",
                            "Gyan.FFmpeg.Essentials", "-e", "--source", "winget"],
                           stdin=subprocess.DEVNULL, creationflags=NO_BLACK_WINDOW)
    look_again_for_programs()
    if code or not shutil.which("ffmpeg"):
        raise ValueError(say("ffmpeg was not installed. Try again, or close Stepclock and open "
                             "it again if the window said that it is ready"))


def look_again_for_programs():
    """A program that was installed a moment ago is on the path of new windows only."""
    if sys.platform != "win32":
        return
    import os
    import winreg
    found = []
    for root, key in ((winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                found.append(os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            continue
    here = os.environ.get("PATH", "").split(os.pathsep)
    more = [p for part in found for p in part.split(os.pathsep) if p and p not in here]
    os.environ["PATH"] = os.pathsep.join([*here, *more])


def move_to(work, folder: str, tell=lambda done, total: None) -> Path:
    """Copy the whole study into an empty folder, check it, and open that one from now on.

    The old folder stays as it is, because a copy that nobody has looked at is no reason to
    delete the original."""
    new = place.fit(folder)
    if new.resolve() == work.root or work.root in new.resolve().parents:
        raise ValueError(say("choose a folder outside the present one"))
    if place.is_study(new):
        place.choose(new)
        return new
    files = [f for f in work.root.rglob("*") if f.is_file()
             and f.parent != work.root / "labels" and f.suffix not in (".key", ".part")
             and "window" not in f.relative_to(work.root).parts[:1]]
    total, done = sum(f.stat().st_size for f in files), 0
    if shutil.disk_usage(new).free < 1.1 * total + 1e9:
        raise ValueError(say("there is not enough free space on this disk"))
    for f in files:
        to = new / f.relative_to(work.root)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, to)
        if to.stat().st_size != f.stat().st_size:
            raise ValueError(say("{name} was not copied whole. Try again", name=f.name))
        done += f.stat().st_size
        tell(done, total)
    # The labels come last. Without them, the new folder does not count as a study.
    (new / "labels").mkdir(exist_ok=True)
    part = new / "labels" / "copy.part"
    db = sqlite3.connect(part)
    try:
        with work.store.lock:
            work.store.db.backup(db)
    finally:
        db.close()
    part.replace(new / "labels" / "stepclock.sqlite")
    place.choose(new)
    return new


def fault_report(work) -> str:
    """For somebody who asks for help. The person reads it and decides who gets it."""
    store = work.store
    minutes = sum(v["seconds"] or 0 for v in store.videos()) / 60
    return report(work.root, [(str(n), ok) for n, ok, _ in work.computer()], {
        "encoder": work.encoder, "device": work.dev, "videos": len(store.videos()),
        "minutes of video": round(minutes), "jobs": len(store.jobs(hidden=True)),
        "layout of the study": schema.layout(store.db), "failed videos": len(work.errors)})


