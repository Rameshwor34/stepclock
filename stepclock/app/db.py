"""Everything that people decide or label, in one SQLite file.

Three rules are built in. Times are seconds, not frame numbers. A correction is a new row, so the
old value stays. An exam label that was made after a model ran is marked, and an exam opens once.
"""
import json
import os
import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from ..repeats import Repeat
from ..sheet import JobSheet, parse
from ..words import say

TABLES = """
CREATE TABLE IF NOT EXISTS video (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE, fps REAL, seconds REAL,
  camera TEXT CHECK (camera IN ('head', 'fixed')), factory TEXT NOT NULL, worker TEXT NOT NULL,
  consent TEXT NOT NULL, delete_after TEXT, added TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job (
  id TEXT NOT NULL, version INTEGER NOT NULL, sheet TEXT NOT NULL, made TEXT NOT NULL,
  approved_by TEXT, PRIMARY KEY (id, version));
CREATE TABLE IF NOT EXISTS repeat (
  id INTEGER PRIMARY KEY, video INTEGER NOT NULL REFERENCES video ON DELETE CASCADE,
  job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('normal', 'odd', 'unfinished')), reason TEXT,
  split TEXT NOT NULL CHECK (split IN ('learn', 'tune', 'exam', 'work')),
  round INTEGER NOT NULL DEFAULT 1, source TEXT NOT NULL CHECK (source IN ('person', 'model')),
  approved INTEGER NOT NULL, made TEXT NOT NULL,
  FOREIGN KEY (job, version) REFERENCES job);
CREATE TABLE IF NOT EXISTS edge (          -- step 0 is the start of the repeat
  id INTEGER PRIMARY KEY, repeat INTEGER NOT NULL REFERENCES repeat ON DELETE CASCADE,
  step INTEGER NOT NULL, seconds REAL NOT NULL, doubt REAL,
  source TEXT NOT NULL CHECK (source IN ('person', 'model')), who TEXT, run INTEGER,
  made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS factory_exam (
  factory TEXT PRIMARY KEY, git TEXT NOT NULL, made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dismissed (
  original INTEGER PRIMARY KEY REFERENCES repeat(id) ON DELETE CASCADE,
  who TEXT NOT NULL, at_seconds REAL, made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS run (
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('model', 'exam')), labels TEXT NOT NULL,
  scores TEXT NOT NULL, git TEXT, file TEXT, made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS practice (      -- rating and allowance, as a person entered them
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL, entered TEXT NOT NULL,
  who TEXT NOT NULL, made TEXT NOT NULL, FOREIGN KEY (job, version) REFERENCES job);
CREATE TRIGGER IF NOT EXISTS practice_is_never_overwritten BEFORE UPDATE ON practice
  BEGIN SELECT RAISE(ABORT, 'add a change as a new row'); END;
CREATE TRIGGER IF NOT EXISTS edge_is_never_overwritten BEFORE UPDATE ON edge
  BEGIN SELECT RAISE(ABORT, 'add a correction as a new row'); END;
CREATE INDEX IF NOT EXISTS repeat_of_job ON repeat (job, version, video);
CREATE INDEX IF NOT EXISTS edge_of_repeat ON edge (repeat, step, id);
CREATE VIEW IF NOT EXISTS edge_now AS      -- the newest value of each edge
  SELECT * FROM edge WHERE id IN (SELECT max(id) FROM edge GROUP BY repeat, step);
"""


