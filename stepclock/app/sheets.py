"""Everything that leaves the study as a result: the numbers, the sheets, and who approved them.

`Work` in work.py inherits this. It asks the store for reviewed repeats and hands them to times.py,
export.py and pdf.py, so the page, Excel and the PDF always show the same numbers.
"""
import csv
import hashlib
import io
import json
import locale
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..ask import settle
from ..ingest import blur
from ..practice import Practice
from ..practice import parse as parse_practice
from ..recordings import CONDITIONS, hints, recorded
from ..repeats import Repeat
from ..sheet import JobSheet
from ..times import (
    Case,
    Study,
    cases,
    compare,
    in_order_of,
    lanes_chart,
    step_statistics,
    study,
    whole_repeat,
)
from ..words import Listed, Said, day, say
from .db import Store, _named

METHODS = {"matching": say("matching"), "step model": say("step model"),
           "long repeats": say("step model for long repeats"),
           "plain average": say("plain average"), "an unknown method": say("an unknown method")}
CAMERAS = {"head": say("on the head"), "fixed": say("fixed")}
LETTER = ("US", "CA", "MX", "PH", "CL", "CO", "VE", "GT", "CR", "PA", "PR", "DO")
FORMAT = "stepclock-times/1"            # raise the number when a name in the files changes


def usual_paper() -> str:
    """Letter where people print on it, by the region of this computer."""
    try:
        name = locale.getlocale()[0] or ""
    except ValueError:
        name = ""
    region = name.replace("-", "_").split("_")[-1]
    return "letter" if region in LETTER or region in ("United States", "Canada") else "a4"


