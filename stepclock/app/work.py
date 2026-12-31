"""What the program does with your data folder. The command line and the web page both use this."""
import functools
import json
import os
import re
import shutil
import subprocess
import threading
from collections import Counter
from contextlib import suppress
from datetime import date, datetime, timedelta
from pathlib import Path, PureWindowsPath
from uuid import uuid4

import numpy as np

from .. import HZ, __version__
from .. import exam as exams
from ..ask import settle
from ..features import weights as model_files
from ..features.extract import encoder, extract_video
from ..ingest import blur
from ..ingest.cut import make_proxy, only_pictures
from ..ingest.probe import frame_times, holes, probe
from ..practice import Practice
from ..practice import parse as parse_practice
from ..repeats import Repeat, to_path
from ..steps.dtw import Warp
from ..steps.familiar import Familiar, another_job
from ..steps.model import StepModel
from ..steps.period import period
from ..words import Listed, Said, day, say, tell, why
from .db import Store

SHORT = .1              # seconds. A shorter step is a double key press more often than work
SAMPLE = 20             # found repeats that a person checks before the rest may pass unseen
KINDS = (".mp4", ".mov", ".m4v", ".mkv", ".avi")
DETECTOR = "weights/yunet.onnx"
# Stands in the study as the reason of a guess, in English. The page translates it.
UNLIKE = "Does not look like your labelled repeats"
BUSY = ("arriving", "blurring")         # states of a file that nobody can use yet
FAR = timedelta(days=731)               # a deletion date after that looks like a typing error
METHODS = {"matching": say("matching"), "step model": say("step model"),
           "plain average": say("plain average"), "an unknown method": say("an unknown method")}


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


def _alone(f):
    """Learning and the exam. Two at once would mix their guesses, or open one exam twice."""
    @functools.wraps(f)
    def one(self, *args, **kwargs):
        if not self.long.acquire(blocking=False):
            raise ValueError(say("learning or an exam is running already. Wait until it is done"))
        try:
            return f(self, *args, **kwargs)
        finally:
            self.long.release()
    return one