MEET = .2           # seconds that two repeats may share, because nobody marks an edge exactly


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def as_repeat(row: dict) -> Repeat:
    """From a row of Store.rows."""
    e = row["edges"]
    return Repeat(e[0]["seconds"], {x["step"]: x["seconds"] for x in e[1:]}, row["kind"],
                  {x["step"]: x["doubt"] for x in e if x["doubt"] is not None})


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
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(TABLES)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA secure_delete = ON")    # what is deleted leaves no trace behind
        self.lock = threading.RLock()
        self.name, self.backups = Path(path).stem, Path(path).parent / "backup"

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

    def _add(self, table, **row) -> int:
        names = ", ".join(row)
        with self.lock, self.db:
            return self.db.execute(     # the names come from this file, never from outside
                f"INSERT INTO {table} ({names}) VALUES ({', '.join('?' * len(row))})",  # noqa: S608
                tuple(row.values())).lastrowid or 0

    # ---- videos ----
    def add_video(self, *, path, sha256, fps, seconds, camera, factory, worker, consent,
                  delete_after=None) -> int:
        if not str(consent).strip():
            raise ValueError(say("a video needs a consent number, or the name of its public data "
                                 "set"))
        if delete_after:
            try:
                delete_after = date.fromisoformat(delete_after).isoformat()
            except ValueError as exc:
                raise ValueError(say("delete-after needs a date like 2027-06-30")) from exc
        self.new_to_study(sha256)
        return self._add("video", id=self._new_number("video"), path=str(path),
                         sha256=sha256, fps=fps, seconds=seconds,
                         camera=camera, factory=factory, worker=worker, consent=consent.strip(),
                         delete_after=delete_after, added=_now())

    def new_to_study(self, sha256):
        old = self._all("SELECT id FROM video WHERE sha256 = ?", sha256)
        if old:
            raise ValueError(say("this video was already added as number {id}", id=old[0]["id"]))

    def _new_number(self, table: str) -> int:
        """One that no exam or model run remembers, also if its video or repeat is deleted."""
        used = [r["n"] or 0 for r in self._all(f"SELECT max(id) AS n FROM {table}")]  # noqa: S608
        for run in self._all("SELECT labels, scores FROM run"):
            used += (json.loads(run["labels"]) if table == "repeat"
                     else json.loads(run["scores"]).get("videos", []))
        return max(used) + 1

    def new_file(self, video: int, sha256: str):
        """The same footage in another file, for example with more faces blurred."""
        with self.lock, self.db:
            self.db.execute("UPDATE video SET sha256 = ? WHERE id = ?", (sha256, video))

    def videos(self) -> list[dict]:
        return self._all("SELECT * FROM video ORDER BY id")

    def video(self, id_) -> dict:
        found = self._all("SELECT * FROM video WHERE id = ?", id_)
        if not found:
            raise KeyError(say("no video {id}", id=id_))
        return found[0]

    def retention(self, today=None):
        """Report deadlines without deleting files. Older installations may have free text."""
        today = today or date.today()
        rows = []
        for v in self.videos():
            added = datetime.fromisoformat(v["added"]).astimezone().date()
            deadline = added + timedelta(days=30)
            try:
                if v["delete_after"]:
                    deadline = min(deadline, date.fromisoformat(v["delete_after"]))
                status = "due" if deadline <= today else "scheduled"
            except ValueError:
                status = "check date"
            rows.append({"video": v["id"], "consent": v["consent"],
                         "deadline": deadline.isoformat(), "status": status})
        return sorted(rows, key=lambda item: item["deadline"])

    def forget(self, consent: str, files=lambda video: ()) -> dict:
        """Delete every row and every file that belongs to one consent number, in the copies too."""
        videos = self._all("SELECT * FROM video WHERE consent = ?", consent)
        n = 0
        for v in videos:
            for f in map(Path, files(v)):
                if f.exists():
                    f.unlink()
                    n += 1
        old = self.copies() if videos else []
        for f in old:
            f.unlink()
        with self.lock, self.db:
            self.db.execute(
                "UPDATE job SET approved_by = NULL WHERE id IN "
                "(SELECT r.job FROM repeat r JOIN video v ON r.video=v.id WHERE v.consent=?)",
                (consent,))
            self.db.execute("DELETE FROM video WHERE consent = ?", (consent,))
        if old:
            self.backup()
        return {"videos": len(videos), "files": n}

    # ---- jobs ----
    def save_job(self, sheet: JobSheet):
        text = json.dumps(sheet.as_dict(), ensure_ascii=False)
        old = self._all("SELECT sheet FROM job WHERE id = ? AND version = ?", sheet.job,
                        sheet.version)
        if old and old[0]["sheet"] != text:
            raise ValueError(say("{job} version {version} exists with other words. Raise the "
                                 "version number, so old and new labels do not mix",
                                 job=sheet.job, version=sheet.version))
        if not old:
            self._add("job", id=sheet.job, version=sheet.version, sheet=text, made=_now())

    def jobs(self) -> list[str]:
        return [r["id"] for r in self._all("SELECT DISTINCT id FROM job ORDER BY id")]

    def job(self, job: str) -> JobSheet:
        r = self._all("SELECT sheet FROM job WHERE id = ? ORDER BY version DESC LIMIT 1", job)
        if not r:
            raise KeyError(say("no job {job}", job=job))
        return parse(json.loads(r[0]["sheet"]))

    def approve_job(self, job: str, who: str):
        with self.lock, self.db:
            self.db.execute("UPDATE job SET approved_by = ? WHERE id = ? AND version = ?",
                            (who.strip() or None, job, self.job(job).version))

    def _changed(self, job: str):
        """Whoever approved the times has not seen this change, so the sheet is a draft again."""
        with self.lock, self.db:
            self.db.execute("UPDATE job SET approved_by = NULL WHERE id = ?", (job,))

    def approved_by(self, job: str) -> str | None:
        return self._all("SELECT approved_by FROM job WHERE id = ? AND version = ?", job,
                         self.job(job).version)[0]["approved_by"]

    def add_practice(self, job: str, entered: dict, who: str) -> int:
        """Rating, allowance and the rest. Older entries stay, so everyone can see what changed."""
        if not who.strip():
            raise ValueError(say("type your initials, so that the sheet says who rated"))
        id_ = self._add("practice", job=job, version=self.job(job).version,
                        entered=json.dumps(entered, ensure_ascii=False), who=who.strip(),
                        made=_now())
        self._changed(job)
        return id_

    def practices(self, job: str) -> list[dict]:
        """For the newest version of the steps. Other steps need other ratings."""
        rows = self._all("SELECT * FROM practice WHERE job = ? AND version = ? ORDER BY id", job,
                         self.job(job).version)
        return [r | {"entered": json.loads(r["entered"])} for r in rows]

    # ---- repeats and edges ----
    def add_repeat(self, video: int, job: str, r: Repeat, *, split="work", who=None, round=1,
                   source="person", reason=None, run=None) -> int:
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
        with self.lock, self.db:
            if source == "person":
                self._free(video, job, round, r)
            id_ = self.db.execute(
                "INSERT INTO repeat (id, video, job, version, kind, reason, split, round, source, "
                "approved, made) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self._new_number("repeat"), video, job, sheet.version, r.kind, reason, split,
                 round, source, int(source == "person"), _now())).lastrowid or 0
            self.db.executemany(
                "INSERT INTO edge (repeat, step, seconds, doubt, source, who, run, made) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(id_, k, float(t), r.doubt.get(k), source, who, run, _now())
                 for k, t in [(0, r.start), *sorted(r.ends.items())]])
        if source == "person":
            self._changed(job)
        return id_

    def _which(self, video, job, split=None, round=1, source=None, approved=None):
        sql, args = "SELECT * FROM repeat WHERE job = ? AND version = ?", [job,
                                                                           self.job(job).version]
        sql += " AND id NOT IN (SELECT original FROM dismissed)"
        for name, value in (("video", video), ("split", split), ("round", round),
                            ("source", source), ("approved", approved)):
            if value is not None:
                sql += f" AND {name} = ?"
                args.append(value)
        return sql, args

    def rows(self, video: int | None, job: str, **which) -> list[dict]:
        """The rows of `repeats`, each with its edges as they are now. Two questions to the
        database, however many repeats there are."""
        sql, args = self._which(video, job, **which)
        rows: dict[int, dict] = {r["id"]: r | {"edges": []} for r in self._all(sql, *args)}
        for e in self._all(
                f"SELECT * FROM edge e WHERE repeat IN (SELECT id FROM ({sql})) "  # noqa: S608
                "AND id = (SELECT max(id) FROM edge WHERE repeat = e.repeat AND step = e.step) "
                "ORDER BY step", *args):
            rows[e["repeat"]]["edges"].append(e)
        return sorted(rows.values(), key=lambda r: r["edges"][0]["seconds"])

    def repeats(self, video: int | None, job: str, split=None, round=1, source=None,
                approved=None) -> list[tuple[int, Repeat]]:
        """[(repeat number, Repeat)] in order of time, for the newest version of the job."""
        return [(r["id"], as_repeat(r)) for r in self.rows(
            video, job, split=split, round=round, source=source, approved=approved)]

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
        if row["approved"]:
            now[old["step"]] = seconds
            self._free(row["video"], row["job"], row["round"],
                       Repeat(now.pop(0), now), but=row["id"])
        self._changed(row["job"])
        return self._add("edge", repeat=old["repeat"], step=old["step"], seconds=float(seconds),
                         doubt=None, source="person", who=who, run=None, made=_now())

    def review(self, repeat: int, *, approved=None, kind=None, reason=None):
        row = self.repeat_row(repeat)
        if approved and not row["approved"]:
            times = {e["step"]: e["seconds"] for e in self.edges(repeat)}
            self._free(row["video"], row["job"], row["round"], Repeat(times.pop(0), times),
                       but=repeat)
        normal = (kind or row["kind"]) == "normal"
        if normal and (kind or approved) and not self.job(row["job"]).required <= {
                e["step"] for e in self.edges(repeat)}:
            raise ValueError(say("a normal repeat has every step. Mark this one odd or unfinished"))
        self._changed(row["job"])
        for name, value in (("approved", approved), ("kind", kind), ("reason", reason)):
            if value is not None:
                with self.lock, self.db:
                    self.db.execute(f"UPDATE repeat SET {name} = ? WHERE id = ?",  # noqa: S608
                                    (value, repeat))

    def remove_repeat(self, repeat: int):
        row = self.repeat_row(repeat)
        for run in self.runs(row["job"]):
            second = row["round"] == 2 and row["split"] == "exam" and row["made"] < run["made"]
            if run["kind"] == "exam" and (repeat in run["labels"] or second):
                raise ValueError(say("this label belongs to an opened exam, so it stays. If the "
                                     "repeat was unusual, mark it odd"))
        self._changed(row["job"])
        with self.lock, self.db:
            self.db.execute("DELETE FROM repeat WHERE id = ?", (repeat,))

    def revise_guess(self, repeat, who, at=None):
        """Dismiss an unapproved prediction or split it into two proposals for review."""
        if not who.strip():
            raise ValueError(say("initials required"))
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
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
                child = self.db.execute(
                    "INSERT INTO repeat (video, job, version, kind, reason, split, round, source, "
                    "approved, made) VALUES (?, ?, ?, ?, ?, 'work', 1, 'model', 0, ?)",
                    (old["video"], old["job"], old["version"], old["kind"],
                     f"Split from repeat {repeat}. Check all edges.", _now())).lastrowid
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

    def clear_guesses(self, video: int, job: str):
        """Drop the guesses that no person touched, before a new model adds its own."""
        with self.lock, self.db:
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

    def runs(self, job: str) -> list[dict]:
        rows = self._all("SELECT * FROM run WHERE job = ? ORDER BY id", job)
        return [r | {"scores": json.loads(r["scores"]), "labels": json.loads(r["labels"])}
                for r in rows]

    def exam_seen_by_a_model(self, job: str) -> list[int]:
        """Exam repeats labelled, or moved, on a video after a model had timed that video.

        Older runs did not write down their videos, so they count for every video. An exam shows
        nobody where the edges are, so it spoils nothing.
        """
        runs = [r for r in self.runs(job) if r["kind"] == "model"]
        rows = self._all(
            "SELECT r.id, r.video, max(e.made) AS made FROM repeat r "
            "JOIN edge e ON e.repeat = r.id WHERE r.job = ? AND r.version = ? "
            "AND r.split = 'exam' AND r.round = 1 "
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
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")      # also against a second Stepclock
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
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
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
        with self.lock, self.db:
            self.db.execute("UPDATE run SET scores = ? WHERE id = ?", (json.dumps(scores), run))

    def retire_exam(self, job: str) -> int:
        """Known exam repeats are no exam any more. They may teach the next model."""
        known = {i for r in self.runs(job) if r["kind"] == "exam" for i in r["labels"]}
        with self.lock, self.db:
            return self.db.executemany(
                "UPDATE repeat SET split = 'learn' WHERE id = ? AND split = 'exam'",
                [(i,) for i in known]).rowcount

    def labelled_twice_before(self, job: str) -> bool:
        """Did two people label an earlier version of this step sheet already?"""
        return bool(self._all("SELECT 1 FROM repeat WHERE job = ? AND version < ? AND round = 2 "
                              "AND split = 'exam'", job, self.job(job).version))

    def noise_floor(self, job: str, videos=None) -> float | None:
        """Median difference in seconds between your first and your second labelling.

        Only the first answers count. Otherwise, moving the second labels onto the first ones
        would make anyone look steady.
        """
        from ..metrics.edges import match
        gaps = []
        for v in self.videos():
            if videos is not None and v["id"] not in videos:
                continue
            one, two = ([self._at_first(id_, r) for id_, r in
                         self.repeats(v["id"], job, round=n, source="person")] for n in (1, 2))
            for i, j in match(two, one):
                a, b = ({0: r.start, **r.ends} for r in (one[j], two[i]))
                gaps += [abs(a[k] - b[k]) for k in a.keys() & b.keys()]
        return float(np.median(gaps)) if gaps else None

    def _at_first(self, id_: int, r: Repeat) -> Repeat:
        times = {e["step"]: self.history(id_, e["step"])[0]["seconds"] for e in self.edges(id_)}
        return Repeat(times.pop(0), times, r.kind)
