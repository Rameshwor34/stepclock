"""Everything that people decide or label, in one SQLite file.

Three rules are built in. Times are seconds, not frame numbers. A correction is a new row, so the
old value stays. An exam label that was made after a model ran is marked, and an exam opens once.
"""
import getpass
import json
import os
import sqlite3
import threading
from contextlib import contextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from ..repeats import Repeat
from ..sheet import JobSheet, parse
from ..words import say
from . import schema

# Every table that _add writes to, with every column it may name. A name from outside cannot get
# into a statement, whatever a later change passes on.
TABLES = {
    "video": {"id", "path", "sha256", "fps", "seconds", "camera", "factory", "worker", "consent",
              "delete_after", "facts", "added"},
    "job": {"id", "version", "sheet", "made"},
    "approval": {"job", "version", "who", "account", "why", "numbers", "made"},
    "practice": {"job", "version", "entered", "who", "account", "made"},
    "stopwatch": {"job", "version", "name", "times", "who", "made"},
    "line": {"name", "content", "who", "made", "state"},
    "edge": {"repeat", "step", "seconds", "doubt", "source", "who", "run", "made", "account"},
    "run": {"id", "job", "version", "kind", "labels", "scores", "git", "file", "made"},
    "log": {"what", "item", "old", "new", "who", "account", "made"}}
CHANGE_VIDEO = {
    "consent": "UPDATE video SET consent = ? WHERE id = ?",
    "factory": "UPDATE video SET factory = ? WHERE id = ?",
    "worker": "UPDATE video SET worker = ? WHERE id = ?",
    "camera": "UPDATE video SET camera = ? WHERE id = ?",
    "delete_after": "UPDATE video SET delete_after = ? WHERE id = ?",
    "facts": "UPDATE video SET facts = ? WHERE id = ?"}
CHANGE_REPEAT = {
    "approved": "UPDATE repeat SET approved = ? WHERE id = ?",
    "kind": "UPDATE repeat SET kind = ? WHERE id = ?",
    "reason": "UPDATE repeat SET reason = ? WHERE id = ?",
    "note": "UPDATE repeat SET note = ? WHERE id = ?"}
NEW_NUMBER = {
    "video": "UPDATE number SET last = 1 + max(last, (SELECT coalesce(max(id), 0) FROM video)) "
             "WHERE name = 'video' RETURNING last",
    "repeat": "UPDATE number SET last = 1 + max(last, (SELECT coalesce(max(id), 0) FROM repeat)) "
              "WHERE name = 'repeat' RETURNING last"}
# One statement for every question about repeats. A NULL in place of a value takes them all.
REPEATS = """SELECT * FROM repeat WHERE job = :job AND version = :version AND removed IS NULL
  AND id NOT IN (SELECT original FROM dismissed)
  AND (:video IS NULL OR video = :video) AND (:split IS NULL OR split = :split)
  AND (:round IS NULL OR round = :round) AND (:source IS NULL OR source = :source)
  AND (:approved IS NULL OR approved = :approved)"""
EDGES = """SELECT * FROM edge e WHERE repeat IN (SELECT id FROM (REPEATS)) AND id = (
  SELECT max(id) FROM edge WHERE repeat = e.repeat AND step = e.step) ORDER BY step""".replace(
      "REPEATS", REPEATS)
MEET = .2           # seconds that two repeats may share, because nobody marks an edge exactly



# What ends an approval. The study keeps the English words, and the page translates them.
ENDED = {str(t): t for t in (
    say("a repeat was added"), say("an edge was corrected"), say("an edge was added"),
    say("a repeat was reviewed"), say("a repeat was removed"), say("a removed repeat came back"),
    say("a video was deleted"), say("the rating or the allowance changed"),
    say("the words of the step sheet changed"), say("a pause was marked"),
    say("a variant of this job changed"))}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def account() -> str:
    """Who is signed in to this computer. Initials are typed, and anybody can type them."""
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):    # a container without names
        return ""


def _named(who) -> str:
    if not str(who or "").strip():
        raise ValueError(say("type your initials first, so later you know who decided"))
    return str(who).strip()


def crossing(gaps, start: float, end: float) -> bool:
    """Does this stretch run over a hole in the recording?"""
    return any(a < end and b > start for a, b in gaps)


def as_repeat(row: dict) -> Repeat:
    """From a row of Store.rows."""
    e = row["edges"]
    return Repeat(e[0]["seconds"], {x["step"]: x["seconds"] for x in e[1:]}, row["kind"],
                  {x["step"]: x["doubt"] for x in e if x["doubt"] is not None},
                  tuple(map(tuple, json.loads(row["pauses"] or "[]"))))


def _content(db) -> list[str]:
    return list(db.iterdump())


