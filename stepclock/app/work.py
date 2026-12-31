"""What the program does with your data folder. The command line and the web page both use this."""
import functools
import os
import re
import shutil
import subprocess
import threading
from collections import Counter
from contextlib import suppress
from pathlib import Path, PureWindowsPath
from uuid import uuid4

import numpy as np

from .. import __version__
from .. import exam as exams
from ..features import weights as model_files
from ..features.extract import encoder, extract_video
from ..ingest import blur
from ..ingest.cut import make_proxy
from ..ingest.probe import frame_times, probe
from ..practice import Practice
from ..practice import parse as parse_practice
from ..repeats import Repeat, to_path
from ..steps.dtw import Warp
from ..steps.model import StepModel
from .db import Store

KINDS = (".mp4", ".mov", ".m4v", ".mkv", ".avi")
DETECTOR = "weights/yunet.onnx"


def git_commit() -> str | None:
    """Which code made this result? '+' means that there were changes not committed yet."""
    here = Path(__file__).parent

    def git(*args):
        return subprocess.run(["git", *args], cwd=here, capture_output=True, text=True,
                              check=True).stdout.strip()
    try:
        return git("rev-parse", "--short", "HEAD") + ("+" if git("status", "--porcelain") else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def _alone(f):
    """Learning and the exam. Two at once would mix their guesses, or open one exam twice."""
    @functools.wraps(f)
    def one(self, *args, **kwargs):
        if not self.long.acquire(blocking=False):
            raise ValueError("learning or an exam is running already. Wait until it is done")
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
        for d in (self.proxy, self.feat, self.runs, self.raw, self.incoming):
            d.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.root / "labels" / "stepclock.sqlite")
        self.encoder, self.weights, self.dev, self.batch = encoder, weights, dev, batch
        self.net, self.busy = None, threading.Lock()
        self.long = threading.Lock()                        # held by learning and by an exam
        self.errors: dict[int, str] = {}
        self.getting = {what: {"state": "idle", "done": 0, "total": 0, "tell": ""}
                        for what in ("weights", "detector", "copies")}
        self.arriving: dict[str, tuple[str, str]] = {}      # file name: (state, what to say)

    # ---- files ----
    def raw_path(self, path) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise ValueError("the video must lie inside the data folder")
        if not full.is_file():
            raise ValueError(f"no file {path} in the data folder")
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
        return [self.root / v["path"], self.proxy_file(v["id"]), *self.made_from(v),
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
            if v["id"] not in self.errors and not self.feature_file(v["id"]).exists():
                self.try_features(v["id"])

    def try_features(self, video: int):
        self.errors.pop(video, None)
        try:
            self.make_features(video)
        except Exception as e:                  # shown on the page, next to the video
            self.errors[video] = str(e) or type(e).__name__

    def computer(self) -> list[tuple[str, bool, str]]:
        from ..features.bench import doctor
        rows = [r for r in doctor(self.weights or model_files.find(self.encoder)
                                 if self.encoder != "tiny" else "", self.root)
                if r[0] != "weights" or self.encoder != "tiny"]     # tiny has nothing to load
        try:
            blur.detector(DETECTOR)
            rows.append(("face detector", True, "ready"))
        except ValueError as e:
            rows.append(("face detector", False, str(e)))
        from .again import old_copies
        old = len(old_copies(self))
        return [*rows, ("blurred copies", not old, f"{old} came from an older version, which "
                        "missed more faces. Do not share them" if old else "made by this version")]

    def order(self, what: str):
        """Mark a download as begun. Two at the same time would write into one file."""
        if self.getting[what]["state"] == "working":
            raise ValueError("this download is running already")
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
            row.update(state="failed", tell=str(e) or type(e).__name__)

    # ---- from anywhere on this computer into the data folder ----
    def expect(self, name: str, hide=True, size=0) -> str:
        """Check everything before the first byte arrives. Returns the name it will get."""
        given = Path(PureWindowsPath(name).name)        # without any folder, in either spelling
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", given.stem).strip("._")
        if given.suffix.lower() not in KINDS or not stem:
            raise ValueError(f"choose a video file: {', '.join(KINDS)}")
        target = f"{stem}.blurred.mp4" if hide else stem + given.suffix.lower()
        if (self.raw / target).exists() or self.arriving.get(target, ("",))[0] == "blurring":
            raise ValueError(f"{target} is in the data folder already")
        if hide:
            blur.detector(DETECTOR)
        # The copy and its blurred version are there together for a while.
        if shutil.disk_usage(self.root).free < 2 * size + 1e9:
            raise ValueError("there is not enough free space on this disk")
        self.arriving[target] = ("blurring", "copying")
        return target

    def bring_in(self, temporary: Path, target: str, hide=True):
        """Blur the copy, or move it into place. The copy with faces is deleted in every case."""
        blurred = self.new_copy()       # half a video must never have a good name
        try:
            if hide:
                pictures, faces = blur.blur_video(temporary, blurred, DETECTOR)
                os.replace(blurred, self.raw / target)
                self.arriving[target] = ("ready", f"faces in {faces} of {pictures} pictures")
            else:
                probe(temporary)
                os.replace(temporary, self.raw / target)
                self.arriving[target] = ("ready", "not blurred")
        except Exception as e:                  # shown on the page, next to the file
            self.arriving[target] = ("failed", str(e) or type(e).__name__)
        finally:
            temporary.unlink(missing_ok=True)

    def new_copy(self) -> Path:
        return self.incoming / f"{uuid4().hex}.part"

    def clear_incoming(self):
        """A crash can leave a copy that still shows faces. It must not stay."""
        for f in self.incoming.glob("*.part"):
            with suppress(PermissionError):     # Windows: another Stepclock is writing it now
                f.unlink(missing_ok=True)

    def waiting(self) -> list[dict]:
        """Files that are here but do not belong to the study yet."""
        known = {v["path"] for v in self.store.videos()}
        here = {f.name for f in self.raw.iterdir() if f.suffix.lower() in KINDS}
        rows = []
        for name in sorted(here | self.arriving.keys()):
            state, tell = self.arriving.get(name, ("ready", ""))
            if f"raw/{name}" not in known and (name in here or state != "ready"):
                rows.append({"name": name, "state": state, "tell": tell, "path": f"raw/{name}"})
        return rows

    # ---- from a file to features ----
    def add(self, path, *, consent, camera, factory, worker, delete_after=None) -> int:
        """The copy comes first. If that fails, nothing is in the study, and one can try again."""
        full = self.raw_path(path)
        p = probe(full)
        self.store.new_to_study(p.sha256)
        copy = self.proxy / f"{uuid4().hex}.mp4"
        try:
            self.viewing_copy(full, copy)
            id_ = self.store.add_video(
                path=full.relative_to(self.root).as_posix(), sha256=p.sha256, fps=p.fps,
                seconds=p.seconds, camera=camera, factory=factory, worker=worker,
                consent=consent, delete_after=delete_after)
            os.replace(copy, self.proxy_file(id_))
        finally:
            copy.unlink(missing_ok=True)
        return id_

    @staticmethod
    def viewing_copy(source: Path, copy: Path):
        try:
            make_proxy(source, copy)
        except subprocess.CalledProcessError as e:
            raise ValueError(f"ffmpeg could not make the viewing copy of {source.name}. Is there "
                             "enough free space?") from e
        there, all_ = len(frame_times(copy)), len(frame_times(source))
        # Where pictures are missing, the last good one would stand still, and that gets timed.
        if there < .99 * all_:
            raise ValueError(f"{all_ - there} of {all_} pictures of {source.name} are damaged. "
                             "Copy the video again")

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
            raise ValueError(f"video {video} has no {self.encoder} features yet. "
                             "Run `stepclock features` first")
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
                or any(state == "blurring" for state, _ in self.arriving.values()))

    def _exam_of(self, job: str) -> dict | None:
        """The scores of the last exam of this very step sheet."""
        version = self.store.job(job).version
        return next((r["scores"] for r in reversed(self.store.runs(job))
                     if r["kind"] == "exam" and r["scores"] and r["version"] == version), None)

    @_alone
    def learn(self, job: str, method=None, rounds=300, videos=None) -> dict:
        """Train on every approved repeat outside the exam, then time the rest of the videos.

        method: if left out, the one that the exam tested. Another one has an unknown error.
        """
        sheet = self.store.job(job)
        usual = "step model" if len(sheet.steps) > 1 else "matching"
        method = method or (self._exam_of(job) or {}).get("method", usual)
        learn, tune = self._labelled(job, "learn", "work"), self._labelled(job, "tune")
        if not learn:
            raise ValueError("label some repeats first, with the split 'learn'")
        file = None
        if method == "matching":
            model = Warp.train([(self.x(v), rs) for v, rs in learn.items()])
        else:
            def paths(part):
                return [(x, to_path(rs, len(x))) for v, rs in part.items() for x in [self.x(v)]]
            model = StepModel.train(paths(learn), len(sheet.steps), sheet.required, paths(tune),
                                    rounds, dev=self.dev)
        ids = [i for s in ("learn", "work", "tune")
               for i, _ in self.store.repeats(None, job, split=s, approved=1)]
        timed = [v for v in videos or [v["id"] for v in self.store.videos()]
                 if self.feature_file(v).exists()]
        run = self.store.add_run(job, "model", {"method": method, "videos": timed,
                                             "encoder": self.encoder}, ids,
                                 git_commit(), file)
        if method != "matching":
            model.save(self.runs / f"{job}.run{run:04d}.pt", self.sources(learn | tune))
        found = 0
        for v in timed:
            self.store.clear_guesses(v, job)
            mine = [r for _, r in self.store.repeats(v, job)]
            x = self.x(v)
            candidates = (model.review(x) if isinstance(model, StepModel)
                          else [(r, None) for r in model.repeats(x)])
            for r, missing in candidates:
                if not self._touches(r, mine):
                    reason = None
                    if missing:
                        reason = f"Check for step {missing}: {sheet.names[missing]}"
                    self.store.add_repeat(v, job, r, source="model", run=run, reason=reason)
                    found += 1
        return {"run": run, "method": method, "learned_from": len(ids), "repeats_found": found}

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
    def exam(self, job: str, rounds=300, allow_seen=False, anyway=False) -> str:
        """The one-time exam. anyway: open it although something of the plan is missing."""
        sheet = self.store.job(job)
        late = self.store.exam_seen_by_a_model(job)
        if late and not allow_seen:
            raise ValueError(f"{len(late)} exam repeats were labelled or moved after a model ran. "
                             "Such labels are not blind. Label new ones, or allow it and say so")
        parts = {s: self._labelled(job, s) for s in ("learn", "tune", "exam")}
        if not parts["exam"]:
            raise ValueError("there are no exam repeats yet")
        lacking = [f"{r['name']}: {r['tell']}" for r in self.ready(job)["rows"]
                   if not r["ok"] and not (allow_seen and "a model timed" in r["name"])]
        if lacking and not anyway:
            raise ValueError("the exam stays closed, because it opens only once. "
                             + ". ".join(lacking))
        videos = [{"x": self.x(v)} | {s: p.get(v, []) for s, p in parts.items()}
                  for v in sorted(set().union(*parts.values()))]
        read = [i for i, _ in self.store.repeats(None, job, split="exam", approved=1)]
        again = any(self.store.unfinished(r) for r in self.store.runs(job))
        opened: list[int] = []
        result = exams.run(videos, sheet, rounds, self.dev,
                           before_exam=lambda: opened.append(self.store.open_exam(job, read)))
        text = exams.report(result, sheet, self.store.noise_floor(job))
        text += f"\nFeatures: {self.encoder}. Code: {git_commit() or f'version {__version__}'}.\n"
        if self.encoder == "tiny":
            text += "`tiny` is a stand-in without learning. This tests the program, not the idea.\n"
        if lacking:
            text += f"**Opened although this was missing:** {'. '.join(lacking)}.\n"
        if late:
            text += f"**{len(late)} exam labels were made or moved after a model had run.**\n"
        if again:
            text += "An earlier try stopped before it had a result. Nobody saw anything of it.\n"
        s = result["exam"][result["chosen"]]
        self.store.finish_exam(opened[0], {
            "method": result["chosen"], "verdict": result["verdict"], "encoder": self.encoder,
            **{k: v for k, v in s.items() if k != "edges"}})
        (self.runs / f"{job}.exam{opened[0]:04d}.md").write_text(text, encoding="utf-8")
        return text

    # ---- the sheet for the engineer ----
    def practice(self, job: str) -> Practice:
        """The newest rating and allowance, or placeholders that name nobody."""
        rows = self.store.practices(job)
        if not rows:
            return Practice()
        return parse_practice(rows[-1]["entered"], self.store.job(job)).by(rows[-1]["who"],
                                                                         rows[-1]["made"])

    def rate(self, job: str, entered: dict, who: str) -> Practice:
        checked = parse_practice(entered, self.store.job(job))
        self.store.add_practice(job, checked.as_dict(), who)
        return self.practice(job)

    def approve(self, job: str, who: str):
        """A standard time without a rating is only an average, so nobody can approve one."""
        if not self.store.practices(job):
            raise ValueError("enter the rating and the allowance first. They are part of what you "
                             "approve")
        self.store.approve_job(job, who)

    def _report(self, job: str):
        rows = [(id_, r, v["worker"]) for v in self.store.videos()
                for id_, r in self.store.repeats(v["id"], job, approved=1)]
        exam = self._exam_of(job)
        model = next((r for r in reversed(self.store.runs(job)) if r["kind"] == "model"), None)
        return (self.store.job(job), rows, {
            "exam": exam, "noise": self.store.noise_floor(job),
            "run": model and f"run {model['id']}, {model['scores']['method']}, code {model['git']}",
            "encoder": self.encoder, "practice": self.practice(job),
            "errors": self.errors_of(job, [i for i, r, _ in rows if r.kind == "normal"], exam),
        }, self.store.approved_by(job))

    def errors_of(self, job: str, repeats: list[int], exam: dict | None) -> dict:
        """What the exam says about the times of these repeats, and why it may say nothing.

        offs: found minus true time of each step, for each repeat of the exam.
        share: for each step, the part of the times with an edge that the program placed.
        why: set if the program placed edges and no exam tested that program.
        """
        runs = {r["id"]: r["scores"] for r in self.store.runs(job)}
        counted, placed, used = Counter[int](), Counter[int](), set()
        for id_ in repeats:
            edges = self.store.edges(id_)
            for a, b in zip(edges, edges[1:]):
                by_program = [e for e in (a, b) if e["source"] == "model"]
                counted[b["step"]] += 1
                placed[b["step"]] += bool(by_program)
                used |= {(s.get("method", "an unknown method"), s.get("encoder", "unknown"))
                         for s in (runs.get(e["run"], {}) for e in by_program)}
        share = {k: placed[k] / n for k, n in counted.items()}
        offs, why = None, None
        if used and not exam:
            why = "no exam of this step sheet yet"
        elif exam and used - {(exam["method"], exam["encoder"])}:
            others = " and ".join(f"{m} with {e}" for m, e in sorted(used))
            why = (f"the exam tested {exam['method']} with {exam['encoder']}, "
                   f"the times come from {others}")
        elif exam and exam.get("step_offs"):
            offs = [{int(k): v for k, v in o.items()} for o in exam["step_offs"]]
        elif used:
            why = "the exam comes from an older version of Stepclock, or it found no whole repeat"
        return {"offs": offs, "share": share, "why": why}

    def summary(self, job: str):
        from .export import step_statistics, whole_repeat
        sheet, rows, method, who = self._report(job)
        errors, practice = method["errors"], method["practice"]
        normal = [r for _, r, _ in rows if r.kind == "normal"]
        return {"approved_by": who, "normal": len(normal), "excluded": len(rows) - len(normal),
                "error_unknown": errors["why"],
                "practice": {"who": practice.who, "made": practice.made, "said": practice.said},
                "total": whole_repeat(sheet, normal, errors, practice),
                "steps": step_statistics(sheet, normal, errors, practice)}

    def workbook(self, job: str):
        from .export import workbook
        return workbook(*self._report(job))

    def pdf(self, job: str) -> bytes:
        from .pdf import report
        return report(*self._report(job))
