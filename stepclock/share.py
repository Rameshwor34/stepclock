"""Take a study to another computer: all of it, its tables, or the task for a second person.

pack      one zip file with the study, each file with its checksum, and all tables as CSV
unpack    makes a study of it in an empty folder, after every checksum was right
tables    everything that people entered, as CSV for any program
task      one video and one step sheet for a second labeller, without the answers of the first
answers   what the second person labelled, to bring back into the study
"""
import csv
import hashlib
import io
import json
import os
import shutil
import sqlite3
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from . import __version__
from .app import schema
from .app.db import Store
from .licences import check_release
from .repeats import Repeat
from .sheet import parse
from .words import say

STUDY, TASK, ANSWERS = "stepclock-study/1", "stepclock-task/1", "stepclock-answers/1"
FOLDERS = ("raw", "proxy", "seen", "approved", "runs", "settings")     # and the study file itself
VIDEOS = ("raw", "proxy")
STORED = {".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".xlsx", ".npz", ".zip", ".png", ".jpg"}
DB = "labels/stepclock.sqlite"
ROOM = 1e9          # bytes that stay free on the disk
README = """Every table of this Stepclock study as CSV: UTF-8, commas, a point in numbers, times in
seconds from the first picture of the video, days in UTC.

video      one row for each video: codes, consent number, size of the recording. No names
job        each version of each step sheet. The column sheet is JSON
repeat     one row for each repeat, with its video, job, kind and split. round 2: a second person
edge       every edge that anybody or the program ever set. The newest one of a step counts
practice   ratings and allowances, each as it was entered, as JSON
approval   who approved which numbers, and what ended an approval
log        every other decision, with the old and the new value
run        what the program learned from, and the results of the exam
line, stopwatch, shows, setting   lines, times by stopwatch, which video shows which job, settings
times      made for reading: one row for each repeat and step that counts, with its seconds
"""


# ---- tables ----
def tables(store: Store) -> dict[str, str]:
    """{name: CSV}. The PIN is not in it, because it helps nobody but a thief."""
    out = {}
    with store.lock:
        names = [r[0] for r in store.db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name")]
        for name in names:
            # The name comes from the study file itself, and a quote in it is doubled.
            rows = store.db.execute('SELECT * FROM "{}"'.format(  # noqa: S608
                name.replace('"', '""')))
            head = [c[0] for c in rows.description]
            out[name] = _csv(head, [r for r in rows if not (name == "setting" and r[0] == "pin")])
    times = []
    for job in store.jobs(hidden=True):
        sheet = store.job(job)
        for r in store.rows(None, job, approved=1):
            for before, e in zip(r["edges"], r["edges"][1:]):
                times.append([job, sheet.version, r["video"], r["id"], r["kind"], e["step"],
                              sheet.names.get(e["step"], ""),
                              round(e["seconds"] - before["seconds"], 3)])
    out["times"] = _csv(["job", "version", "video", "repeat", "kind", "step", "name", "seconds"],
                        times)
    return out


def _csv(head, rows) -> str:
    text = io.StringIO()
    w = csv.writer(text, lineterminator="\n")
    w.writerow(head)
    w.writerows([[_plain(v) for v in r] for r in rows])
    return text.getvalue()


def _plain(v):
    """Excel reads these signs as the start of a formula."""
    return f" {v}" if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v


def write_tables(store: Store, folder) -> list[Path]:
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(say("{path} holds other files. Choose an empty folder", path=str(folder)))
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, text in {f"{k}.csv": v for k, v in tables(store).items()}.items():
        # The sign at the start tells Excel that these are letters of all languages.
        (folder / name).write_text(text, encoding="utf-8-sig", newline="")
        out.append(folder / name)
    (folder / "README.txt").write_text(README, encoding="utf-8")
    return out


# ---- the whole study ----
def pack(work, out, videos=True, tell=lambda done, total: None) -> dict:
    """What is packed, and what is left out and why. The features are left out, because every
    computer can make them again, and they would double the size."""
    out, part = Path(out), Path(f"{out}.part")
    files, left = [], []
    for folder in FOLDERS:
        if folder in VIDEOS and not videos:
            continue
        for f in sorted((work.root / folder).rglob("*")):
            if not f.is_file() or f.suffix in (".part", ".tmp"):
                continue
            if f.suffix in (".pt", ".npz") and (why := _not_for_sale(f)):
                left.append({"file": f.relative_to(work.root).as_posix(), "why": why})
                continue
            files.append(f)
    if (arrivals := work.root / "arrivals.json").exists() and videos:
        files.append(arrivals)
    total = sum(f.stat().st_size for f in files)
    out.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(out.parent).free < total + ROOM:
        raise ValueError(say("there is not enough free space on this disk"))
    about = {"format": STUDY, "stepclock": __version__, "made": datetime.now(UTC).isoformat(),
             "layout": schema.NEWEST, "videos": videos, "left_out": left, "files": {}}
    copy = work.incoming / "pack.part"
    try:
        with zipfile.ZipFile(part, "x", zipfile.ZIP_DEFLATED) as z:
            with closing(sqlite3.connect(copy)) as db, work.store.lock:
                work.store.db.backup(db)
            _into(z, copy, DB, about)
            for name, text in tables(work.store).items():
                z.writestr(f"tables/{name}.csv", text)
            z.writestr("tables/README.txt", README)
            done = 0
            for f in files:
                _into(z, f, f.relative_to(work.root).as_posix(), about)
                done += f.stat().st_size
                tell(done, total)
            z.writestr("stepclock.json", json.dumps(about, ensure_ascii=False, indent=1))
        os.replace(part, out)
    finally:
        copy.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
    return about


def _not_for_sale(model: Path) -> str | None:
    """Did this model learn from data that may only be used for research? Then it stays here."""
    from .app.work import _load
    try:
        check_release(_load(model).trained_on)
    except ValueError as e:
        return str(e)
    except Exception:                   # nobody can say what a broken file learned from
        return "this file cannot be read, so nobody knows what it learned from"
    return None


def _into(z: zipfile.ZipFile, file: Path, name: str, about: dict):
    sha = hashlib.sha256()
    how = zipfile.ZIP_STORED if file.suffix.lower() in STORED else zipfile.ZIP_DEFLATED
    info = zipfile.ZipInfo.from_file(file, name)
    info.compress_type = how
    with file.open("rb") as f, z.open(info, "w", force_zip64=True) as to:
        while data := f.read(1 << 20):
            sha.update(data)
            to.write(data)
    about["files"][name] = {"sha256": sha.hexdigest(), "bytes": file.stat().st_size}


def _any(file) -> tuple[zipfile.ZipFile, dict]:
    try:
        z = zipfile.ZipFile(file)
        about = json.loads(z.read("stepclock.json"))
        return z, {"format": None} | about
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as e:
        raise ValueError(say("{name} was not made by Stepclock, or it did not arrive whole",
                             name=Path(getattr(file, "name", file)).name)) from e


def _opened(file, kind: str) -> tuple[zipfile.ZipFile, dict]:
    z, about = _any(file)
    if about["format"] != kind:
        z.close()
        raise ValueError(say("this file holds something else: {what}. Expected: {kind}",
                             what=str(about["format"])[:40], kind=kind))
    return z, about


def _out_of(z: zipfile.ZipFile, name: str, given: dict, root: Path):
    """One file, checked while it is written. A name from a file of somebody else is not trusted."""
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError(say("{name} wants to lie outside the folder, so nothing was unpacked",
                             name=name))
    to = root / path
    to.parent.mkdir(parents=True, exist_ok=True)
    sha, size = hashlib.sha256(), 0
    with z.open(name) as f, to.open("xb") as out:
        while data := f.read(1 << 20):
            sha.update(data)
            size += len(data)
            if size > given["bytes"]:
                break
            out.write(data)
    if (sha.hexdigest(), size) != (given["sha256"], given["bytes"]):
        raise ValueError(say("{name} arrived changed or not whole. Copy the zip file again",
                             name=name))


def unpack(file, folder, tell=lambda done, total: None) -> dict:
    """A study in a new folder. If anything is wrong, nothing stays of it."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(say("{path} holds other files. Choose an empty folder", path=str(folder)))
    was_there = folder.exists()
    z, about = _opened(file, STUDY)
    with z:
        if about["layout"] > schema.NEWEST:
            raise ValueError(say("a newer Stepclock made this study (layout {there}, this one "
                                 "knows {here}). Install the newest version to open it",
                                 there=about["layout"], here=schema.NEWEST))
        total, done = sum(f["bytes"] for f in about["files"].values()), 0
        folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(folder).free < total + ROOM:
            raise ValueError(say("there is not enough free space on this disk"))
        try:
            for name, given in about["files"].items():
                _out_of(z, name, given, folder)
                done += given["bytes"]
                tell(done, total)
            store = Store(folder / DB)
            try:
                if not store.healthy():
                    raise ValueError(say("the study in this file is damaged"))
            finally:
                store.close()
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            if was_there:
                folder.mkdir()
            raise
    return about


# ---- a task for a second person ----
def task(work, job: str, video: int, out) -> dict:
    """One video and one step sheet. What the first person labelled is not in it, and neither are
    the consent number and the codes of the people."""
    out, sheet, v = Path(out), work.store.job(job), work.store.video(video)
    file = work.proxy_file(video)
    if not file.exists():
        raise ValueError(say("the small copy for the player is still being made"))
    about = {"format": TASK, "stepclock": __version__, "job": sheet.as_dict(),
             "video": {"sha256": v["sha256"], "fps": v["fps"], "seconds": v["seconds"],
                       "camera": v["camera"], "gaps": v["facts"].get("gaps", [])}, "files": {}}
    with zipfile.ZipFile(out, "x") as z:
        _into(z, file, "video.mp4", about)
        z.writestr("stepclock.json", json.dumps(about, ensure_ascii=False))
    return about


def open_task(file, folder) -> tuple[str, Path]:
    """A small study with this one video, in which only the second labelling makes sense."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(say("{path} holds other files. Choose an empty folder", path=str(folder)))
    z, about = _opened(file, TASK)
    with z:
        sheet, v = parse(about["job"]), about["video"]
        (folder / "raw").mkdir(parents=True, exist_ok=True)
        (folder / "proxy").mkdir()
        _out_of(z, "video.mp4", about["files"]["video.mp4"], folder / "raw")
    shutil.copyfile(folder / "raw" / "video.mp4", folder / "proxy" / "v0001.mp4")
    store = Store(folder / DB)
    try:
        store.save_job(sheet)
        store.add_video(path="raw/video.mp4", sha256=v["sha256"], fps=v["fps"],
                        seconds=v["seconds"], camera=v["camera"], factory="task", worker="task",
                        consent="task", facts={"gaps": v["gaps"], "task": True})
    finally:
        store.close()
    return sheet.job, folder


def open_either(file, folder):
    """For the page, which does not know what the person chose."""
    z, about = _any(file)
    z.close()
    (open_task if about["format"] == TASK else unpack)(file, folder)


def _fingerprint(sheet) -> str:
    return hashlib.sha256(json.dumps(sheet.as_dict(), sort_keys=True).encode()).hexdigest()


def answers(store: Store, job: str) -> dict:
    """Every answer of the second labelling, the first one of each edge too, because how far two
    people are apart is measured on the first answers."""
    [v] = store.videos()
    repeats = [{"kind": r["kind"], "reason": r["reason"], "edges": {
        str(e["step"]): [{"seconds": h["seconds"], "who": h["who"], "made": h["made"]}
                         for h in store.history(r["id"], e["step"])] for e in r["edges"]}}
               for r in store.rows(None, job, split="exam", round=2, source="person")]
    if not repeats:
        raise ValueError(say("nothing is labelled here yet. Choose second labelling and the split "
                             "exam"))
    return {"format": ANSWERS, "job": job, "sheet": _fingerprint(store.job(job)),
            "video": v["sha256"], "repeats": repeats}


def take_answers(store: Store, given: dict) -> dict:
    """Bring them into the study of the first person. Taking a newer file again adds only what is
    new in it."""
    try:
        if given["format"] != ANSWERS:
            raise KeyError
        job, repeats = str(given["job"]), [
            (r["kind"], r.get("reason"), {int(k): [(float(h["seconds"]), str(h["who"] or ""))
                                                   for h in hs] for k, hs in r["edges"].items()})
            for r in given["repeats"]]
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise ValueError(say("this is no file with the answers of a second person")) from e
    v = next((v for v in store.videos() if v["sha256"] == given["video"]), None)
    if v is None or _fingerprint(store.job(job)) != given["sheet"]:
        raise ValueError(say("these answers belong to another video or to other steps"))
    here = {tuple((k, store.history(r["id"], k)[0]["seconds"]) for k in sorted(
        e["step"] for e in r["edges"])): r for r in store.rows(v["id"], job, split="exam", round=2)}
    new = moved = 0
    with store._write():                # all of it or nothing
        for kind, reason, edges in repeats:
            first = tuple((k, hs[0][0]) for k, hs in sorted(edges.items()))
            row = here.get(first)
            if row is None:
                times = {k: hs[0][0] for k, hs in edges.items()}
                id_ = store.add_repeat(v["id"], job, Repeat(times.pop(0), times, kind),
                                       split="exam", round=2, who=edges[0][0][1], reason=reason)
                new += 1
            else:
                id_ = row["id"]
            for k, hs in edges.items():
                there = store.history(id_, k)
                for seconds, who in hs[len(there):]:
                    store.correct(store.history(id_, k)[-1]["id"], seconds, who)
                    moved += 1
        store.note("answers", v["id"], edges[0][0][1], None, {"new": new, "moved": moved})
    return {"job": job, "video": v["id"], "new": new, "moved": moved}