class Sheets:
    """The part of Work that makes results. The rest of Work gives it these."""
    if TYPE_CHECKING:
        root: Path
        approved: Path
        store: Store
        encoder: str

        def _exam_of(self, job: str) -> dict | None: ...
        def exam_report(self, job: str) -> str | None: ...
        def proxy_file(self, video: int) -> Path: ...
        def raw_path(self, path) -> Path: ...

    # ---- what the engineer enters ----
    def practice(self, job: str, version: int | None = None) -> Practice:
        """The newest rating and allowance, or placeholders that name nobody."""
        rows = self.store.practices(job, version)
        if not rows:
            return Practice()
        return parse_practice(rows[-1]["entered"], self.store.job(job, version)).by(
            rows[-1]["who"], rows[-1]["made"])

    def rate(self, job: str, entered: dict, who: str) -> Practice:
        if isinstance(entered, dict) and entered.get("extra"):
            entered = entered | {"extra": [self._added(job, e) for e in entered["extra"]]}
        checked = parse_practice(entered, self.store.job(job), everything=True)
        self.store.add_practice(job, checked.as_dict(), who)
        return self.practice(job)

    def _added(self, job: str, e) -> Any:
        """The time of added work as it is today. Later changes there do not move this sheet."""
        if not isinstance(e, dict) or "seconds" in e or not e.get("job"):
            return e
        other = e["job"]
        if other == job or any(x.job == job for x in self.practice(other).extra):
            raise ValueError(say("a job cannot be added to itself"))
        total = self.summary(other)["total"]
        if not total["standard"]:
            raise ValueError(say("{job} has no approved normal repeat yet", job=other))
        return e | {"seconds": total["standard"] + total["added"], "range": total["range"],
                    "version": self.store.job(other).version,
                    "approved": self.store.approved_by(other)}

    # ---- the repeats of a job ----
    def variants(self, job: str) -> list[str]:
        """Jobs with the same steps in another order. Their repeats count with this one."""
        return [j for j in self.store.jobs(hidden=True) if self.store.job(j).variant_of == job]

    def lanes(self, job: str) -> list[str]:
        """This job and everything that runs beside it at the same time."""
        main = self.store.job(job).beside or job
        return [main, *(j for j in self.store.jobs() if self.store.job(j).beside == main)]

    def cases(self, job: str, version: int | None = None) -> list[Case]:
        """Every accepted repeat, the ones of the variants included."""
        worker = {v["id"]: v["worker"].strip().casefold() for v in self.store.videos()}
        sheet, out = self.store.job(job, version), []
        for j in [job, *([] if version else self.variants(job))]:
            setup = {r["id"] for r in self.store.rows(None, j, approved=1, version=version)
                     if r["setup"] and r["kind"] == "odd"}
            video = {r["id"]: r["video"]
                     for r in self.store.rows(None, j, approved=1, version=version)}
            for id_, r in self.store.repeats(None, j, approved=1, version=version):
                if j != job:
                    r = in_order_of(sheet, self.store.job(j), r)
                out.append(Case(id_, r, worker[video[id_]], video[id_], id_ in setup))
        return sorted(out, key=lambda c: (c.video, c.repeat.start))

    def _report(self, job: str):
        sheet, all_, videos = self.store.job(job), self.cases(job), self.store.videos()
        exam, practice = self._exam_of(job), self.practice(job)
        model = next((r for r in reversed(self.store.runs(job)) if r["kind"] == "model"), None)
        errors, now = self.errors_of(job, exam), self.store.approval(job)
        st = study(sheet, all_, {"errors": errors, "practice": practice})
        filmed = {v["id"]: v["facts"] for v in videos}
        logo = self.root / "settings" / "logo.png"
        return (sheet, all_, {
            "exam": exam, "noise": self.store.noise_floor(job),
            "run": model and say("run {id}, {method}, code {code}", id=model["id"],
                                 method=METHODS.get(model["scores"]["method"],
                                                    model["scores"]["method"]),
                                 code=model["git"]),
            "tested_model": self._tested(job, model),
            "encoder": self.encoder, "practice": practice, "errors": errors,
            "waiting": len(self.store.repeats(None, job, approved=0)),
            "remarks": {r["id"]: r["note"] or r["reason"]
                        for r in self.store.rows(None, job, approved=1)
                        if r["note"] or r["reason"]},
            "samples": [n["new"] for n in self.store.notes("sample", job)
                        if n["new"]["version"] == sheet.version],
            "recorded": recorded(st, all_, videos),
            "hints": [*hints(st, all_, filmed), *self._outside_exam(job, all_, exam)],
            "exam_covers": self._exam_covers(job),
            "company": self.store.setting("company"), "logo": logo if logo.exists() else None,
            "paper": self.store.setting("paper") or usual_paper(), "takt": practice.takt,
            "mark": self.mark(job), "checked_by": self._checked(now),
        }, self._signed(job))

    def _tested(self, job: str, model: dict | None) -> Said | None:
        """Was the last model the very one of the exam? Otherwise its error is an estimate."""
        version = self.store.job(job).version
        exam = next((r for r in reversed(self.store.runs(job)) if r["kind"] == "exam"
                     and r["scores"] and r["version"] == version), None)
        if not model or not exam or model["made"] < exam["made"]:
            return None
        if exam["scores"].get("made_of") and (
                exam["scores"]["made_of"] == model["scores"].get("made_of")):
            return say("the very model that the exam tested")
        return say("trained again after the exam, on {n} repeats. The exam tested the way of "
                   "learning, on {tested} repeats, and not this model", n=len(model["labels"]),
                   tested=exam["scores"].get("learned_from", "?"))

    # ---- approvals ----
    def approve(self, job: str, who: str, sure=()) -> dict:
        """A standard time without a rating is only an average, so nobody can approve one."""
        if not who.strip():
            raise ValueError(say("type your initials first, so later you know who decided"))
        if not self.store.practices(job):
            raise ValueError(say("enter the rating and the allowance first. They are part of what "
                                 "you approve"))
        if not any(c.repeat.kind == "normal" for c in self.cases(job)):
            raise ValueError(say("there is no normal repeat yet, so there is no time to approve"))
        if waiting := len(self.store.repeats(None, job, approved=0)):
            settle([("waiting", say("{n} repeats that the program found were not checked, and they "
                                    "are not in the times. Approve all the same?", n=waiting))],
                   sure)
        s = self.summary(job)
        made = self.store.approve_job(job, who, {
            "normal": s["normal"], "excluded": s["excluded"], "waiting": waiting,
            "standard": s["total"]["standard"], "range": s["total"]["range"],
            "mark": self.mark(job),
            "steps": [{k: x[k] for k in ("id", "name", "n", "mean", "rating", "allowance",
                                         "standard")} for x in s["steps"]]})
        self._keep(job, made)
        return made

    def _keep(self, job: str, approval: dict):
        """The sheet as it was, for the day it changes."""
        self.approved.mkdir(exist_ok=True)
        file = self.approved_file(approval, "xlsx")
        self.workbook(job).save(file)
        file.with_suffix(".pdf").write_bytes(self.pdf(job))

    def approved_file(self, approval: dict, kind: str) -> Path:
        return self.approved / (f"{approval['job']}.v{approval['version']}."
                                f"{approval['id']:04d}.{kind}")

    def check(self, job: str, who: str) -> Said:
        """A second person looked at the approved sheet and agrees."""
        now, who = self.store.approval(job), _named(who)
        if not now:
            raise ValueError(say("a sheet is approved first, and then somebody else checks it"))
        if who.casefold() == now["who"].strip().casefold():
            raise ValueError(say("{who} approved this sheet, so somebody else has to check it",
                                 who=who))
        self.store.note("checked", now["id"], who)
        self._keep(job, now)
        return self._checked(now) or say("nobody yet")

    def _checked(self, approval: dict | None) -> Said | None:
        found = self.store.notes("checked", approval["id"]) if approval else []
        return say("{who} on {day}", who=found[-1]["who"],
                   day=day(found[-1]["made"], minutes=True)) if found else None

    def _signed(self, job: str) -> Said | None:
        """Who approved it and when, by the clock of this computer."""
        now = self.store.approval(job)
        if not now:
            return None
        if not now["made"]:
            return say("{who}, on a day that was not recorded", who=now["who"])
        return say("{who} on {day}", who=now["who"], day=day(now["made"], minutes=True))

    # ---- which state of the study a printed sheet stands for ----
    def mark(self, job: str) -> str:
        """Ten letters that change as soon as a label, a rating or a step changes."""
        content = [self.store.job(job).as_dict(), self.practice(job).as_dict(), [
            [c.id, c.repeat.kind, c.setup, c.repeat.start, sorted(c.repeat.ends.items()),
             c.repeat.pauses] for c in self.cases(job)]]
        text = json.dumps(content, sort_keys=True, ensure_ascii=False)
        code = hashlib.sha256(text.encode()).hexdigest()[:10].upper()
        return f"{code[:5]}-{code[5:]}"

    def find(self, mark: str) -> list[str]:
        """What is known about a printed sheet with this mark."""
        mark, out = mark.strip().upper(), []
        for job in self.store.jobs(hidden=True):
            if self.mark(job) == mark:
                out.append(f"{job}: the study is in this very state now")
            out += [f"{job}, version {a['version']}: approved by {a['who']} on "
                    f"{day(a['made'], minutes=True)}, {a['numbers']['standard']:.2f} s, sheet kept "
                    f"as {self.approved_file(a, 'pdf').name}"
                    for a in self.store.approvals(job)
                    if a["who"] and (a["numbers"] or {}).get("mark") == mark]
        out += [f"{n['item']}: saved as {n['new']['file']} on {day(n['made'], minutes=True)}"
                for n in self.store.notes("export") if n["new"].get("mark") == mark]
        return out

    def file_name(self, job: str, kind: str) -> str:
        """Two files of one job are never mixed up: version, state and day are in the name."""
        state = "approved" if self.store.approval(job) else "draft"
        return (f"{job}_v{self.store.job(job).version}_{state}_"
                f"{datetime.now().astimezone():%Y-%m-%d}.{kind}")

    # ---- how far the numbers may be off ----
    def errors_of(self, job: str, exam: dict | None) -> dict:
        """What the exam says about the times of these repeats, and why it may say nothing.

        offs: found minus true time of each step, for each repeat of the exam.
        share: for each step, the part of the times with an edge that the program placed.
        why: set if the program placed edges and no exam tested that program.
        hand: for each step, how far two labellings by hand differ on average.
        """
        main = self.store.job(job)
        number = {name.casefold(): k for k, name in main.names.items()}
        runs: dict[int, dict] = {}
        counted, placed, used = Counter[int](), Counter[int](), set()
        for j in [job, *self.variants(job)]:
            runs |= {r["id"]: r["scores"] for r in self.store.runs(j)}
            names = self.store.job(j).names
            for edges in (r["edges"] for r in self.store.rows(None, j, approved=1)
                          if r["kind"] == "normal"):
                for a, b in zip(edges, edges[1:]):
                    by_program = [e for e in (a, b) if e["source"] == "model"]
                    step = number[names[b["step"]].casefold()]
                    counted[step] += 1
                    placed[step] += bool(by_program)
                    used |= {(s.get("method", "an unknown method"), s.get("encoder", "unknown"),
                              s.get("recipe", 1))
                             for s in (runs.get(e["run"], {}) for e in by_program)}
        share = {k: placed[k] / n for k, n in counted.items()}
        offs, reason = None, None
        if used and not exam:
            reason = say("no exam of this step sheet yet")
        elif exam and {u[2] for u in used} - {exam.get("recipe", 1)}:
            reason = say("the exam tested an older way to find the edges. The times come from a "
                         "newer version of Stepclock, or the other way round")
        elif exam and (new := self._cameras_without_exam(job)):
            reason = say("no exam tested this kind of camera: {cameras}",
                         cameras=Listed([CAMERAS[c] for c in new]))
        elif exam and used - {(exam["method"], exam["encoder"], exam.get("recipe", 1))}:
            def named(method, encoder, *_):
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
        return {"offs": offs, "share": share, "why": reason, "hand": self._by_hand(job)}

    def _by_hand(self, job: str) -> dict[int, float]:
        """The mean difference of each step between two labellings of the same repeats. Below five
        pairs it says more about chance than about the hand."""
        gaps: dict[int, list[float]] = {}
        for one, two in self.store.labelled_twice(job):
            a, b = one.step_times(), two.step_times()
            for k in a.keys() & b.keys():
                gaps.setdefault(k, []).append(b[k] - a[k])
        return {k: sum(v) / len(v) for k, v in gaps.items() if len(v) >= 5}

    def _exam_people(self, job: str) -> tuple[set[int], set[str]] | None:
        """The videos and the people of the last exam."""
        version = self.store.job(job).version
        run = next((r for r in reversed(self.store.runs(job)) if r["kind"] == "exam"
                    and r["scores"] and r["version"] == version), None)
        if not run:
            return None
        known = {r["id"]: r["video"] for r in self.store.rows(None, job, round=None)}
        videos = {known[i] for i in run["labels"] if i in known}
        return videos, {v["worker"].strip().casefold() for v in self.store.videos()
                        if v["id"] in videos}

    def _cameras_without_exam(self, job: str) -> list[str]:
        """Kinds of camera behind times of the program that the exam has not seen."""
        found = self._exam_people(job)
        if not found or not found[0]:
            return []
        kind = {v["id"]: v["camera"] for v in self.store.videos()}
        used = {kind[r["video"]] for j in [job, *self.variants(job)]
                for r in self.store.rows(None, j, approved=1) if r["kind"] == "normal"
                and any(e["source"] == "model" for e in r["edges"])}
        return sorted(used - {kind[v] for v in found[0] if v in kind})

    def _exam_covers(self, job: str) -> list[tuple[Said, Said]]:
        found = self._exam_people(job)
        return [(say("The exam covered"), say(
            "videos: {videos}, people: {people}", videos=len(found[0]), people=len(found[1])))
                ] if found and found[0] else []

    def _outside_exam(self, job: str, all_: list[Case], exam) -> list[Said]:
        found = self._exam_people(job)
        if not exam or not found or not found[1]:
            return []
        n = len({c.worker for c in all_ if c.repeat.kind == "normal"} - found[1])
        return [say("People filmed who were not in the exam: {n}. For them the error of the "
                    "program is an assumption", n=n)] if n else []

    # ---- the numbers ----
    def summary(self, job: str):
        sheet, all_, method, who = self._report(job)
        errors, practice = method["errors"], method["practice"]
        st = study(sheet, all_, method)
        far = {s["name"]: s["unusual"] for s in step_statistics(sheet, st.normal, errors, practice)}
        normal = [c for c in all_ if c.repeat.kind == "normal"]
        return {"approved_by": who, "normal": len(normal), "excluded": len(all_) - len(normal),
                "error_unknown": errors["why"], "corrected": self.store.corrected_since(job),
                "checked_by": method["checked_by"],
                "practice": {"who": practice.who, "made": practice.made, "said": practice.said},
                "people": len(set(st.people)), "hints": method["hints"], "mark": method["mark"],
                "setup": sum(c.setup for c in all_),
                "pictures": bool(self.store.setting(f"pictures:{job}")),
                "unusual": [{"step": name, "repeat": normal[i].id, "video": normal[i].video}
                            for name, places in far.items() for i in places],
                "times": {s.id: st.seen(s.id) for s in sheet.steps},
                "total": whole_repeat(sheet, st.normal, errors, practice, st.people, st.videos),
                "steps": step_statistics(sheet, st.normal, errors, practice, st.people,
                                         st.videos)}

    def workbook(self, job: str, language="en"):
        from .export import workbook
        sheet, rows, method, who = self._report(job)
        return workbook(sheet, rows, method, who, language)

    def pdf(self, job: str, language="en") -> bytes:
        from .pdf import report
        sheet, rows, method, who = self._report(job)
        method["exam_text"] = self.exam_report(job)
        if self.store.setting(f"pictures:{job}"):
            method["cues"] = self.cue_pictures(job)
        return report(sheet, rows, method, who, language)

    def readable(self, job: str, language="en") -> str:
        from .readable import sheet_page
        sheet, rows, method, who = self._report(job)
        return sheet_page(sheet, rows, method, who, language)

    def keep_own(self, what: str, data: bytes, who: str):
        """The logo or the Excel form of the firm. Both are opened first, so a wrong file is
        refused here and not on the day somebody needs the sheet."""
        folder = self.root / "settings"
        folder.mkdir(exist_ok=True)
        file = folder / {"logo": "logo.png", "form": "form.xlsx"}[what]
        if not data:
            file.unlink(missing_ok=True)
        elif what == "logo":
            from PIL import Image
            try:
                picture = Image.open(io.BytesIO(data)).convert("RGBA")
            except Exception as e:
                raise ValueError(say("this is no picture that Stepclock can read. Use a PNG or a "
                                     "JPG file")) from e
            picture.thumbnail((1200, 600))
            picture.save(file)
        else:
            import openpyxl
            try:
                openpyxl.load_workbook(io.BytesIO(data))
            except Exception as e:
                raise ValueError(say("this is no Excel file with the ending .xlsx")) from e
            file.write_bytes(data)
        self.store.change_setting(what, bool(data), who)

    # ---- for other programs ----
    def as_data(self, job: str) -> dict:
        """The result with fixed names, for planning and ERP programs. docs/FILES.md lists them."""
        s, sheet, p = self.summary(job), self.store.job(job), self.practice(job)
        now = self.store.approval(job)
        return {
            "format": FORMAT, "job": job, "version": sheet.version, "mark": s["mark"],
            "approved_by": now and now["who"], "approved_at": now and now["made"],
            "rated_by": p.who, "facts": p.facts, "unit": p.unit or "pieces",
            "pieces_per_repeat": p.pieces, "normal_repeats": s["normal"],
            "standard_s": s["total"]["standard"], "range_s": s["total"]["range"],
            "added_s": s["total"]["added"], "minutes_per_piece": s["total"]["minutes_per_piece"],
            "pieces_per_hour": s["total"]["pieces_per_hour"], "confidence": p.confidence,
            "steps": [{"id": x["id"], "name": x["name"], "repeats": x["n"], "mean_s": x["mean"],
                       "median_s": x["median"], "per_repeat": x["per"], "rating": x["rating"],
                       "allowance": x["allowance"], "standard_s": x["standard"],
                       "range_s": x["range"], "done_by": x["by"], "value": x["value"]}
                      for x in s["steps"]]}

    def as_csv(self, job: str) -> str:
        """One row for each step and one for the whole repeat."""
        d = self.as_data(job)
        out = io.StringIO()
        names = ["job", "version", "approved_by", *d["steps"][0]]
        table = csv.DictWriter(out, names, lineterminator="\r\n")
        table.writeheader()
        head = {k: d[k] for k in names[:3]}
        for s in d["steps"]:
            table.writerow(head | {k: _plain(v) for k, v in s.items()})
        table.writerow(head | {"id": 0, "name": "whole repeat", "repeats": d["normal_repeats"],
                               "standard_s": d["standard_s"], "range_s": d["range_s"]})
        return out.getvalue()

    def fill_form(self, job: str, form) -> Any:
        """An Excel form of the firm, with marks such as {mean_1} in its cells."""
        import openpyxl
        d, book = self.as_data(job), openpyxl.load_workbook(form)
        known: dict[str, Any] = {k: v for k, v in d.items() if not isinstance(v, dict | list)}
        known |= d["facts"] | {"approved_at": day(d["approved_at"]) if d["approved_at"] else ""}
        for s in d["steps"]:
            known |= {f"{k.removesuffix('_s')}_{s['id']}": v for k, v in s.items()}
        unknown = set()

        def value(m):
            if m[1] not in known:
                unknown.add(m[1])
                return m[0]
            return "" if known[m[1]] is None else str(known[m[1]])
        for ws in book:
            for row in ws.iter_rows():
                for cell in row:
                    if not isinstance(cell.value, str) or "{" not in cell.value:
                        continue
                    whole = re.fullmatch(r"\{(\w+)\}", cell.value.strip())
                    if whole and whole[1] in known:         # a number stays a number
                        cell.value = known[whole[1]]
                    elif not cell.value.startswith("="):
                        cell.value = re.sub(r"\{(\w+)\}", value, cell.value)
        # A form for ten steps fits a job with six. Its other lines become empty.
        steps = {re.sub(r"_\d+$", "", k) for k in known if re.search(r"_\d+$", k)}
        if wrong := {u for u in unknown if re.sub(r"_\d+$", "", u) not in steps}:
            raise ValueError(say("the form has marks that Stepclock does not know: {marks}",
                                 marks=", ".join(sorted(wrong))))
        for ws in book:
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str) and re.search(r"\{\w+_\d+\}", cell.value):
                        cell.value = None
        return book

    # ---- pictures of the end cues ----
    def show_cues(self, job: str, yes: bool, who: str):
        """Print a picture of each end cue, from copies with blurred faces."""
        self.store.job(job)
        self.store.change_setting(f"pictures:{job}", bool(yes), who)

    def cue_pictures(self, job: str) -> list[tuple[str, bytes, tuple[int, int]]]:
        """One picture for the end of each step, from the repeat with the most usual length."""
        import cv2
        sheet = self.store.job(job)
        hidden = {v["id"] for v in self.store.videos()
                  if (self.root / v["path"]).exists() and blur.made_by(self.root / v["path"])}
        good = [c for c in self.cases(job) if c.repeat.kind == "normal" and c.video in hidden]
        out = []
        for s in sheet.steps:
            mine = sorted((c for c in good if s.id in c.repeat.ends),
                          key=lambda c: c.repeat.end - c.repeat.start)
            if not mine:
                continue
            c = mine[len(mine) // 2]
            film = cv2.VideoCapture(str(self.proxy_file(c.video)))
            film.set(cv2.CAP_PROP_POS_MSEC, 1000 * c.repeat.ends[s.id])
            there, picture = film.read()
            film.release()
            if there:
                _, data = cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 80])
                out.append((f"{s.id}. {s.label}", data.tobytes(),
                            (picture.shape[1], picture.shape[0])))
        return out

    # ---- two studies side by side ----
    def study_of(self, which: str) -> Study:
        """which: press, press@1 for an older version, press~old for the stopwatch study with the
        name old, or press#shift=early for the videos with this condition."""
        name, _, condition = which.partition("#")
        name, _, watch = name.partition("~")
        job, _, version = name.partition("@")
        number = int(version) if version.isdecimal() else None
        sheet, practice = self.store.job(job, number), self.practice(job, number)
        if watch:
            rows = next((w for w in self.stopwatches(job) if w["name"] == watch), None)
            if rows is None:
                raise KeyError(say("no stopwatch study {name} for {job}", name=watch, job=job))
            return Study(sheet, _from_watch(rows["times"]), practice=practice)
        all_ = self.cases(job, number)
        if condition:
            key, _, value = condition.partition("=")
            if key not in CONDITIONS:
                raise ValueError(say("{name} is not known here", name=key))
            fits = {v["id"] for v in self.store.videos()
                    if v["facts"].get(key, "").casefold() == value.strip().casefold()}
            all_ = [c for c in all_ if c.video in fits]
        return study(sheet, all_, {"practice": practice})

    def compare(self, before: str, after: str) -> dict:
        one, two = self.study_of(before), self.study_of(after)
        for name, st in ((before, one), (after, two)):
            if not st.normal:
                raise ValueError(say("{job} has no approved normal repeat yet", job=name))
        return compare(one, two) | {"names": [before, after]}

    # ---- times from a stopwatch ----
    def add_stopwatch(self, job: str, name: str, text: str, who: str) -> int:
        """text: a CSV with one row for each repeat, and a column with the seconds of each step."""
        sheet = self.store.job(job)
        name = re.sub(r"[^\w .-]", "", name).strip()[:60]
        if not name:
            raise ValueError(say("give the stopwatch study a name"))
        rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter=(
            ";" if text.split("\n")[0].count(";") > text.split("\n")[0].count(",") else ",")))
        columns = {str(k): k for k in sheet.names} | {
            n.casefold(): k for k, n in sheet.names.items()}
        times = []
        for n, row in enumerate(rows, 2):
            one = {}
            for head, value in row.items():
                step = columns.get(str(head or "").strip().casefold())
                if step is None or not str(value or "").strip():
                    continue
                seconds = _seconds(value)
                if seconds is None:
                    raise ValueError(say("line {n}: {value} is no time in seconds", n=n,
                                         value=str(value)))
                one[step] = seconds
            if not sheet.required <= set(one):
                raise ValueError(say("line {n}: every step needs a column with its number or its "
                                     "name, and a time in seconds", n=n))
            times.append(one)
        if not times:
            raise ValueError(say("the file has no row with times"))
        return self.store.add_stopwatch(job, name, times, who)

    def stopwatches(self, job: str) -> list[dict]:
        return self.store.stopwatches(job)

    # ---- work that runs at the same time ----
    def side_by_side(self, job: str) -> dict | None:
        """The lanes of this job in one chart, or None if it has only one."""
        names = self.lanes(job)
        if len(names) < 2:
            return None
        sheets: dict[str, JobSheet] = {j: self.store.job(j) for j in names}
        return lanes_chart(sheets, {j: [c for c in self.cases(j) if c.repeat.kind == "normal"]
                                    for j in names})


def _plain(value):
    """Text that a spreadsheet would take for a formula gets a space in front."""
    return " " + value if isinstance(value, str) and value[:1] in "=+-@" else value


def _seconds(text) -> float | None:
    try:
        value = float(str(text).strip().replace(",", "."))
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def _from_watch(times: list[dict[int, float]]) -> list[Repeat]:
    out, at = [], 0.
    for one in times:
        start, ends = at, {}
        for k in sorted(one):
            at += one[k]
            ends[k] = at
        out.append(Repeat(start, ends))
    return out


__all__ = ["METHODS", "Sheets", "cases", "usual_paper"]