class Work:
    def __init__(self, root="data", encoder="vitl", weights=None, dev="cpu", batch=8):
        self.root = Path(root).resolve()
        self.proxy, self.feat, self.runs = (self.root / d for d in ("proxy", "feat", "runs"))
        self.raw, self.incoming = self.root / "raw", self.root / "incoming"
        self.approved = self.root / "approved"
        for d in (self.proxy, self.feat, self.runs, self.raw, self.incoming):
            d.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.root / "labels" / "stepclock.sqlite")
        self.encoder, self.weights, self.dev, self.batch = encoder, weights, dev, batch
        self.net, self.busy, self.naming = None, threading.Lock(), threading.Lock()
        self.long = threading.Lock()                        # held by learning and by an exam
        self.errors: dict[int, str] = {}
        self.getting = {what: {"state": "idle", "done": 0, "total": 0, "tell": ""}
                        for what in ("weights", "detector", "copies")}
        self.arriving: dict[str, tuple[str, str]] = {}      # file name: (state, what to say)
        self.announced: dict[str, int] = {}                 # file name: bytes that will come
        self.far: dict[str, list[int]] = {}                 # file name: [pictures done, all]

    # ---- files ----
    def raw_path(self, path) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise ValueError(say("the video must lie inside the data folder"))
        if not full.is_file():
            raise ValueError(say("no file {path} in the data folder", path=path))
        return full

    def proxy_file(self, video: int) -> Path:
        return self.proxy / f"v{video:04d}.mp4"

    def feature_file(self, video: int) -> Path:
        return self.feat / f"v{video:04d}.{self.encoder}.npy"

    def made_from(self, v: dict) -> list[Path]:
        """Features, and what was made to look for a good job."""
        scout = self.root / "scout"
        return [*self.feat.glob(f"v{v['id']:04d}.*"), scout / f"{Path(v['path']).stem}.jpg",
                *scout.glob(f"{v['sha256'][:24]}*")]

    def files_of(self, v: dict) -> list[Path]:
        """Everything in the data folder that came from one video, or that learned from it."""
        window = self.root / "window"           # what the browser of the window kept for itself
        jobs = [j for j in self.store.jobs(hidden=True) if self.store.rows(v["id"], j, round=None)]
        return [self.root / v["path"], self.proxy_file(v["id"]), *self.made_from(v),
                *(f for j in jobs for f in self.approved.glob(f"{j}.v*")),
                *(f for f in window.rglob("*") if f.is_file() and "Cache" in str(f.parent)),
                *(f for f in self.runs.glob("*.pt") if self._learned_from(f, v["consent"]))]

    @staticmethod
    def _learned_from(model: Path, consent: str) -> bool:
        try:
            return consent in StepModel.load(model).trained_on
        except Exception:           # nobody can say who is in a broken file, so it goes too
            return True

    def go_on(self):
        """Closing the program stops the work on the features. The next start goes on with it."""
        for v in self.store.videos():
            if "gaps" not in v["facts"] and self.proxy_file(v["id"]).exists():
                with suppress(ValueError):      # the features say what is wrong with the file
                    self.store.found(v["id"], gaps=holes(frame_times(self.proxy_file(v["id"]))))
            if v["id"] not in self.errors and not self.feature_file(v["id"]).exists():
                self.try_features(v["id"])

    def try_features(self, video: int):
        self.errors.pop(video, None)
        try:
            self.make_features(video)
        except Exception as e:                  # shown on the page, next to the video
            self.errors[video] = why(e)

    def computer(self) -> list[tuple[str, bool, str]]:
        from ..features.bench import doctor
        rows = [r for r in doctor(self.weights or model_files.find(self.encoder)
                                 if self.encoder != "tiny" else "", self.root)
                if r[0] != "weights" or self.encoder != "tiny"]     # tiny has nothing to load
        try:
            blur.detector(DETECTOR)
            rows.append((say("face detector"), True, say("ready")))
        except ValueError as e:
            rows.append((say("face detector"), False, why(e)))
        rows.append((say("study file"), self.store.healthy(), say("whole") if self.store.healthy()
                     else say("damaged. Close the program and put a copy from labels/backup in "
                              "its place")))
        from .again import old_copies
        old = len(old_copies(self))
        return [*rows, (say("blurred copies"), not old,
                        say("{n} came from an older version, which missed more faces. Do not "
                            "share them", n=old) if old else say("made by this version"))]

    def order(self, what: str):
        """Mark a download as begun. Two at the same time would write into one file."""
        if self.getting[what]["state"] == "working":
            raise ValueError(say("this download is running already"))
        self.getting[what] = {"state": "working", "done": 0, "total": 0, "tell": ""}

    def get(self, what: str):
        row = self.getting[what]
        try:
            if what == "weights":
                self.weights = model_files.get(
                    self.encoder, lambda done, total: row.update(done=done, total=total or 0))
            elif what == "copies":
                from .again import all_again
                all_again(self, lambda done, total: row.update(done=done, total=total))
            else:
                blur.fetch_detector(DETECTOR)
            row["state"] = "ready"
            if what == "weights":
                self.errors.clear()             # the videos that had to wait for the model
                self.go_on()
        except Exception as e:                  # shown on the page
            row.update(state="failed", tell=why(e))

    # ---- from anywhere on this computer into the data folder ----
    def expect(self, name: str, hide=True, size=0) -> str:
        """Check everything before the first byte arrives. Returns the name it will get."""
        given = Path(PureWindowsPath(name).name)        # without any folder, in either spelling
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", given.stem).strip("._")
        if given.suffix.lower() not in KINDS:
            raise ValueError(say("choose a video file: {kinds}", kinds=", ".join(KINDS)))
        if not re.search(r"[A-Za-z0-9]", stem):     # a name in Nepali or Chinese letters
            stem = f"video-{datetime.now():%Y-%m-%d-%H%M%S}"
        end = ".blurred.mp4" if hide else given.suffix.lower()
        target, n = stem + end, 1
        while (self.raw / target).exists() or self.arriving.get(target, ("",))[0] in BUSY:
            if self.origins().get(target, {}).get("name", target.removesuffix(end)
                                                  + given.suffix) == given.name:
                raise ValueError(say("{target} is in the data folder already", target=target))
            n += 1                      # "Line 1.mp4" and "Line_1.mp4" are two videos
            target = f"{stem}-{n}{end}"
        if hide:
            blur.detector(DETECTOR)
        # The copy and its blurred version are there together for a while.
        # What the others announced is not on the disk yet, or only a part of it.
        if shutil.disk_usage(self.root).free < 2 * (size + sum(self.announced.values())) + 1e9:
            raise ValueError(say("there is not enough free space on this disk"))
        self.arriving[target], self.announced[target] = ("arriving", say("copying")), size
        self._origin(target, {"name": given.name, "whole": False})
        return target

    def origins(self) -> dict[str, dict]:
        """What each copy in the folder was called before, and whether it arrived whole."""
        try:
            return json.loads((self.root / "arrivals.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _origin(self, target: str, what: dict | None):
        with self.naming:
            all_ = self.origins()
            all_.pop(target, None)
            if what:
                all_[target] = what
            part = self.new_copy()
            part.write_text(json.dumps(all_, ensure_ascii=False), encoding="utf-8")
            os.replace(part, self.root / "arrivals.json")

    def give_up(self, target: str):
        """It will not come. The name and the space are free for the next try."""
        self.arriving.pop(target, None)
        self.announced.pop(target, None)
        self._origin(target, None)

    def bring_in(self, temporary: Path, target: str, hide=True):
        """Blur the copy, or only take out the sound and everything that the file says about the
        phone and the place. The copy that came in is deleted in every case."""
        self.arriving[target] = ("blurring", say("copying"))
        blurred = self.new_copy()       # half a video must never have a good name
        try:
            if hide:
                p = probe(temporary)
                self.far[target] = [0, max(1, round(p.seconds * p.fps))]
                pictures, faces = blur.blur_video(temporary, blurred, DETECTOR,
                                                  tell=functools.partial(self._far, target))
                os.replace(blurred, self.raw / target)
                self.arriving[target] = ("ready", say("faces in {faces} of {pictures} pictures",
                                                      faces=faces, pictures=pictures))
            else:
                probe(temporary)
                only_pictures(temporary, blurred, Path(target).suffix)
                os.replace(blurred, self.raw / target)
                self.arriving[target] = ("ready", say("not blurred"))
        except Exception as e:                  # shown on the page, next to the file
            self.arriving[target] = ("failed", why(e))
            self._origin(target, None)
        else:
            self._origin(target, self.origins().get(target, {"name": target}) | {"whole": True})
        finally:
            self.far.pop(target, None)
            self.announced.pop(target, None)
            temporary.unlink(missing_ok=True)
            blurred.unlink(missing_ok=True)

    def _far(self, target: str, pictures: int):
        self.far[target][0] = min(pictures, self.far[target][1])

    def discard(self, name: str):
        """A copy that never went into the study."""
        row = next((r for r in self.waiting() if r["name"] == name), None)
        if not row or row["state"] in BUSY:
            raise KeyError(say("no file {name}", name=name))
        try:
            (self.raw / name).unlink(missing_ok=True)
        except PermissionError as e:
            raise ValueError(say("{name} is open somewhere, perhaps in the player. Close it and "
                                 "try again", name=name)) from e
        self.arriving.pop(name, None)
        self._origin(name, None)

    def new_copy(self) -> Path:
        return self.incoming / f"{uuid4().hex}.part"

    def clear_incoming(self):
        """A crash can leave a copy that still shows faces. It must not stay."""
        for f in self.incoming.glob("*.part"):
            with suppress(PermissionError):     # Windows: another Stepclock is writing it now
                f.unlink(missing_ok=True)
        for target, o in self.origins().items():
            if not o["whole"]:
                self.arriving[target] = ("failed", say(
                    "The program was closed while {name} arrived. Bring it in again",
                    name=o["name"]))
                self._origin(target, None)

    def waiting(self) -> list[dict]:
        """Files that are here but do not belong to the study yet."""
        known = {v["path"] for v in self.store.videos()}
        here = {f.name for f in self.raw.iterdir() if f.suffix.lower() in KINDS}
        rows = []
        for name in sorted(here | self.arriving.keys()):
            state, tell = self.arriving.get(name, ("ready", ""))
            if f"raw/{name}" not in known and (name in here or state != "ready"):
                done, total = self.far.get(name, (0, 0))
                rows.append({"name": name, "state": state, "tell": tell, "path": f"raw/{name}",
                             "done": done, "total": total})
        return rows

    # ---- from a file to features ----
    def doubts(self, path, *, worker="", delete_after=None, **_) -> list[tuple[str, Said]]:
        """What a person has to look at before this video goes in. See ask.py."""
        full, out = self.raw_path(path), []
        p = probe(full)
        if not blur.made_by(full):
            out.append(("faces", say("Stepclock did not blur this copy, so faces may show. Add it "
                                     "all the same?")))
        name = str(worker).strip()
        if name and (not re.search(r"\d", name) or len(re.findall(r"[^\W\d_]{2,}", name)) > 1):
            out.append(("name", say("\"{name}\" looks like a name. A code such as W07 protects the "
                                    "worker. Keep it all the same?", name=name)))
        with suppress(ValueError):
            if delete_after and date.fromisoformat(delete_after) > date.today() + FAR:
                out.append(("far", say("The deletion date {day} is more than two years away. Is "
                                       "that right?", day=delete_after)))
        if p.fps < 20:
            out.append(("rate", say("This video has {fps:.0f} pictures a second. An edge cannot be "
                                    "found better than {off:.2f} seconds. 25 or more are better. "
                                    "Add it all the same?", fps=p.fps, off=1 / max(p.fps, 1))))
        if min(p.width, p.height) < 480:
            out.append(("small", say("This picture is small, {width} by {height} points. Hands are "
                                     "hard to see. 720 lines or more are better. Add it all the "
                                     "same?", width=p.width, height=p.height)))
        return out

    def add(self, path, *, consent, camera, factory, worker, delete_after=None, facts=None) -> int:
        """The copy comes first. If that fails, nothing is in the study, and one can try again."""
        full = self.raw_path(path)
        p = probe(full)
        self.store.new_to_study(p.sha256)
        copy = self.proxy / f"{uuid4().hex}.mp4"
        try:
            self.viewing_copy(full, copy)
            facts = {**(facts or {}), "width": p.width, "height": p.height,
                     "gaps": holes(frame_times(copy)), "blur": blur.made_by(full)}
            called = self.origins().get(full.name, {}).get("name")
            if called and called != full.name:
                facts["called"] = called
            id_ = self.store.add_video(
                path=full.relative_to(self.root).as_posix(), sha256=p.sha256, fps=p.fps,
                seconds=p.seconds, camera=camera, factory=factory, worker=worker,
                consent=consent, delete_after=delete_after, facts=facts)
            os.replace(copy, self.proxy_file(id_))
        finally:
            copy.unlink(missing_ok=True)
        return id_

    @staticmethod
    def viewing_copy(source: Path, copy: Path):
        try:
            make_proxy(source, copy)
        except subprocess.CalledProcessError as e:
            raise ValueError(say("ffmpeg could not make the viewing copy of {name}. Is there "
                                 "enough free space?", name=source.name)) from e
        there, all_ = len(frame_times(copy)), len(frame_times(source))
        # Where pictures are missing, the last good one would stand still, and that gets timed.
        if there < .99 * all_:
            raise ValueError(say("{n} of {all} pictures of {name} are damaged. Copy the "
                                 "video again", n=all_ - there, all=all_, name=source.name))

    def held(self, consent: str) -> str:
        """What a worker may ask for: everything here that came from this consent number."""
        videos = [v for v in self.store.videos() if v["consent"] == consent]
        if not videos:
            return say("The study holds nothing under {consent}.", consent=consent)
        out = [f"Stepclock, {date.today()}. Consent number {consent}", ""]
        for v in videos:
            repeats = self.store.numbers_of(v["id"])
            jobs = Counter(r["job"] for r in repeats)
            out += [f"Video {v['id']}: {v['path']}, {(v['seconds'] or 0) / 60:.1f} minutes, "
                    f"added {day(v['added'])}, worker code {v['worker']}, factory {v['factory']}",
                    f"  agreed deletion date: {v['delete_after'] or 'none'}",
                    *(f"  {n} repeats of the job {job}, with the times of their steps"
                      for job, n in sorted(jobs.items())),
                    *(f"  file: {f.relative_to(self.root).as_posix()}" for f in self.files_of(v)
                      if f.exists() and "window" not in f.parts)]
        out += ["", "The labels are also in the copies in labels/backup. Deleting reaches them.",
                "Each sheet gives times for the job and names nobody."]
        return "\n".join(out)

    def delete(self, video: int, who: str) -> dict:
        """One video with its files, labels and times. The rest of the consent number stays."""
        v = self.store.video(video)
        self.errors.pop(video, None)
        return self.store.forget(v["consent"], self.files_of, who, video)

    def make_features(self, video: int, tell=lambda text: None) -> Path:
        out = self.feature_file(video)
        if out.exists():
            return out
        with self.busy:                         # one video at a time on one GPU
            self.net = self.net or encoder(self.encoder, self.weights, self.dev)
            path = self.root / self.store.video(video)["path"]
            return extract_video(self.net, self.encoder, path, self.feat, self.batch, tell,
                                 stem=f"v{video:04d}")

    def state(self, video: int) -> str:
        if video in self.errors:
            return "failed"
        return "ready" if self.feature_file(video).exists() else "working"

    def x(self, video: int) -> np.ndarray:
        f = self.feature_file(video)
        if not f.exists():
            raise ValueError(say("video {video} has no {encoder} features yet. Run `stepclock "
                                 "features` first", video=video, encoder=self.encoder))
        return np.load(f).astype(np.float32)

    # ---- learning, guessing, the exam ----
    def _labelled(self, job, *splits, approved=1):
        """{video: repeats} of these splits, first labelling only."""
        out = {}
        for v in self.store.videos():
            rs = [r for s in splits
                  for _, r in self.store.repeats(v["id"], job, split=s, approved=approved)]
            if rs:
                out[v["id"]] = sorted(rs, key=lambda r: r.start)
        return out

    def at_work(self) -> bool:
        """Would closing the program now lose something?"""
        return (self.long.locked() or self.busy.locked()
                or any(g["state"] == "working" for g in self.getting.values())
                or any(state in BUSY for state, _ in self.arriving.values()))

    def _exam_of(self, job: str) -> dict | None:
        """The scores of the last exam of this very step sheet."""
        version = self.store.job(job).version
        return next((r["scores"] for r in reversed(self.store.runs(job))
                     if r["kind"] == "exam" and r["scores"] and r["version"] == version), None)

    def shown_in(self, job: str) -> list[dict]:
        """Every video, and whether it probably shows this job. A person's word comes first."""
        said = self.store.shows(job)
        mine, others = set[int](), set[int]()
        for j in self.store.jobs(hidden=True):
            (mine if j == job else others).update(self.store.labelled(j))
        return [{"id": v["id"], "path": v["path"], "worker": v["worker"], "yes": said.get(
            v["id"], v["id"] in mine or v["id"] not in others)} for v in self.store.videos()]

    @_alone
    def learn(self, job: str, method=None, rounds=300, videos=None) -> dict:
        """Train on every approved repeat outside the exam, then time the rest of the videos.

        method: if left out, the one that the exam tested. Another one has an unknown error.
        videos: the ones that show this job. Stepclock remembers them for the next time.
        """
        sheet = self.store.job(job)
        usual = "step model" if len(sheet.steps) > 1 else "matching"
        method = method or (self._exam_of(job) or {}).get("method", usual)
        learn, tune = self._labelled(job, "learn", "work"), self._labelled(job, "tune")
        if not learn:
            raise ValueError(say("label some repeats first, with the split 'learn'"))
        if method == "matching":
            model = Warp.train([(self.x(v), rs) for v, rs in learn.items()])
        else:
            def paths(part):
                return [(x, to_path(rs, len(x))) for v, rs in part.items() for x in [self.x(v)]]
            model = StepModel.train(paths(learn), len(sheet.steps), sheet.required, paths(tune),
                                    rounds, dev=self.dev)
        ids = [i for s in ("learn", "work", "tune")
               for i, _ in self.store.repeats(None, job, split=s, approved=1)]
        if videos is not None:
            self.store.set_shows(job, videos)
        timed = [v["id"] for v in self.shown_in(job)
                 if v["yes"] and self.feature_file(v["id"]).exists()]
        run = self.store.add_run(job, "model", {"method": method, "videos": timed,
                                             "encoder": self.encoder}, ids,
                                 git_commit())
        if isinstance(model, StepModel):
            file = self.runs / f"{job}.run{run:04d}.pt"
            model.save(file, self.sources(learn | tune))
            self.store.name_file(run, file.name)
        found, unlike, elsewhere = 0, 0, []
        familiar = Familiar([(self.x(v), rs) for v, rs in learn.items()])
        for v in timed:
            self.store.clear_guesses(v, job)
            mine = [r for _, r in self.store.repeats(v, job)]
            x = self.x(v)
            candidates = (model.review(x) if isinstance(model, StepModel)
                          else [(r, None) for r in model.repeats(x)])
            candidates = [(r, missing) for r, missing in candidates if not self._touches(r, mine)]
            strange = [familiar.strange(x, r) for r, _ in candidates]
            if not mine and another_job(strange):       # a person's label says that it is there
                elsewhere.append(v)
                continue
            for (r, missing), odd in zip(candidates, strange):
                unlike += odd
                self.store.add_repeat(v, job, r, source="model", run=run, asks=missing,
                                      reason=UNLIKE if odd else None)
                found += 1
        return {"run": run, "method": method, "learned_from": len(ids), "repeats_found": found,
                "unlike": unlike, "not_this_job": elsewhere}

    @staticmethod
    def _touches(r: Repeat, mine) -> bool:
        """Is this stretch labelled already? A guess never covers what a person did."""
        return any(min(r.end, m.end) - max(r.start, m.start) > .3 * (r.end - r.start) for m in mine)

    def sources(self, videos) -> list[str]:
        return sorted({self.store.video(v)["consent"] for v in videos})

    def ready(self, job: str) -> dict:
        from ..ready import ready
        return ready(self, job)

    @_alone
    def exam(self, job: str, rounds=300, allow_seen=False, anyway=False, language="en") -> str:
        """The one-time exam. anyway: open it although something of the plan is missing.

        The file that stays is always in English, so that anybody can read the record."""
        sheet = self.store.job(job)
        late = self.store.exam_seen_by_a_model(job)
        if late and not allow_seen:
            raise ValueError(say("{n} exam repeats were labelled or moved after a model ran. Such "
                                 "labels are not blind. Label new ones, or allow it and say so",
                                 n=len(late)))
        parts = {s: self._labelled(job, s) for s in ("learn", "tune", "exam")}
        if not parts["exam"]:
            raise ValueError(say("there are no exam repeats yet"))
        lacking = [say("{name}: {tell}", name=r["name"], tell=r["tell"])
                   for r in self.ready(job)["rows"]
                   if not r["ok"] and not (allow_seen and "a model timed" in r["name"])]
        if lacking and not anyway:
            raise ValueError(say("the exam stays closed, because it opens only once. {missing}",
                                 missing=Listed(lacking, ". ")))
        videos = [{"x": self.x(v)} | {s: p.get(v, []) for s, p in parts.items()}
                  for v in sorted(set().union(*parts.values()))]
        read = [i for i, _ in self.store.repeats(None, job, split="exam", approved=1)]
        again = any(self.store.unfinished(r) for r in self.store.runs(job))
        opened: list[int] = []
        result = exams.run(videos, sheet, rounds, self.dev,
                           before_exam=lambda: opened.append(self.store.open_exam(job, read)))
        notes = [say("Features: {encoder}. Code: {code}.", encoder=self.encoder,
                     code=git_commit() or __version__)]
        if self.encoder == "tiny":
            notes.append(say("`tiny` is a stand-in without learning. This tests the program, not "
                             "the idea."))
        if lacking:
            notes.append(say("**Opened although this was missing:** {missing}.",
                             missing=Listed(lacking, ". ")))
        if late:
            notes.append(say("**{n} exam labels were made or moved after a model had run.**",
                             n=len(late)))
        if again:
            notes.append(say("An earlier try stopped before it had a result. Nobody saw anything "
                             "of it."))

        def text(language):
            return "\n".join([exams.report(result, sheet, self.store.noise_floor(job), language),
                              *tell(notes, language), ""])
        s = result["exam"][result["chosen"]]
        self.store.finish_exam(opened[0], {
            "method": result["chosen"], "verdict": result["verdict"], "encoder": self.encoder,
            **{k: v for k, v in s.items() if k != "edges"}})
        (self.runs / f"{job}.exam{opened[0]:04d}.md").write_text(text("en"), encoding="utf-8")
        return text(language)

    def exam_report(self, job: str) -> str | None:
        """The report of the last exam of this step sheet, as it was written on that day."""
        version = self.store.job(job).version
        for r in reversed(self.store.runs(job)):
            file = self.runs / f"{job}.exam{r['id']:04d}.md"
            if r["kind"] == "exam" and r["version"] == version and file.exists():
                return file.read_text(encoding="utf-8")
        return None

    # ---- the sheet for the engineer ----
    def practice(self, job: str) -> Practice:
        """The newest rating and allowance, or placeholders that name nobody."""
        rows = self.store.practices(job)
        if not rows:
            return Practice()
        return parse_practice(rows[-1]["entered"], self.store.job(job)).by(rows[-1]["who"],
                                                                         rows[-1]["made"])

    # ---- help with labelling ----
    def doubts_about(self, video: int, job: str, r: Repeat) -> list[tuple[str, Said]]:
        """What looks like a slip of the finger in a repeat that a person marked."""
        out = []
        for k, t in r.step_times().items():
            if 0 < t < SHORT:
                out.append(("short", say("Step {step} has only {t:.3f} seconds, which is often a "
                                         "double key press. Save it all the same?", step=k,
                                         t=float(t))))
                break
        for other in self.store.jobs():
            if other != job and any(
                    min(r.end, o.end) - max(r.start, o.start) > .5 * (r.end - r.start)
                    for _, o in self.store.repeats(video, other, approved=1)):
                out.append(("other job", say(
                    "These seconds are labelled for the job {job} already. The same work would "
                    "count twice. Save it all the same?", job=other)))
                break
        return out

    def likely(self, video: int, job: str, after: float) -> float | None:
        """Where the next repeat may start: by the labelled ones, or by the rhythm of the work.

        Exam labels teach nothing here, and a video with exam labels gets no help, because the
        person has to find those repeats alone.
        """
        if self.store.repeats(video, job, split="exam", round=None):
            raise ValueError(say("this video has labels for the exam, so you search its repeats "
                                 "without help"))
        x = self.x(video)
        labels = {v: rs[:3] for v, rs in self._labelled(job, "learn", "tune", "work").items()
                  if any(r.kind == "normal" for r in rs[:3])}
        if labels:
            runs = [(self.x(v), rs) for v, rs in list(labels.items())[:3]]
            return next((r.start for r in Warp.train(runs).repeats(x) if r.start > after + .5),
                        None)
        every = period(x)
        return after + every if every and after + every < len(x) / HZ else None

    def accept_rest(self, video: int, job: str, who: str, sure=()) -> dict:
        """The guesses that nothing speaks against, once a person has checked enough others."""
        if not who.strip():
            raise ValueError(say("type your initials first, so later you know who decided"))
        rows = self.store.rows(video, job, source="model")
        waiting = [r for r in rows if not r["approved"]]
        plain = [r["id"] for r in waiting if r["kind"] == "normal" and not r["asks"]
                 and not r["reason"]]
        unseen = {i for n in self.store.notes("sample", job) for i in n["new"]["repeats"]}
        seen = [r for r in rows if r["approved"] and r["id"] not in unseen]
        wrong = [r for r in seen if r["kind"] != "normal"
                 or any(e["source"] == "person" for e in r["edges"])]
        need = min(SAMPLE, len(plain))
        if not plain:
            raise ValueError(say("nothing is left that can be accepted unseen. Look at the rest"))
        if len(seen) < need:
            raise ValueError(say("check {need} repeats first, drawn by chance. {have} are checked",
                                 need=need, have=len(seen)))
        settle([("unseen", say("You checked {n}, and {wrong} of them needed a correction. Accept "
                               "{more} more that nobody looked at? The sheet will say so.",
                               n=len(seen), wrong=len(wrong), more=len(plain)))], sure)
        return {"accepted": self.store.accept_unseen(plain, who, len(seen), len(wrong)),
                "left": len(waiting) - len(plain)}

    def rate(self, job: str, entered: dict, who: str) -> Practice:
        checked = parse_practice(entered, self.store.job(job), everything=True)
        self.store.add_practice(job, checked.as_dict(), who)
        return self.practice(job)

    def approve(self, job: str, who: str, sure=()) -> dict:
        """A standard time without a rating is only an average, so nobody can approve one."""
        if not who.strip():
            raise ValueError(say("type your initials first, so later you know who decided"))
        if not self.store.practices(job):
            raise ValueError(say("enter the rating and the allowance first. They are part of what "
                                 "you approve"))
        if not any(r.kind == "normal" for _, r in self.store.repeats(None, job, approved=1)):
            raise ValueError(say("there is no normal repeat yet, so there is no time to approve"))
        if waiting := len(self.store.repeats(None, job, approved=0)):
            settle([("waiting", say("{n} repeats that the program found were not checked, and they "
                                    "are not in the times. Approve all the same?", n=waiting))],
                   sure)
        s = self.summary(job)
        made = self.store.approve_job(job, who, {
            "normal": s["normal"], "excluded": s["excluded"], "waiting": waiting,
            "standard": s["total"]["standard"], "range": s["total"]["range"],
            "steps": [{k: x[k] for k in ("id", "name", "n", "mean", "rating", "allowance",
                                         "standard")} for x in s["steps"]]})
        self.approved.mkdir(exist_ok=True)      # the sheet as it was, for the day it changes
        file = self.approved_file(made, "xlsx")
        self.workbook(job).save(file)
        file.with_suffix(".pdf").write_bytes(self.pdf(job))
        return made

    def approved_file(self, approval: dict, kind: str) -> Path:
        return self.approved / (f"{approval['job']}.v{approval['version']}."
                                f"{approval['id']:04d}.{kind}")

    def _report(self, job: str):
        rows = [(id_, r, v["worker"].strip().casefold()) for v in self.store.videos()
                for id_, r in self.store.repeats(v["id"], job, approved=1)]
        exam = self._exam_of(job)
        model = next((r for r in reversed(self.store.runs(job)) if r["kind"] == "model"), None)
        return (self.store.job(job), rows, {
            "exam": exam, "noise": self.store.noise_floor(job),
            "run": model and say("run {id}, {method}, code {code}", id=model["id"],
                                 method=METHODS.get(model["scores"]["method"],
                                                    model["scores"]["method"]),
                                 code=model["git"]),
            "encoder": self.encoder, "practice": self.practice(job),
            "errors": self.errors_of(job, exam),
            "waiting": len(self.store.repeats(None, job, approved=0)),
            "remarks": {r["id"]: r["note"] or r["reason"]
                        for r in self.store.rows(None, job, approved=1)
                        if r["note"] or r["reason"]},
            "samples": [n["new"] for n in self.store.notes("sample", job)
                        if n["new"]["version"] == self.store.job(job).version],
        }, self._signed(job))

    def _signed(self, job: str) -> Said | None:
        """Who approved it and when, by the clock of this computer."""
        now = self.store.approval(job)
        if not now:
            return None
        if not now["made"]:
            return say("{who}, on a day that was not recorded", who=now["who"])
        return say("{who} on {day}", who=now["who"], day=day(now["made"], minutes=True))

    def errors_of(self, job: str, exam: dict | None) -> dict:
        """What the exam says about the times of these repeats, and why it may say nothing.

        offs: found minus true time of each step, for each repeat of the exam.
        share: for each step, the part of the times with an edge that the program placed.
        why: set if the program placed edges and no exam tested that program.
        """
        runs = {r["id"]: r["scores"] for r in self.store.runs(job)}
        counted, placed, used = Counter[int](), Counter[int](), set()
        for edges in (r["edges"] for r in self.store.rows(None, job, approved=1)
                      if r["kind"] == "normal"):
            for a, b in zip(edges, edges[1:]):
                by_program = [e for e in (a, b) if e["source"] == "model"]
                counted[b["step"]] += 1
                placed[b["step"]] += bool(by_program)
                used |= {(s.get("method", "an unknown method"), s.get("encoder", "unknown"))
                         for s in (runs.get(e["run"], {}) for e in by_program)}
        share = {k: placed[k] / n for k, n in counted.items()}
        offs, reason = None, None
        if used and not exam:
            reason = say("no exam of this step sheet yet")
        elif exam and used - {(exam["method"], exam["encoder"])}:
            def named(method, encoder):
                return say("{method} with {encoder}", method=METHODS.get(method, method),
                           encoder=encoder)
            reason = say("the exam tested {this}, the times come from {others}",
                         this=named(exam["method"], exam["encoder"]),
                         others=Listed([named(*u) for u in sorted(used)], say(" and ")))
        elif exam and exam.get("step_offs"):
            offs = [{int(k): v for k, v in o.items()} for o in exam["step_offs"]]
        elif used:
            reason = say("the exam comes from an older version of Stepclock, or it found no whole "
                         "repeat")
        return {"offs": offs, "share": share, "why": reason}

    def summary(self, job: str):
        from .export import step_statistics, whole_repeat
        sheet, rows, method, who = self._report(job)
        errors, practice = method["errors"], method["practice"]
        normal = [r for _, r, _ in rows if r.kind == "normal"]
        filmed = [who for _, r, who in rows if r.kind == "normal"]
        return {"approved_by": who, "normal": len(normal), "excluded": len(rows) - len(normal),
                "error_unknown": errors["why"],
                "practice": {"who": practice.who, "made": practice.made, "said": practice.said},
                "people": len(set(filmed)),
                "total": whole_repeat(sheet, normal, errors, practice, filmed),
                "steps": step_statistics(sheet, normal, errors, practice, filmed)}

    def workbook(self, job: str, language="en"):
        from .export import workbook
        sheet, rows, method, who = self._report(job)
        return workbook(sheet, rows, method, who, language)

    def pdf(self, job: str, language="en") -> bytes:
        from .pdf import report
        sheet, rows, method, who = self._report(job)
        return report(sheet, rows, method, who, language)
