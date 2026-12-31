"""How a video gets from anywhere on this computer into the study: copied, cut, blurred, looked
through by a person, joined with others, and added.
"""
import json
import os
import re
import shutil
import threading
from contextlib import suppress
from datetime import date, datetime, timedelta
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING
from uuid import uuid4

from ..ingest import blur
from ..ingest.cut import KINDS, make_proxy, only_pictures, usual_kind
from ..ingest.prepare import Plan, as_it_is, hints, joined, plan_of
from ..ingest.probe import Video, frame_times, holes, probe
from ..ingest.program import version as ffmpeg_version
from ..words import Listed, Said, say, why
from . import diary
from .db import Store

DETECTOR = "weights/yunet.onnx"
BUSY = ("arriving", "blurring")         # states of a file that nobody can use yet
FAR = timedelta(days=731)               # a deletion date after that looks like a typing error
ROOMY = 50e9                            # bytes free, before a viewing copy may have 720 lines
# What a person looks for in the blurred copy. The search for faces knows none of it.
LOOK_FOR = {"faces": say("Faces, also in mirrors, windows and far away"),
            "names": say("Name badges and names on clothes"),
            "screens": say("Screens and papers that somebody can read"),
            "marks": say("Tattoos and scars"),
            "secrets": say("Products and drawings that must not be shown")}


class Stopped(ValueError):
    """A person pressed Stop. It is no fault."""