def _saved(file) -> list[str] | None:
    db = sqlite3.connect(file)
    try:
        return _content(db)
    except sqlite3.DatabaseError:       # a broken copy counts as no copy
        return None
    finally:
        db.close()


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # A second Stepclock on the same study waits for its turn. Each write takes milliseconds.
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.name, self.backups = Path(path).stem, Path(path).parent / "backup"
        try:
            self._open()
        except BaseException:
            self.db.close()             # Windows would keep the file locked
            raise

    def _open(self):
        here = schema.layout(self.db)
        if here > schema.NEWEST:
            raise ValueError(say("a newer Stepclock made this study (layout {there}, this one "
                                 "knows {here}). Install the newest version to open it",
                                 there=here, here=schema.NEWEST))
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA secure_delete = ON")    # what is deleted leaves no trace behind
        if here == schema.NEWEST:
            return
        copy = None if schema.is_empty(self.db) else self.backup()
        try:
            schema.upgrade(self.db)
        except sqlite3.Error as e:
            raise ValueError(say("this older study could not be brought to the new layout, and "
                                 "nothing in it was changed: {e}. A copy is here: {copy}",
                                 e=str(e), copy=str(copy))) from e

    def close(self):
        with self.lock:
            self.db.close()

    def __del__(self):                  # a store that nobody closed lets go of its file too
        with suppress(AttributeError, sqlite3.Error):
            self.db.close()

    @contextmanager
    def _write(self):
        """Everything inside is written together or not at all, also against a second Stepclock."""
        with self.lock:
            if self.db.in_transaction:          # part of a larger decision
                yield
                return
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                yield

    # ---- the record of decisions ----
    def note(self, what: str, item, who: str | None, old=None, new=None):
        """One more line. None is ever changed. Only deleting a video takes its lines along."""
        def text(v):
            return None if v is None else json.dumps(v, ensure_ascii=False)
        self._add("log", what=what, item=str(item), old=text(old), new=text(new), who=who,
                  account=account(), made=_now())

    def notes(self, what: str, item=None) -> list[dict]:
        rows = self._all("SELECT * FROM log WHERE what = ? AND (? IS NULL OR item = ?) ORDER BY id",
                         what, item, None if item is None else str(item))
        return [r | {k: r[k] and json.loads(r[k]) for k in ("old", "new")} for r in rows]

    def setting(self, name: str, default=None):
        found = self._all("SELECT value FROM setting WHERE name = ?", name)
        return json.loads(found[0]["value"]) if found else default

    def spend(self, job: str, video: int, seconds: float) -> dict:
        """Time that a person spent on a job in a video. It is no entry of the diary."""
        with self._write():
            spent = self.setting("spent", {})
            key = f"{job}/{video}"
            spent[key] = round(spent.get(key, 0) + seconds, 1)
            self.db.execute("INSERT OR REPLACE INTO setting VALUES ('spent', ?)",
                            (json.dumps(spent, ensure_ascii=False),))
        return spent

    def change_setting(self, name: str, value, who: str):
        with self._write():
            self.note("setting", name, _named(who), self.setting(name), value)
            self.db.execute("INSERT OR REPLACE INTO setting VALUES (?, ?)",
                            (name, json.dumps(value, ensure_ascii=False)))

    def change_secret(self, name: str, value, who: str):
        """Like a setting, but the record says only that it changed."""
        with self._write():
            self.note("setting", name, _named(who), None, "set" if value else "removed")
            self.db.execute("INSERT OR REPLACE INTO setting VALUES (?, ?)",
                            (name, json.dumps(value)))

    # ---- copies, because nobody can label the same repeat blind a second time ----
    def copies(self) -> list[Path]:
        return sorted(self.backups.glob(f"{self.name}.*.sqlite"))

    def healthy(self) -> bool:
        try:
            return self._all("PRAGMA quick_check") == [{"quick_check": "ok"}]
        except sqlite3.DatabaseError:
            return False

    def backup(self, keep=10) -> Path | None:
        """Copy everything into the folder `backup`. None if the newest copy says the same."""
        old = self.copies()
        if not self.healthy():
            raise ValueError(say(
                "the file with your labels is damaged. Close the program and put a copy in its "
                "place. Newest copy: {copy}", copy=str(old[-1]) if old else say("none")))
        self.backups.mkdir(parents=True, exist_ok=True)
        new = self.backups / f"{self.name}.{datetime.now(UTC):%Y%m%dT%H%M%S.%fZ}.sqlite"
        part = new.with_suffix(".part")
        try:
            db = sqlite3.connect(part)
            try:
                with self.lock:
                    self.db.backup(db)
                if old and _content(db) == _saved(old[-1]):
                    return None
            finally:
                db.close()
            os.replace(part, new)
        finally:
            part.unlink(missing_ok=True)
        for f in self.copies()[:-keep]:
            f.unlink()
        return new

    def _all(self, sql, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def _asked(self, sql: str, values: dict) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, values)]

    def _add(self, table, **row) -> int:
        if unknown := row.keys() - TABLES[table]:
            fault = f"no column {min(unknown)} in {table}"      # of the program, not of a person
            raise KeyError(fault)
        sql = "INSERT INTO {} ({}) VALUES ({})".format(         # noqa: S608, checked above
            table, ", ".join(row), ", ".join("?" * len(row)))
        with self._write():
            return self.db.execute(sql, tuple(row.values())).lastrowid or 0

    # ---- videos ----
    def add_video(self, *, path, sha256, fps, seconds, camera, factory, worker, consent,
                  delete_after=None, facts=None) -> int:
        said = self._said({"consent": consent, "factory": factory, "worker": worker,
                           "delete_after": delete_after})
        self.new_to_study(sha256)
        with self._write():
            return self._add("video", id=self._new_number("video"), path=str(path),
                             sha256=sha256, fps=fps, seconds=seconds, camera=camera, **said,
                             facts=json.dumps(facts or {}, ensure_ascii=False), added=_now())

    def _said(self, given: dict) -> dict:
        """What a person typed about a video, checked and written like the codes that are here."""
        out = {}
        for name, value in given.items():
            text = str(value or "").strip()
            if name == "delete_after":
                out[name] = _deletion(text)
                continue
            if not text:
                raise ValueError({
                    "consent": say("a video needs a consent number, or the name of its public data "
                                   "set"),
                    "factory": say("a video needs a code for the factory"),
                    "worker": say("a video needs a code for the worker, such as W07")}[name])
            # "w1" and "W1" are one worker. Otherwise two people seem to be filmed.
            out[name] = next((v[name] for v in self.videos()
                              if v[name].strip().casefold() == text.casefold()), text)
        return out

    def change_video(self, id_: int, who: str, **new) -> dict:
        """Correct what was typed. The old value stays in the record."""
        old = self.video(id_)
        plain = {k: v for k, v in new.items() if k in ("consent", "factory", "worker",
                                                       "delete_after")}
        fixed = self._said(plain)
        if "camera" in new:
            if new["camera"] not in ("head", "fixed"):
                raise ValueError(say("the camera is fixed, or on the head"))
            fixed["camera"] = new["camera"]
        if "facts" in new:
            fixed["facts"] = {k: v for k, v in {**old["facts"], **new["facts"]}.items()
                              if v not in ("", None)}
        changed = {k: v for k, v in fixed.items() if v != old[k]}
        with self._write():
            for k, v in changed.items():
                self.note("video", id_, _named(who), {k: old[k]}, {k: v})
                self.db.execute(CHANGE_VIDEO[k],
                                (json.dumps(v, ensure_ascii=False) if k == "facts" else v, id_))
        return self.video(id_)

    def found(self, id_: int, **facts):
        """What the program saw in the file itself. Nobody decided it, so it is no change."""
        with self._write():
            self.db.execute("UPDATE video SET facts = ? WHERE id = ?", (json.dumps(
                {**self.video(id_)["facts"], **facts}, ensure_ascii=False), id_))

    def new_to_study(self, sha256):
        old = self._all("SELECT id FROM video WHERE sha256 = ?", sha256)
        if old:
            raise ValueError(say("this video was already added as number {id}", id=old[0]["id"]))

    def _new_number(self, table: str) -> int:
        """One that no exam or model run remembers, also if its video or repeat is deleted."""
        with self._write():
            return self.db.execute(NEW_NUMBER[table]).fetchone()[0]

    def new_file(self, video: int, sha256: str):
        """The same footage in another file, for example with more faces blurred."""
        with self._write():
            self.db.execute("UPDATE video SET sha256 = ? WHERE id = ?", (sha256, video))

    def videos(self) -> list[dict]:
        return [v | {"facts": json.loads(v["facts"])}
                for v in self._all("SELECT * FROM video ORDER BY id")]

    def video(self, id_) -> dict:
        found = self._all("SELECT * FROM video WHERE id = ?", id_)
        if not found:
            raise KeyError(say("no video {id}", id=id_))
        return found[0] | {"facts": json.loads(found[0]["facts"])}

    def retention(self, today=None):
        """Report deadlines without deleting files. Older installations may have free text."""
        today = today or date.today()
        keep = self.setting("keep_days", 30)
        rows = []
        for v in self.videos():
            added = datetime.fromisoformat(v["added"]).astimezone().date()
            deadline = added + timedelta(days=keep)
            try:
                if v["delete_after"]:
                    deadline = min(deadline, date.fromisoformat(v["delete_after"]))
                status = "due" if deadline <= today else "scheduled"
            except ValueError:
                status = "check date"
            rows.append({"video": v["id"], "consent": v["consent"],
                         "deadline": deadline.isoformat(), "status": status,
                         "days": (deadline - today).days})
        return sorted(rows, key=lambda item: item["deadline"])

    def forget(self, consent: str, files=lambda video: (), who=None, video=None) -> dict:
        """Delete every row and every file that belongs to one consent number, in the copies too.

        video: only this one. What stays is one line that says when it was done, and by whom.
        """
        videos = [v for v in self.videos() if v["consent"] == consent and video in (None, v["id"])]
        n = 0
        for v in videos:
            for f in map(Path, files(v)):
                if f.exists():
                    f.unlink()
                    n += 1
        old = self.copies() if videos else []
        for f in old:
            f.unlink()
        with self._write():
            for v in videos:
                repeats = self._all("SELECT id, job FROM repeat WHERE video = ?", v["id"])
                for job in {r["job"] for r in repeats}:
                    self._changed(job, "a video was deleted")
                for what, item in [("video", v["id"]), *(("repeat", r["id"]) for r in repeats)]:
                    self.db.execute("DELETE FROM log WHERE what = ? AND item = ?",
                                    (what, str(item)))
                self.db.execute("DELETE FROM video WHERE id = ?", (v["id"],))
                spent = {k: s for k, s in self.setting("spent", {}).items()
                         if not k.endswith(f"/{v['id']}")}
                self.db.execute("UPDATE setting SET value = ? WHERE name = 'spent'",
                                (json.dumps(spent, ensure_ascii=False),))
            if videos:
                self.note("deleted", consent, who, new={"videos": len(videos), "files": n})
        if old:
            self.backup()
        return {"videos": len(videos), "files": n}

    # ---- which videos show a job ----
    def shows(self, job: str) -> dict[int, bool]:
        """What a person said. A video that nobody was asked about is not in it."""
        return {r["video"]: bool(r["yes"])
                for r in self._all("SELECT video, yes FROM shows WHERE job = ?", job)}

    def set_shows(self, job: str, videos):
        with self._write():
            self.db.executemany("INSERT OR REPLACE INTO shows VALUES (?, ?, ?)",
                                [(v["id"], job, int(v["id"] in videos)) for v in self.videos()])

    def labelled(self, job: str) -> set[int]:
        """Videos in which a person found this job, in any version of its steps."""
        return {r["video"] for r in self._all(
            "SELECT DISTINCT video FROM repeat WHERE job = ? AND removed IS NULL AND approved = 1",
            job)}

    # ---- jobs ----
    def save_job(self, sheet: JobSheet):
        text = json.dumps(sheet.as_dict(), ensure_ascii=False)
        old = self._all("SELECT version, sheet FROM job WHERE id = ? ORDER BY version DESC LIMIT 1",
                        sheet.job)
        newest = old[0]["version"] if old else None
        if newest == sheet.version and old[0]["sheet"] != text:
            raise ValueError(say("{job} version {version} exists with other words. Raise the "
                                 "version number, so old and new labels do not mix",
                                 job=sheet.job, version=sheet.version))
        if newest is None or newest + 1 == sheet.version:
            self._add("job", id=sheet.job, version=sheet.version, sheet=text, made=_now())
        elif newest != sheet.version:
            raise ValueError(say("the newest version of {job} is {newest}, so the next one is "
                                 "{next}", job=sheet.job, newest=newest, next=newest + 1))

    def reword(self, sheet: JobSheet, who: str):
        """Better words for the same steps. The labels stay, and so does the version."""
        old = self.job(sheet.job)
        if (sheet.version != old.version
                or [(s.id, s.may_skip) for s in sheet.steps]
                != [(s.id, s.may_skip) for s in old.steps]):
            raise ValueError(say("only the words can change here. Other steps need a new version"))
        with self._write():
            self.note("words", sheet.job, _named(who), old.as_dict(), sheet.as_dict())
            self.db.execute("UPDATE job SET sheet = ? WHERE id = ? AND version = ?",
                            (json.dumps(sheet.as_dict(), ensure_ascii=False), sheet.job,
                             sheet.version))
            self._changed(sheet.job, "the words of the step sheet changed")

    def hide_job(self, job: str, who: str, hidden=True):
        """Out of the list. Its labels stay, and it can come back."""
        with self._write():
            self.note("hidden", self.job(job).job, _named(who), new=hidden)
            self.db.execute("UPDATE job SET hidden = ? WHERE id = ?", (int(hidden), job))

    def jobs(self, hidden=False) -> list[str]:
        """hidden: also the ones that somebody took off the list."""
        return [r["id"] for r in self._all(
            "SELECT id, max(hidden) AS gone FROM job GROUP BY id ORDER BY id")
            if hidden or not r["gone"]]

    def job(self, job: str, version: int | None = None) -> JobSheet:
        """version: an older one. Without it, the newest."""
        r = self._all("SELECT sheet FROM job WHERE id = ? AND ? IN (version, 0) "
                      "ORDER BY version DESC LIMIT 1", job, version or 0)
        if not r:
            raise KeyError(say("no job {job}", job=job))
        return parse(json.loads(r[0]["sheet"]))

    # ---- approvals ----
    def approve_job(self, job: str, who: str, numbers=None) -> dict:
        """numbers: what was approved. It stays readable after the labels have changed."""
        id_ = self._add("approval", job=job, version=self.job(job).version, who=_named(who),
                        account=account(), made=_now(),
                        numbers=None if numbers is None else json.dumps(numbers))
        return self._all("SELECT * FROM approval WHERE id = ?", id_)[0]

    def _changed(self, job: str, why: str):
        """Whoever approved the times has not seen this change, so the sheet is a draft again."""
        for version in [r["version"] for r in self._all(
                "SELECT version, who FROM approval WHERE id IN "
                "(SELECT max(id) FROM approval WHERE job = ? GROUP BY version)", job) if r["who"]]:
            self._add("approval", job=job, version=version, why=why, made=_now())
        main = self.job(job).variant_of         # its times are part of the main job
        if main and main in self.jobs(hidden=True):
            self._changed(main, "a variant of this job changed")

    def approvals(self, job: str) -> list[dict]:
        """Every approval and what ended it, oldest first. Also of older versions of the steps."""
        rows = self._all("SELECT * FROM approval WHERE job = ? ORDER BY id", job)
        return [r | {"numbers": r["numbers"] and json.loads(r["numbers"])} for r in rows]

    def approval(self, job: str) -> dict | None:
        """The one that holds now."""
        version = self.job(job).version
        last = next((a for a in reversed(self.approvals(job)) if a["version"] == version), None)
        return last if last and last["who"] else None

    def approved_by(self, job: str) -> str | None:
        now = self.approval(job)
        return now["who"] if now else None

    def add_practice(self, job: str, entered: dict, who: str) -> int:
        """Rating, allowance and the rest. Older entries stay, so everyone can see what changed."""
        if not who.strip():
            raise ValueError(say("type your initials, so that the sheet says who rated"))
        with self._write():
            self._changed(job, "the rating or the allowance changed")
            return self._add("practice", job=job, version=self.job(job).version,
                             entered=json.dumps(entered, ensure_ascii=False), who=who.strip(),
                             account=account(), made=_now())

    def practices(self, job: str, version: int | None = None) -> list[dict]:
        """For the newest version of the steps. Other steps need other ratings."""
        rows = self._all("SELECT * FROM practice WHERE job = ? AND version = ? ORDER BY id", job,
                         version or self.job(job).version)
        return [r | {"entered": json.loads(r["entered"])} for r in rows]

    def add_stopwatch(self, job: str, name: str, times: list[dict[int, float]], who: str) -> int:
        """Times that somebody took with a stopwatch. They never mix with the ones from video."""
        if any(w["name"] == name for w in self.stopwatches(job)):
            raise ValueError(say("there is a stopwatch study with this name already"))
        return self._add("stopwatch", job=job, version=self.job(job).version, name=name,
                         times=json.dumps(times), who=_named(who), made=_now())

    def stopwatches(self, job: str) -> list[dict]:
        rows = self._all("SELECT * FROM stopwatch WHERE job = ? AND version = ? ORDER BY id", job,
                         self.job(job).version)
        return [r | {"times": [{int(k): t for k, t in one.items()}
                               for one in json.loads(r["times"])]} for r in rows]

    # ---- lines ----
    def add_line(self, name: str, content: str, who: str) -> int:
        if not (name := name.strip()[:80]):
            raise ValueError(say("give the line a name"))
        return self._add("line", name=name, content=content, who=_named(who), made=_now())

    def lines(self) -> list[dict]:
        """The newest version of each line, by name."""
        rows = self._all("SELECT * FROM line WHERE id IN (SELECT max(id) FROM line GROUP BY name) "
                         "ORDER BY name")
        return [r | {"content": json.loads(r["content"])} for r in rows]

    def approve_line(self, id_: int, who: str, state: str):
        """state: what the times of the line were made of. Another state ends the approval."""
        with self._write():
            self.note("line", id_, _named(who), new="approved")
            self.db.execute("UPDATE line SET approved_by = ?, state = ? WHERE id = ?",
                            (_named(who), state, id_))

    # ---- repeats and edges ----
    def add_repeat(self, video: int, job: str, r: Repeat, *, split="work", who=None, round=1,
                   source="person", reason=None, run=None, asks=None, gain=None) -> int:
        sheet = self.job(job)
        times = [r.start, *(r.ends[k] for k in sorted(r.ends))]
        if not r.ends or not set(r.ends) <= set(sheet.names):
            raise ValueError(say("the steps of {job} are {numbers}",
                                 job=job, numbers=sorted(sheet.names)))
        long = self.video(video)["seconds"] or 0
        if not all(0 <= t <= long + 1 for t in times):          # not a number is refused here too
            raise ValueError(say("each edge must lie inside the video, between 0 and {long:.0f} s",
                                 long=long))
        if any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError(say("each step must end after it starts"))
        if r.kind == "normal" and not sheet.required <= set(r.ends):
            raise ValueError(say("a normal repeat has every step. Mark this one odd or unfinished"))
        gaps = self.video(video)["facts"].get("gaps", ())
        if r.kind == "normal" and crossing(gaps, times[0], times[-1]):
            if source == "person":
                raise ValueError(say("the recording has a hole in this repeat, so its time is not "
                                     "known. Mark it odd"))
            r = Repeat(r.start, r.ends, "unfinished", r.doubt)
        by = account() if source == "person" else None
        with self._write():
            if source == "person":
                self._free(video, job, round, r)
                self._changed(job, "a repeat was added")
            id_ = self.db.execute(
                "INSERT INTO repeat (id, video, job, version, kind, reason, split, round, "
                "source, approved, asks, gain, pauses, made) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self._new_number("repeat"), video, job, sheet.version, r.kind, reason, split,
                 round, source, int(source == "person"), asks, gain,
                 json.dumps(r.pauses) if r.pauses else None, _now())).lastrowid or 0
            self.db.executemany(
                "INSERT INTO edge (repeat, step, seconds, doubt, source, who, run, made, account) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(id_, k, float(t), r.doubt.get(k), source, who, run, _now(), by)
                 for k, t in [(0, r.start), *sorted(r.ends.items())]])
        return id_

    def _which(self, video, job, split=None, round=1, source=None, approved=None, version=None):
        return {"job": job, "version": version or self.job(job).version, "video": video,
                "split": split, "round": round, "source": source, "approved": approved}

    def rows(self, video: int | None, job: str, **which) -> list[dict]:
        """The rows of `repeats`, each with its edges as they are now. Two questions to the
        database, however many repeats there are."""
        asked = self._which(video, job, **which)
        rows: dict[int, dict] = {r["id"]: r | {"edges": []} for r in self._asked(REPEATS, asked)}
        for e in self._asked(EDGES, asked):
            rows[e["repeat"]]["edges"].append(e)
        gaps = {v["id"]: v["facts"]["gaps"] for v in self.videos() if v["facts"].get("gaps")}
        for r in rows.values():         # labelled before the program looked for holes
            if r["kind"] == "normal" and crossing(gaps.get(r["video"], ()),
                                                  r["edges"][0]["seconds"],
                                                  r["edges"][-1]["seconds"]):
                r["kind"] = "unfinished"
        return sorted(rows.values(), key=lambda r: r["edges"][0]["seconds"])

    def repeats(self, video: int | None, job: str, split=None, round=1, source=None,
                approved=None, version=None) -> list[tuple[int, Repeat]]:
        """[(repeat number, Repeat)] in order of time, for the newest version of the job."""
        return [(r["id"], as_repeat(r)) for r in self.rows(
            video, job, split=split, round=round, source=source, approved=approved,
            version=version)]

    def _free(self, video, job, round, r: Repeat, but=None):
        """A moment belongs to one repeat. Guesses that nobody approved do not count."""
        for id_, other in self.repeats(video, job, round=round, approved=1):
            if id_ != but and min(r.end, other.end) - max(r.start, other.start) > MEET:
                raise ValueError(say("the repeat from {start:.1f} to {end:.1f} s is labelled "
                                     "already. Remove it first, or move its edges",
                                     start=other.start, end=other.end))

    def repeat_row(self, id_: int) -> dict:
        found = self._all("SELECT * FROM repeat WHERE id = ?", id_)
        if not found:
            raise KeyError(say("no repeat {id}", id=id_))
        return found[0]

    def edges(self, repeat: int) -> list[dict]:
        return self._all("SELECT * FROM edge WHERE id IN (SELECT max(id) FROM edge "
                         "WHERE repeat = ? GROUP BY step) ORDER BY step", repeat)

    def numbers_of(self, video: int) -> list[dict]:
        """Every repeat of a video, also removed ones and those of older steps."""
        return self._all("SELECT id, job, version, kind, source, approved, removed FROM repeat "
                         "WHERE video = ? ORDER BY id", video)

    def edge(self, id_: int) -> dict:
        found = self._all("SELECT * FROM edge WHERE id = ?", id_)
        if not found:
            raise KeyError(say("no edge {id}", id=id_))
        return found[0]

    def history(self, repeat: int, step: int) -> list[dict]:
        return self._all("SELECT * FROM edge WHERE repeat = ? AND step = ? ORDER BY id",
                         repeat, step)

    def correct(self, edge: int, seconds: float, who: str) -> int:
        old = self.edge(edge)
        now = {e["step"]: e["seconds"] for e in self.edges(old["repeat"])}
        before = max((t for k, t in now.items() if k < old["step"]), default=-1e-9)
        long = self.video(self.repeat_row(old["repeat"])["video"])["seconds"] or 0
        after = min((t for k, t in now.items() if k > old["step"]), default=long + 1)
        if not before < seconds < after:
            raise ValueError(say("this edge must stay between {before:.2f} and {after:.2f} seconds",
                                 before=before, after=after))
        row = self.repeat_row(old["repeat"])
        self._still_open(row)
        with self._write():
            if row["approved"]:
                now[old["step"]] = seconds
                self._free(row["video"], row["job"], row["round"],
                           Repeat(now.pop(0), now), but=row["id"])
            self._changed(row["job"], "an edge was corrected")
            return self._add("edge", repeat=old["repeat"], step=old["step"],
                             seconds=float(seconds), doubt=None, source="person", who=who,
                             run=None, account=account(), made=_now())

    def add_edge(self, repeat: int, step: int, seconds: float, who: str) -> int:
        """The end of a step that everybody missed, so that the repeat need not be done again."""
        row, now = self.repeat_row(repeat), {e["step"]: e["seconds"] for e in self.edges(repeat)}
        if step in now or step not in self.job(row["job"]).names:
            raise ValueError(say("this repeat does not lack step {step}", step=step))
        before = max(t for k, t in now.items() if k < step)
        after = min((t for k, t in now.items() if k > step),
                    default=(self.video(row["video"])["seconds"] or 0) + 1)
        if not before < seconds < after:
            raise ValueError(say("this edge must stay between {before:.2f} and {after:.2f} seconds",
                                 before=before, after=after))
        self._still_open(row)
        with self._write():
            if row["approved"]:
                now[step] = seconds
                self._free(row["video"], row["job"], row["round"], Repeat(now.pop(0), now),
                           but=repeat)
            self._changed(row["job"], "an edge was added")
            return self._add("edge", repeat=repeat, step=step, seconds=float(seconds), doubt=None,
                             source="person", who=_named(who), run=None, account=account(),
                             made=_now())

    def _still_open(self, row: dict):
        """The result of an opened exam belongs to the labels as they were."""
        if self._in_opened_exam(row):
            raise ValueError(say("this label belongs to an opened exam, so it stays as it was. "
                                 "`stepclock retire-exam` moves it to learning, and then it can "
                                 "change"))

    def _in_opened_exam(self, row: dict) -> bool:
        if row["split"] != "exam":
            return False
        return any(row["id"] in run["labels"] or (row["round"] == 2 and row["made"] < run["made"])
                   for run in self.runs(row["job"])
                   if run["kind"] == "exam")

    def review(self, repeat: int, *, approved=None, kind=None, reason=None, note=None, who=None):
        row = self.repeat_row(repeat)
        new = {k: v for k, v in (("approved", approved), ("kind", kind), ("reason", reason),
                                 ("note", note)) if v is not None and v != row[k]}
        if new.keys() & {"approved", "kind"}:
            self._still_open(row)
        if approved and not row["approved"]:
            times = {e["step"]: e["seconds"] for e in self.edges(repeat)}
            self._free(row["video"], row["job"], row["round"], Repeat(times.pop(0), times),
                       but=repeat)
        normal = (kind or row["kind"]) == "normal"
        if normal and (kind or approved) and not self.job(row["job"]).required <= {
                e["step"] for e in self.edges(repeat)}:
            raise ValueError(say("a normal repeat has every step. Mark this one odd or unfinished"))
        with self._write():
            if new.keys() - {"note"}:
                self._changed(row["job"], "a repeat was reviewed")
            for name, value in new.items():
                self.db.execute(CHANGE_REPEAT[name], (value, repeat))
            if new:
                self.note("repeat", repeat, who, {k: row[k] for k in new}, new)

    def set_pauses(self, repeat: int, pauses, who: str):
        """Seconds inside a repeat in which nobody worked. They leave the times of the steps."""
        row = self.repeat_row(repeat)
        self._still_open(row)
        r = as_repeat(row | {"edges": self.edges(repeat)})
        new = sorted((float(a), float(b)) for a, b in pauses)
        if any(not r.start <= a < b <= r.end for a, b in new) or any(
                b > c for (_, b), (c, _) in zip(new, new[1:])):
            raise ValueError(say("a pause lies inside the repeat, from {start:.2f} to {end:.2f} s, "
                                 "and two pauses do not overlap", start=r.start, end=r.end))
        if any(t <= 0 for t in Repeat(r.start, r.ends, pauses=tuple(new)).step_times().values()):
            raise ValueError(say("a pause cannot fill a whole step. Mark the repeat odd"))
        with self._write():
            self._changed(row["job"], "a pause was marked")
            self.note("repeat", repeat, _named(who), {"pauses": r.pauses}, {"pauses": new})
            self.db.execute("UPDATE repeat SET pauses = ? WHERE id = ?",
                            (json.dumps(new) if new else None, repeat))

    def set_setup(self, repeat: int, setup: bool, who: str):
        """The first pieces after a change. They count as odd, and the sheet lists them apart."""
        self.review(repeat, kind="odd" if setup else "normal", who=_named(who))
        with self._write():
            self._changed(self.repeat_row(repeat)["job"], "a repeat was reviewed")
            self.db.execute("UPDATE repeat SET setup = ? WHERE id = ?", (int(setup), repeat))

    def remove_repeat(self, repeat: int, who=None):
        """Out of every count and list. The labels stay in the file, and restore() finds them."""
        row = self.repeat_row(repeat)
        if self._in_opened_exam(row):
            raise ValueError(say("this label belongs to an opened exam, so it stays. If the "
                                 "repeat was unusual, mark it odd"))
        with self._write():
            self._changed(row["job"], "a repeat was removed")
            self.db.execute("UPDATE repeat SET removed = ? WHERE id = ?", (_now(), repeat))
            self.note("repeat", repeat, who, {"removed": False}, {"removed": True})

    def restore(self, repeat: int, who=None):
        row = self.repeat_row(repeat)
        if not row["removed"]:
            return
        times = {e["step"]: e["seconds"] for e in self.edges(repeat)}
        with self._write():
            if row["approved"]:
                self._free(row["video"], row["job"], row["round"], Repeat(times.pop(0), times))
            self._changed(row["job"], "a removed repeat came back")
            self.db.execute("UPDATE repeat SET removed = NULL WHERE id = ?", (repeat,))
            self.note("repeat", repeat, who, {"removed": True}, {"removed": False})

    def revise_guess(self, repeat, who, at=None):
        """Dismiss an unapproved prediction or split it into two proposals for review."""
        if not who.strip():
            raise ValueError(say("initials required"))
        with self._write():
            old = self.repeat_row(repeat)
            if (old["source"] != "model" or old["approved"] or old["split"] != "work"
                    or old["version"] != self.job(old["job"]).version
                    or self._all("SELECT 1 FROM dismissed WHERE original = ?", repeat)):
                raise ValueError(say("only a pending model guess can be dismissed or split"))
            edges = self.edges(repeat)
            start, end = edges[0]["seconds"], edges[-1]["seconds"]
            if at is not None and not start < at < end:
                raise ValueError(say("place the playhead inside this repeat"))
            self.db.execute("INSERT INTO dismissed VALUES (?,?,?,?)",
                            (repeat, who.strip(), at, _now()))
            if at is None:
                return []
            children = []
            for a, b in ((start, at), (at, end)):
                child = self._new_number("repeat")
                self.db.execute(
                    "INSERT INTO repeat (id, video, job, version, kind, reason, split, round, "
                    "source, approved, made) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'work', 1, 'model', 0, ?)",
                    (child, old["video"], old["job"], old["version"], old["kind"],
                     f"Split from repeat {repeat}. Check all edges.", _now()))
                for edge in edges:
                    # Only the new dividing edge is a human mark. The rest are provisional.
                    position = a + (edge["seconds"] - start) / (end - start) * (b - a)
                    if edge == edges[-1]:
                        position = b
                    marked = position == at
                    self.db.execute(
                        "INSERT INTO edge (repeat, step, seconds, source, who, run, made) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (child, edge["step"], position, "person" if marked else "model",
                         who.strip() if marked else None, edge["run"], _now()))
                children.append(child)
            return children

    def join(self, repeat: int, who: str) -> list[int]:
        """Make one guess of two that belong together. Both old ones stay in the file."""
        old = self.repeat_row(repeat)
        rows = [r for r in self.rows(old["video"], old["job"], source="model", approved=0)
                if r["split"] == "work"]
        i = next((i for i, r in enumerate(rows) if r["id"] == repeat), None)
        if i is None or i + 1 >= len(rows):
            raise ValueError(say("there is no pending guess after this one to join it with"))
        one, two = as_repeat(rows[i]), as_repeat(rows[i + 1])
        ends = dict(one.ends)
        last = max(two.ends)
        if last <= max(ends):           # the first one seemed whole, so its last edge was too early
            ends = {k: t for k, t in ends.items() if k < last}
        ends |= {k: t for k, t in two.ends.items() if k not in ends}
        times = [one.start, *(ends[k] for k in sorted(ends))]
        if any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError(say("the edges of these two do not follow each other. Dismiss both "
                                 "and label the repeat by hand"))
        whole = self.job(old["job"]).required <= set(ends)
        with self._write():
            for r in rows[i:i + 2]:
                self.db.execute("INSERT INTO dismissed VALUES (?,?,?,?)",
                                (r["id"], _named(who), None, _now()))
            return [self.add_repeat(old["video"], old["job"], Repeat(
                one.start, ends, "normal" if whole else "unfinished"), source="model",
                run=rows[i]["edges"][0]["run"], reason="Joined from two guesses. Check all edges.")]

    def accept_unseen(self, ids, who: str, checked: int, wrong: int) -> int:
        """Accept guesses that nobody looked at, after a sample was checked. The record says so."""
        with self._write():
            for i in ids:
                self.review(i, approved=1, who=_named(who))
            row = self.repeat_row(ids[0])
            self.note("sample", row["job"], who, new={
                "video": row["video"], "version": row["version"], "accepted": len(ids),
                "checked": checked, "wrong": wrong, "repeats": list(ids)})
        return len(ids)

    def clear_guesses(self, video: int, job: str):
        """Drop the guesses that no person touched, before a new model adds its own."""
        with self._write():
            self.db.execute("DELETE FROM repeat WHERE video = ? AND job = ? AND approved = 0 AND "
                            "id NOT IN (SELECT original FROM dismissed) AND "
                            "id NOT IN (SELECT repeat FROM edge WHERE source = 'person')",
                            (video, job))

    # ---- runs and the exam ----
    def add_run(self, job: str, kind: str, scores: dict, labels: list[int], git=None,
                file=None) -> int:
        return self._add("run", job=job, version=self.job(job).version, kind=kind,
                         labels=json.dumps(sorted(labels)), scores=json.dumps(scores), git=git,
                         file=file, made=_now())

    def name_file(self, run: int, name: str):
        with self._write():
            self.db.execute("UPDATE run SET file = ? WHERE id = ?", (name, run))

    def runs(self, job: str) -> list[dict]:
        rows = self._all("SELECT * FROM run WHERE job = ? ORDER BY id", job)
        return [r | {"scores": json.loads(r["scores"]), "labels": json.loads(r["labels"])}
                for r in rows]

    def skip_answers(self) -> list[tuple[float, bool]]:
        """(how clear a skipped step looked, was it skipped) for each question that got an answer.

        A required step that was skipped makes the repeat odd, or the guess goes away."""
        return [(r["gain"], bool(r["skipped"])) for r in self._all(
            "SELECT r.gain, (r.kind <> 'normal' OR d.original IS NOT NULL OR r.removed IS NOT NULL"
            ") AS skipped FROM repeat r LEFT JOIN dismissed d ON d.original = r.id "
            "WHERE r.asks IS NOT NULL AND r.gain IS NOT NULL AND (r.approved = 1 OR "
            "d.original IS NOT NULL OR r.removed IS NOT NULL)")]

    def corrected_since(self, job: str) -> int:
        """Edges that a person moved after the program learned the last time."""
        last = next((r["made"] for r in reversed(self.runs(job)) if r["kind"] == "model"), None)
        return self._all(
            "SELECT count(*) AS n FROM edge_now e JOIN repeat r ON r.id = e.repeat "
            "WHERE r.job = ? AND r.version = ? AND r.source = 'model' AND e.source = 'person' "
            "AND e.made > ?", job, self.job(job).version, last)[0]["n"] if last else 0

    def exam_record(self, job: str) -> dict | None:
        """How the labels of the exam were made: by whom, when, in how many sittings, and how many
        edges were moved later."""
        rows = self._all(
            "SELECT r.id, min(e.made) AS first, max(e.made) AS last, min(e.who) AS who, "
            "r.video, min(e.seconds) AS at FROM repeat r JOIN edge e ON e.repeat = r.id "
            "WHERE r.job = ? AND r.version = ? AND r.split = 'exam' AND r.round = 1 AND "
            "r.removed IS NULL AND e.source = 'person' GROUP BY r.id ORDER BY first, r.id", job,
            self.job(job).version)
        if not rows:
            return None
        made = [datetime.fromisoformat(r["first"]) for r in rows]
        gaps = [(b - a).total_seconds() for a, b in zip(made, made[1:])]
        close = [g for g in gaps if g <= 1800]
        moved = self._all("SELECT count(*) AS n FROM edge a JOIN edge b ON a.repeat = b.repeat AND "
                          "a.step = b.step AND b.id > a.id WHERE a.repeat IN (SELECT value FROM "
                          "json_each(?))", json.dumps([r["id"] for r in rows]))[0]["n"]
        places = [(r["video"], r["at"]) for r in rows]
        return {"n": len(rows), "who": sorted({r["who"] for r in rows if r["who"]}),
                "first": rows[0]["first"], "last": rows[-1]["first"], "moved": moved,
                "sittings": 1 + sum(g > 1800 for g in gaps),
                "seconds": float(np.median(close)) if close else None,
                "in_order": places == sorted(places)}

    def exam_seen_by_a_model(self, job: str) -> list[int]:
        """Exam repeats labelled, or moved, on a video after a model had timed that video.

        Older runs did not write down their videos, so they count for every video. An exam shows
        nobody where the edges are, so it spoils nothing.
        """
        runs = [r for r in self.runs(job) if r["kind"] == "model"]
        rows = self._all(
            "SELECT r.id, r.video, max(e.made) AS made FROM repeat r "
            "JOIN edge e ON e.repeat = r.id WHERE r.job = ? AND r.version = ? "
            "AND r.split = 'exam' AND r.round = 1 AND r.removed IS NULL "
            "GROUP BY r.id ORDER BY r.id", job, self.job(job).version)
        return [e["id"] for e in rows if any(
            r["made"] < e["made"] and e["video"] in r["scores"].get("videos", [e["video"]])
            for r in runs)]

    @staticmethod
    def unfinished(run: dict) -> bool:
        """An exam that stopped before it had a result. Nobody has seen anything of it.

        The exam of the factory study names its commit at once and never counts as unfinished.
        """
        return run["kind"] == "exam" and not run["scores"] and not run["git"]

    def open_exam(self, job: str, labels=None) -> int:
        """Record that the exam was opened. A second look at the same repeats is refused.

        labels: the numbers of the repeats that the exam has read. If left out, all there are.
        """
        with self._write():             # also against a second Stepclock
            ids = set(labels or [i for i, _ in self.repeats(None, job, split="exam")])
            exams = [r for r in self.runs(job) if r["kind"] == "exam"]
            known = {i for r in exams if not self.unfinished(r) for i in r["labels"]}
            if not ids:
                raise ValueError(say("there are no exam repeats yet"))
            if ids <= known:
                raise ValueError(say("an exam opens once, and this one was opened before"))
            if ids & known:
                raise ValueError(say("{n} exam repeats are known already. Use only new ones: "
                                     "run `stepclock retire-exam`, which moves the old ones to "
                                     "learn", n=len(ids & known)))
            for r in exams:
                if self.unfinished(r) and set(r["labels"]) == ids:
                    return r["id"]
            return self.db.execute(
                "INSERT INTO run (job, version, kind, labels, scores, made) "
                "VALUES (?, ?, 'exam', ?, '{}', ?)",
                (job, self.job(job).version, json.dumps(sorted(ids)), _now())).lastrowid or 0

    def reserve_factories(self, factories, cases, commit):
        """One transaction so concurrent or failed requests cannot reopen a held-out factory."""
        selected: dict[str, set[int]] = {}
        for _, job, _, _, _, truth in cases:
            selected.setdefault(job, set()).update(i for i, _ in truth)
        ids = {}
        with self._write():
            for factory in factories:
                if self._all("SELECT 1 FROM factory_exam WHERE factory = ?", factory):
                    raise ValueError(say("factory {factory} was opened before", factory=factory))
                self.db.execute("INSERT INTO factory_exam VALUES (?,?,?)",
                                (factory, commit, _now()))
            for job, labels in selected.items():
                if any(labels.intersection(r["labels"]) for r in self.runs(job)
                       if r["kind"] == "exam"):
                    raise ValueError(say("exam labels for {job} were opened before", job=job))
                ids[job] = self.db.execute(
                    "INSERT INTO run (job, version, kind, labels, scores, git, made) "
                    "VALUES (?, ?, 'exam', ?, '{}', ?, ?)",
                    (job, self.job(job).version, json.dumps(sorted(labels)), commit, _now())
                ).lastrowid
        return ids

    def finish_exam(self, run: int, scores: dict):
        with self._write():
            self.db.execute("UPDATE run SET scores = ? WHERE id = ?", (json.dumps(scores), run))

    def retire_exam(self, job: str) -> int:
        """Known exam repeats are no exam any more. They may teach the next model."""
        known = {i for r in self.runs(job) if r["kind"] == "exam" for i in r["labels"]}
        with self._write():
            return self.db.executemany(
                "UPDATE repeat SET split = 'learn' WHERE id = ? AND split = 'exam'",
                [(i,) for i in known]).rowcount

    def labelled_twice_before(self, job: str) -> bool:
        """Did two people label an earlier version of this step sheet already?"""
        return bool(self._all("SELECT 1 FROM repeat WHERE job = ? AND version < ? AND round = 2 "
                              "AND split = 'exam' AND removed IS NULL", job, self.job(job).version))

    def noise_floor(self, job: str, videos=None) -> float | None:
        """Median difference in seconds between your first and your second labelling.

        Only the first answers count. Otherwise, moving the second labels onto the first ones
        would make anyone look steady.
        """
        gaps = []
        for one, two in self.labelled_twice(job, videos):
            a, b = ({0: r.start, **r.ends} for r in (one, two))
            gaps += [abs(a[k] - b[k]) for k in a.keys() & b.keys()]
        return float(np.median(gaps)) if gaps else None

    def labelled_twice(self, job: str, videos=None) -> list[tuple[Repeat, Repeat]]:
        """[(first answer, second answer)] for each repeat that was labelled in both rounds."""
        from ..metrics.edges import match
        out = []
        for v in self.videos():
            if videos is not None and v["id"] not in videos:
                continue
            one, two = ([self._at_first(id_, r) for id_, r in
                         self.repeats(v["id"], job, round=n, source="person")] for n in (1, 2))
            out += [(one[j], two[i]) for i, j in match(two, one)]
        return out

    def _at_first(self, id_: int, r: Repeat) -> Repeat:
        times = {e["step"]: self.history(id_, e["step"])[0]["seconds"] for e in self.edges(id_)}
        return Repeat(times.pop(0), times, r.kind)


def _deletion(text: str) -> str | None:
    if not text:
        return None
    try:
        day = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(say("delete-after needs a date like 2027-06-30")) from exc
    if day < date.today():
        raise ValueError(say("the deletion date {day} has passed already. Check the year",
                             day=day.isoformat()))
    return day.isoformat()