class Arrivals:
    """The part of Work that takes videos in. The rest of Work gives it these."""
    if TYPE_CHECKING:
        root: Path
        raw: Path
        proxy: Path
        incoming: Path
        store: Store
        errors: dict[int, str]

        def raw_path(self, path) -> Path: ...
        def proxy_file(self, video: int) -> Path: ...

    def _arrivals(self):
        self.naming, self.hiding = threading.Lock(), threading.Lock()
        self.arriving: dict[str, tuple[str, str]] = {}      # file name: (state, what to say)
        self.announced: dict[str, int] = {}                 # file name: bytes that will come
        self.far: dict[str, list[int]] = {}                 # file name: [pictures done, all]
        self.stopping: set[str | int] = set()               # file names, videos and "learn"

    # ---- from anywhere on this computer into the data folder ----
    def expect(self, name: str, hide=True, size=0, plan: Plan | None = None) -> str:
        """Check everything before the first byte arrives. Returns the name it will get."""
        plan = (plan or Plan(hide=hide)).check()
        given = Path(PureWindowsPath(name).name)        # without any folder, in either spelling
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", given.stem).strip("._")
        if given.suffix.lower() not in KINDS:
            raise ValueError(say("choose a video file: {kinds}", kinds=", ".join(KINDS)))
        if not re.search(r"[A-Za-z0-9]", stem):     # a name in Nepali or Chinese letters
            stem = f"video-{datetime.now():%Y-%m-%d-%H%M%S}"
        end = (".blurred.mp4" if plan.hide else ".mp4" if plan.changes() else
               usual_kind(given.suffix.lower()))
        with self.naming:
            target, n = stem + end, 1
            while self._taken(target):
                old = self.origins().get(target)
                known = (target.removesuffix(end) + given.suffix == given.name if old is None else
                         (old["name"], old.get("plan", plan.facts())) == (given.name, plan.facts()))
                if known:
                    raise ValueError(say("{target} is in the data folder already", target=target))
                n += 1                  # "Line 1.mp4" and "Line_1.mp4" are two videos
                target = f"{stem}-{n}{end}"
            if plan.hide:
                blur.detector(DETECTOR)
            # The copy and its blurred version are there together for a while.
            # What the others announced is not on the disk yet, or only a part of it.
            if shutil.disk_usage(self.root).free < 2 * (size + sum(self.announced.values())) + 1e9:
                raise ValueError(say("there is not enough free space on this disk"))
            self.arriving[target], self.announced[target] = ("arriving", say("copying")), size
        self._origin(target, {"name": given.name, "whole": False, "plan": plan.facts()})
        return target

    def _taken(self, target: str) -> bool:
        return (self.raw / target).exists() or self.arriving.get(target, ("",))[0] in BUSY

    def origins(self) -> dict[str, dict]:
        """What each copy in the folder was called before, what was done to it, and whether it
        arrived whole."""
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

    def bring_in(self, temporary: Path, target: str, hide=True, plan: Plan | None = None):
        """Make the one copy that the study keeps: cut, turned right, blurred, without sound and
        without everything that the file says about the phone and the place. The copy that came in
        is deleted in every case."""
        self.arriving[target] = ("blurring", say("copying"))
        new = self.new_copy()           # half a video must never have a good name
        name = target
        try:
            p = probe(temporary)
            plan = plan_of(p, (plan or Plan(hide=hide)).check(p.seconds))
            told = [text for _, text in hints(p)]
            if as_it_is(p, plan) and self._taken_over(temporary, new, Path(target).suffix):
                told.append(say("not blurred"))
            else:
                with self.hiding:       # one after the other, because each uses all processors
                    pictures, faces, seen = self._make(temporary, new, target, p, plan)
                told.append(say("faces in {faces} of {pictures} pictures", faces=faces,
                                pictures=pictures) if plan.hide else say("not blurred"))
                if plan.hide:
                    self.seen_file(target).write_text(json.dumps(seen), encoding="utf-8")
                elif Path(target).suffix != ".mp4":     # it was made again as another kind
                    name = self._another_name(target, ".mp4")
            os.replace(new, self.raw / name)
        except Stopped:
            self.give_up(target)
        except Exception as e:                  # shown on the page, next to the file
            diary.error(e, "bringing in")
            self.arriving[target] = ("failed", why(e))
            self._origin(target, None)
        else:
            self._origin(name, self.origins().get(target, {"name": target}) | {
                "whole": True, "plan": plan.facts(), "facts": file_facts(p)})
            if name != target:
                self.give_up(target)
            self.arriving[name] = ("ready", Listed(told, ". ") if len(told) > 1 else told[0])
        finally:
            self.far.pop(target, None)
            self.announced.pop(target, None)
            self.stopping.discard(target)
            temporary.unlink(missing_ok=True)
            new.unlink(missing_ok=True)

    @staticmethod
    def _taken_over(source: Path, new: Path, kind: str) -> bool:
        """Copy the pictures as they are. Some old kinds of file have none that fit elsewhere, and
        then they are made again, which loses a little."""
        try:
            only_pictures(source, new, kind)
        except ValueError:
            new.unlink(missing_ok=True)
            return False
        return True

    def _another_name(self, target: str, end: str) -> str:
        stem, n = Path(target).stem, 1
        while self._taken(name := f"{stem}{'' if n == 1 else f'-{n}'}{end}"):
            n += 1
        return name

    def _make(self, source: Path, new: Path, target: str, p: Video, plan: Plan):
        """(pictures, pictures with a face, [[second, places that are hidden]] once a second)"""
        end = min(p.seconds, plan.end or p.seconds)
        self.far[target] = [0, max(1, round((end - plan.start) * p.fps))]
        seen: list = []

        def found(second, boxes):
            if not seen or int(second) > int(seen[-1][0]):
                seen.append([round(second, 2), [[round(x, 3) for x in b] for b in boxes]])

        def far(pictures):
            self.far[target][0] = min(pictures, self.far[target][1])
            if target in self.stopping:
                raise Stopped(say("You stopped this."))
        return *blur.blur_video(source, new, DETECTOR, tell=far, plan=plan, found=found), seen

    def seen_file(self, name: str) -> Path:
        """Where faces are hidden in this copy, for the person who looks through it."""
        folder = self.root / "seen"
        folder.mkdir(exist_ok=True)
        return folder / f"{name}.json"

    def seen(self, name: str) -> dict:
        """For the check of a copy: one moment a second, what to look for, and who looked."""
        self._waiting_row(name)
        file = self.seen_file(name)
        rows = json.loads(file.read_text(encoding="utf-8")) if file.exists() else []
        return {"seconds": rows, "look_for": [{"id": k, "text": v} for k, v in LOOK_FOR.items()],
                "checked": self.origins().get(name, {}).get("checked"),
                "compressed": blur.compressed(self.raw / name)}

    def checked(self, name: str, who: str, looked_for: list[str]) -> dict:
        """Somebody looked through the whole copy. The study says who and when."""
        self._waiting_row(name)
        if not who.strip():
            raise ValueError(say("type your initials first, so later you know who decided"))
        if missing := [v for k, v in LOOK_FOR.items() if k not in looked_for]:
            raise ValueError(say("look for these as well, and tick them: {what}",
                                 what=Listed(missing, "; ")))
        done = {"by": who.strip(), "day": date.today().isoformat()}
        self._origin(name, self.origins().get(name, {"name": name, "whole": True})
                     | {"checked": done})
        return done

    def _waiting_row(self, name: str) -> dict:
        row = next((r for r in self.waiting() if r["name"] == name), None)
        if not row or row["state"] in BUSY:
            raise KeyError(say("no file {name}", name=name))
        return row

    def join(self, names: list[str]) -> str:
        """One copy from the parts that a camera cut its recording into, in this order."""
        for n in names:
            if self._waiting_row(n)["state"] != "ready":
                raise ValueError(say("{name} is not ready", name=n))
        if len(names) != len(set(names)) or len(names) < 2:
            raise ValueError(say("choose two files or more"))
        files, new = [self.raw / n for n in names], self.new_copy()
        end = ".blurred.mp4" if all(blur.made_by(f) for f in files) else ".mp4"
        try:
            joined(files, new, blur.mark_of(files))
            target = self._another_name(names[0].removesuffix(Path(names[0]).suffix)
                                        .removesuffix(".blurred") + "-joined.x", end)
            os.replace(new, self.raw / target)
        finally:
            new.unlink(missing_ok=True)
        old = [self.origins().get(n, {"name": n}) for n in names]
        first, rows, before = old[0], [], 0.
        for f, n in zip(files, names):
            if self.seen_file(n).exists():
                rows += [[round(s + before, 2), b] for s, b in
                         json.loads(self.seen_file(n).read_text(encoding="utf-8"))]
            before += probe(f).seconds
        self.seen_file(target).write_text(json.dumps(rows), encoding="utf-8")
        self._origin(target, {"name": " + ".join(o["name"] for o in old), "whole": True} | {
            k: first[k] for k in ("plan", "facts") if k in first} | {"joined": len(names)})
        self.arriving[target] = ("ready", say("joined from {n} files", n=len(names)))
        for n in names:
            self.discard(n)
        return target

    def discard(self, name: str):
        """A copy that never went into the study. While it is made, this stops the work on it."""
        if self.arriving.get(name, ("",))[0] == "blurring":
            self.stopping.add(name)
            return
        self._waiting_row(name)
        try:
            (self.raw / name).unlink(missing_ok=True)
        except PermissionError as e:
            raise ValueError(say("{name} is open somewhere, perhaps in the player. Close it and "
                                 "try again", name=name)) from e
        self.seen_file(name).unlink(missing_ok=True)
        self.arriving.pop(name, None)
        self._origin(name, None)

    def new_copy(self) -> Path:
        return self.incoming / f"{uuid4().hex}.part"

    def clear_incoming(self):
        """A crash can leave a copy that still shows faces. It must not stay."""
        for f in [*self.incoming.glob("*.part"), *self.incoming.glob("*.zip")]:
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

    # ---- from a file to a video of the study ----
    def doubts(self, path, *, worker="", delete_after=None, **_) -> list[tuple[str, Said]]:
        """What a person has to look at before this video goes in. See ask.py."""
        full, out = self.raw_path(path), []
        p = probe(full)
        if not blur.made_by(full):
            out.append(("faces", say("Stepclock did not blur this copy, so faces may show. Add it "
                                     "all the same?")))
        elif self.seen_file(full.name).exists() and not self.origins().get(
                full.name, {}).get("checked"):
            out.append(("unchecked", say("Nobody has looked through this copy yet. The search can "
                                         "miss a face, and it hides nothing else, such as a name "
                                         "badge. Add it all the same?")))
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
            id_ = self._into_study(full, p, consent=consent, camera=camera, factory=factory,
                                   worker=worker, delete_after=delete_after,
                                   facts=(facts or {}) | {"gaps": holes(frame_times(copy))})
            os.replace(copy, self.proxy_file(id_))
        finally:
            copy.unlink(missing_ok=True)
        return id_

    def add_now(self, path, **given) -> int:
        """The video stands in the study at once. complete() makes its viewing copy."""
        full = self.raw_path(path)
        p = probe(full)
        self.store.new_to_study(p.sha256)
        return self._into_study(full, p, **given)

    def complete(self, video: int) -> bool:
        """Make the viewing copy that is still missing. What goes wrong is shown on the page."""
        copy = self.proxy / f"{uuid4().hex}.mp4"
        try:
            self.viewing_copy(self.root / self.store.video(video)["path"], copy)
            self.store.found(video, gaps=holes(frame_times(copy)))
            os.replace(copy, self.proxy_file(video))
        except KeyError:                    # it was deleted meanwhile
            return False
        except Exception as e:              # shown on the page, next to the video
            diary.error(e, "viewing copy")
            self.errors[video] = why(e)
            return False
        finally:
            copy.unlink(missing_ok=True)
        return True

    def _into_study(self, full: Path, p: Video, *, facts=None, **given) -> int:
        origin = self.origins().get(full.name, {})
        facts = {**(facts or {}), "width": p.width, "height": p.height,
                 "blur": blur.made_by(full), "ffmpeg": ffmpeg_version()}
        if p.variable_rate:
            facts["uneven"] = True
        made = {k: v for k, v in {**origin.get("plan", {}), **origin.get("facts", {}),
                                  "joined": origin.get("joined")}.items()
                if v is not None and k != "hide"}
        if made:
            facts["made"] = made
        if origin.get("checked"):
            facts["checked"] = origin["checked"]
        if origin.get("name", full.name) != full.name:
            facts["called"] = origin["name"]
        return self.store.add_video(path=full.relative_to(self.root).as_posix(), sha256=p.sha256,
                                    fps=p.fps, seconds=p.seconds, facts=facts, **given)

    def lines(self) -> int:
        """Lines of the viewing copy: what the person chose, or what the disk has room for."""
        chosen = self.store.setting("lines")
        return chosen or (720 if shutil.disk_usage(self.root).free > ROOMY else 360)

    def viewing_copy(self, source: Path, copy: Path):
        try:
            make_proxy(source, copy, self.lines())
        except ValueError as e:
            raise ValueError(say("the viewing copy of {name} could not be made: {why}",
                                 name=source.name, why=why(e))) from e
        there, all_ = len(frame_times(copy)), len(frame_times(source))
        # Where pictures are missing, the last good one would stand still, and that gets timed.
        if there < .99 * all_:
            raise ValueError(say("{n} of {all} pictures of {name} are damaged. Copy the "
                                 "video again", n=all_ - there, all=all_, name=source.name))


def file_facts(p: Video) -> dict:
    """What the original said about itself, before it was made right."""
    return {k: v for k, v in {"interlaced": p.interlaced, "hdr": p.hdr, "captured": p.captured
                              }.items() if v}
