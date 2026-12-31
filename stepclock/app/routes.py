"""What the page can ask for, one function for each topic. make_app in api.py puts them together."""
import functools
import io
import json
import tempfile
import zipfile
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from .. import __version__, full_version, place, share
from ..ask import settle
from ..features import weights as model_files
from ..ingest.cut import clip
from ..ingest.download import client
from ..ingest.prepare import Plan, from_text
from ..line import approve as approve_the_line
from ..line import book, of_content, save
from ..line import lines as saved_lines
from ..ready import change_needs
from ..recordings import described
from ..repeats import Repeat
from ..sheet import new as new_sheet
from ..two_people import look_again
from ..words import SPOKEN, about, day, languages, ones, say, texts
from . import pin
from .bodies import (
    Approval,
    Beside,
    ChangedVideo,
    Checked,
    Correction,
    Learn,
    Needs,
    NewEdge,
    NewLine,
    NewPin,
    NewRepeat,
    NewVideo,
    Parts,
    Paused,
    Rated,
    Rest,
    Review,
    Revision,
    Setting,
    Settings,
    Watched,
)
from .db import ENDED, as_repeat
from .house import fault_report as house_report
from .house import newer as look_for_newer
from .pdf import line_report
from .phone import Phone, qr
from .sheets import usual_paper
from .work import Work

NO_STORE = {"cache-control": "no-store"}     # no picture of a worker outside the data folder
MEDIA = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "pdf": "application/pdf", "csv": "text/csv; charset=utf-8", "json": "application/json",
         "html": "text/html; charset=utf-8", "txt": "text/plain; charset=utf-8"}


def _download(made: bytes, name: str, kind: str) -> Response:
    return Response(made, media_type=MEDIA[kind], headers={
        "content-disposition": f'attachment; filename="{name}"', **NO_STORE})

@functools.lru_cache(100)
def _clip(file: Path, made: int, at: float) -> bytes:
    """The seconds around an edge. Whoever asks again gets the same one. made: when the file was
    written, so that a new copy of the video gets new clips."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "clip.mp4"
        clip(file, out, at)
        return out.read_bytes()


Got = Literal["weights", "detector", "copies", "ffmpeg", "folder", "pack"]


def house(app: FastAPI, work: Work, phone: Phone):
    """The program itself: words, this computer, the phone, settings."""
    store = work.store

    @app.get("/about")
    def about_program():
        return {"program": "Stepclock", "version": full_version()}

    @app.get("/words")
    def every_language():
        return [about(la) for la in languages()]

    @app.get("/words/{language}")
    def one_language(language: str):
        if language not in languages():
            raise KeyError(say("no language {language}", language=language))
        return about(language) | {"texts": texts(language), "one": {
            k: {"gap": o["gap"], "text": o[language]} for k, o in ones().items()
            if language in o}}

    @app.get("/computer")
    def computer():
        """What is missing on this computer, for the page of someone who just installed it."""
        terms = model_files.TERMS.get(model_files.base(work.real or work.encoder), "")
        return [{"id": str(name), "name": name, "ok": bool(ok), "tell": text,
                 "terms": terms if name == "weights" else ""}
                for name, ok, text in work.computer()]

    @app.post("/computer/{what}")
    def get_it(what: Got, later: BackgroundTasks):
        """Download what is missing, or blur old copies again, on the order of the person."""
        if what == "folder":
            raise ValueError(say("name the new folder"))
        work.order(what)
        later.add_task(work.get, what, True)
        return work.getting[what]

    @app.get("/computer/{what}")
    def how_far(what: Got):
        return work.getting[what]

    @app.put("/folder")
    def other_folder(b: Setting, later: BackgroundTasks):
        """Copy the study into another folder, and open that one from the next start on."""
        place.fit(str(b.value or ""))
        work.order("folder")
        later.add_task(work.get, "folder", str(b.value))
        return work.getting["folder"]

    @app.post("/newer")
    def newer():
        """Is there a newer version? It asks GitHub, and only now."""
        try:
            with client() as web:
                return look_for_newer(web)
        except httpx.HTTPError as e:
            raise ValueError(say("GitHub did not answer. Try again later")) from e

    @app.get("/report.txt")
    def fault_report():
        """What happened, with versions and settings, for somebody who asks for help."""
        return _download(house_report(work).encode(), "stepclock-report.txt", "txt")

    @app.put("/pin")
    def change_pin(b: NewPin, x_pin: Annotated[str | None, Header()] = None):
        return {"tell": pin.change(store, x_pin, b.new, b.who), "pin": bool(b.new)}

    @app.get("/phone")
    def phone_info():
        return phone.info()

    @app.post("/phone")
    def phone_on():
        phone.start()
        return phone.info()

    @app.delete("/phone")
    def phone_off():
        phone.stop()
        return phone.info()

    @app.get("/phone/qr.svg")
    def phone_picture():
        info = phone.info()
        if not info["on"]:
            raise KeyError(say("the phone is not allowed at the moment"))
        return Response(qr(info["address"]), media_type="image/svg+xml",
                        headers={"cache-control": "no-store"})

    @app.get("/study")
    def study():
        """What the page shows around the videos: this program, and what has to be deleted soon."""
        soon = [r for r in store.retention() if r["status"] != "scheduled" or r["days"] <= 7]
        return {"version": __version__, "encoder": work.encoder, "folder": str(work.root),
                "name": work.root.name, "looking": work.real, "delete": soon,
                "keep_days": store.setting("keep_days", 30)}

    @app.put("/study/keep_days")
    def keep_days(b: Setting):
        if not isinstance(b.value, int) or not 1 <= b.value <= 3650:
            raise ValueError(say("write a number of days from 1 to 3650"))
        store.change_setting("keep_days", b.value, b.who)
        return {"keep_days": b.value}

    @app.post("/look-first")
    def look_first(later: BackgroundTasks, on: bool = True):
        """Try everything with the small built-in model, or go back to the real one."""
        work.look_first(on)
        later.add_task(work.go_on)
        return {"encoder": work.encoder, "looking": bool(work.real)}

    @app.post("/tour")
    def tour(later: BackgroundTasks):
        id_ = work.tour()
        later.add_task(work.prepare, id_)
        return {"video": id_}

    @app.get("/settings")
    def settings():
        own = work.root / "settings"
        return {"company": store.setting("company") or "", "paper": store.setting("paper") or "",
                "lines": store.setting("lines", 0), "lines_now": work.lines(),
                "usual_paper": usual_paper(), "logo": (own / "logo.png").exists(),
                "form": (own / "form.xlsx").exists(),
                "keep_days": store.setting("keep_days", 30), "pin": pin.is_set(store),
                "folder": str(work.root)}

    @app.put("/settings")
    def change_settings(b: Settings):
        for name in ("company", "paper", "lines"):
            if (value := getattr(b, name)) is not None:
                store.change_setting(name, value.strip() if isinstance(value, str) else value,
                                     b.who)
        return settings()

    @app.put("/settings/{what}")
    async def own_file(request: Request, what: Literal["logo", "form"], who: str):
        """The logo for the sheets, or an Excel form of the firm. An empty file removes it."""
        data = b""
        async for part in request.stream():
            data += part
            if len(data) > 5_000_000:
                raise ValueError(say("this file is larger than 5 MB"))
        work.keep_own(what, data, who)
        return settings()


def sharing(app: FastAPI, work: Work):
    """A study, a task or answers that go to another computer, and that come from one."""
    store = work.store

    @app.post("/study/pack")
    def pack_study(later: BackgroundTasks, videos: bool = True):
        """Begin one zip file with the whole study. GET /computer/pack tells how far it is."""
        work.order("pack")
        later.add_task(work.get, "pack", videos)
        return work.getting["pack"]

    @app.get("/study.zip")
    def packed(later: BackgroundTasks):
        file = work.packed()
        if work.getting["pack"]["state"] != "ready" or not file.exists():
            raise KeyError(say("pack the study first"))
        # It is a second copy of everything, so it goes as soon as the browser has it.
        later.add_task(file.unlink, missing_ok=True)
        return FileResponse(file, filename=f"{work.root.name}.zip", headers=NO_STORE)

    @app.get("/tables.zip")
    def every_table():
        """Everything that people entered, as CSV."""
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            for name, text in share.tables(store).items():
                z.writestr(f"{name}.csv", "\ufeff" + text)
            z.writestr("README.txt", share.README)
        return Response(f.getvalue(), media_type="application/zip", headers=NO_STORE | {
            "content-disposition": 'attachment; filename="tables.zip"'})

    @app.get("/jobs/{job}/task.zip")
    def task(job: str, video: int):
        """The video and the steps for a second labeller, without the answers of the first."""
        file = work.incoming / f"{uuid4().hex}.part"
        try:
            share.task(work, job, video, file)
            return Response(file.read_bytes(), media_type="application/zip", headers=NO_STORE | {
                "content-disposition": f'attachment; filename="{job}.task.zip"'})
        finally:
            file.unlink(missing_ok=True)

    @app.get("/jobs/{job}/answers.json")
    def answers(job: str):
        """What the second labeller sends back."""
        return _download(json.dumps(share.answers(store, job), ensure_ascii=False, indent=1
                                    ).encode(), f"{job}.answers.json", "json")

    @app.post("/answers")
    def take_answers(body: dict):
        return share.take_answers(store, body)

    @app.post("/study/unpack")
    async def unpack(request: Request, folder: str):
        """Open a packed study or a task in an empty folder. The program opens it from the next
        start on."""
        to, file = place.fit(folder), work.incoming / f"{uuid4().hex}.part"
        try:
            with file.open("xb") as f:
                async for part in request.stream():
                    f.write(part)
            await run_in_threadpool(share.open_either, file, to)
        finally:
            file.unlink(missing_ok=True)
        place.choose(to)
        return {"folder": str(to)}


def videos(app: FastAPI, work: Work):
    """Copies that arrive, and the videos of the study."""
    store = work.store

    @app.get("/files")
    def files():
        return work.waiting()

    @app.post("/files")
    async def bring_in(request: Request, name: str, later: BackgroundTasks, blur: bool = True,
                       more: bool = False, start: float = 0., end: float | None = None,
                       area: str = "", clock: float = 1., clock_day: str = ""):
        """The body is the video itself, written straight to disk because it can be large. What has
        to happen to it: see ingest/prepare.py. area: four percentages, such as 10,0,80,100."""
        plan = Plan(blur, more and blur, start, end, from_text(area) if area else None, clock,
                    clock_day)
        size = request.headers.get("content-length", "")
        if not size.isdigit():
            raise ValueError(say("the browser did not say how large the video is"))
        target = work.expect(name, size=int(size), plan=plan)
        copy = work.new_copy()
        try:
            with copy.open("xb") as f:
                async for part in request.stream():
                    f.write(part)
        except BaseException:           # also when the page is closed halfway
            copy.unlink(missing_ok=True)
            work.give_up(target)
            raise
        later.add_task(work.bring_in, copy, target, plan=plan)
        return {"name": target}

    @app.get("/files/{name}")
    def look(name: str):
        """To check the blurred copy for missed faces before it is added."""
        if name not in {f["name"] for f in work.waiting() if f["state"] == "ready"}:
            raise KeyError(say("no file {name}", name=name))
        return FileResponse(work.raw / name, media_type="video/mp4", headers=NO_STORE)

    @app.get("/files/{name}/seen")
    def seen(name: str):
        """Where faces are hidden, once a second, and what else a person has to look for."""
        return work.seen(name)

    @app.post("/files/{name}/checked")
    def checked(name: str, b: Checked):
        return work.checked(name, b.who, b.looked_for)

    @app.post("/files/join")
    def join(b: Parts):
        """One copy from the files that a camera cut its recording into."""
        return {"name": work.join(b.names)}

    @app.delete("/files/{name}")
    def discard(name: str):
        work.discard(name)
        return {"deleted": name}

    @app.post("/videos")
    def add_video(v: NewVideo, later: BackgroundTasks):
        given = v.model_dump(exclude={"path", "sure", "who"})
        given["facts"] = described(v.facts)
        settle(work.doubts(v.path, **given), v.sure)
        if v.sure:                      # somebody answered, and the study says who
            if not v.who.strip():
                raise ValueError(say("type your initials first, so later you know who decided"))
            given["facts"] |= {"agreed": ", ".join(v.sure), "agreed_by": v.who.strip()}
        id_ = work.add_now(v.path, **given)
        later.add_task(work.prepare, id_)
        return {"id": id_}

    @app.get("/videos/{id_}/score")
    def score(id_: int, job: str):
        """How well somebody labelled the made-up video, to practise."""
        return work.score(id_, job)

    @app.post("/videos/{id_}/spent")
    def spend(id_: int, job: str, seconds: Annotated[float, Query(gt=0, le=60)]):
        """The page counts the time in which somebody works on it. The number stays here."""
        store.video(id_), store.job(job)
        store.spend(job, id_, seconds)
        return work.spent(job)

    @app.get("/jobs/{name}/spent")
    def spent(name: str):
        """Minutes of a person, and what watching the same repeats with a stopwatch takes."""
        store.job(name)
        return work.spent(name)

    @app.post("/videos/{id_}/work/{what}")
    def work_on(id_: int, what: Literal["stop", "first", "go-on"], later: BackgroundTasks):
        """The long work on a video: stop it, take it before the others, or begin again."""
        store.video(id_)
        if what == "go-on":
            later.add_task(work.prepare, id_)
        else:
            (work.stop if what == "stop" else work.first)(id_)
        return {"state": work.state(id_)}

    @app.put("/videos/{id_}/beside")
    def beside(id_: int, b: Beside):
        """Show another camera of the same workplace next to this one while somebody labels."""
        if b.other is not None and store.video(b.other)["id"] == id_:
            raise ValueError(say("choose another video than this one"))
        return store.change_video(id_, b.who, facts={"beside": "" if b.other is None else {
            "video": b.other, "later": round(b.later, 3)}})

    @app.get("/videos")
    def videos():
        return [v | {"state": work.state(v["id"])} for v in store.videos()]

    @app.get("/videos/{id_}")
    def video(id_: int):
        return store.video(id_) | {"state": work.state(id_), "error": work.errors.get(id_),
                                   "expect": work.still(id_)}

    @app.patch("/videos/{id_}")
    def change_video(id_: int, b: ChangedVideo):
        new = b.model_dump(exclude={"who"}, exclude_none=True)
        if b.facts is not None:         # an emptied field has to go, so it is named as well
            new["facts"] = {k: "" for k in b.facts} | described(b.facts)
        return store.change_video(id_, b.who, **new)

    @app.delete("/videos/{id_}")
    def delete_video(id_: int, who: str, number: int):
        """number: typed again by the person, because nothing brings a deleted video back."""
        if number != id_:
            raise ValueError(say("type the number of the video to delete it"))
        return work.delete(id_, who)

    @app.get("/videos/{id_}/file")
    def file(id_: int):
        store.video(id_)
        if not work.proxy_file(id_).exists():
            raise KeyError(say("the small copy for the player is still being made"))
        return FileResponse(work.proxy_file(id_), media_type="video/mp4", headers=NO_STORE)


def jobs(app: FastAPI, work: Work):
    """Step sheets, learning, approvals, comparisons and the exam."""
    store = work.store

    @app.get("/jobs")
    def jobs():
        return [store.job(j).as_dict() | {"approved_by": store.approved_by(j)}
                for j in store.jobs()]

    @app.put("/jobs/{job}")
    def save_job(job: str, body: dict):
        sheet = new_sheet(body)
        if sheet.job != job:
            raise ValueError(say("the name in the address and in the sheet differ"))
        store.save_job(sheet)
        return sheet.as_dict()

    @app.patch("/jobs/{job}")
    def reword(job: str, body: dict, who: str):
        """Better words for the same steps, so the labels stay."""
        sheet = new_sheet(body)
        if sheet.job != job:
            raise ValueError(say("the name in the address and in the sheet differ"))
        store.reword(sheet, who)
        return sheet.as_dict()

    @app.delete("/jobs/{job}")
    def hide(job: str, who: str):
        store.hide_job(job, who)
        return {"hidden": job}

    @app.get("/jobs/{job}/videos")
    def shown_in(job: str):
        return work.shown_in(job)

    @app.post("/jobs/{job}/learn")
    def learn(job: str, body: Learn):
        return work.learn(job, body.method, body.rounds, body.videos)

    @app.get("/jobs/{job}/learn")
    def how_far_learning(job: str):
        return {"running": work.long.locked(), "share": work.learnt}

    @app.delete("/jobs/{job}/learn")
    def stop_learning(job: str):
        work.stop("learn")
        return how_far_learning(job)

    @app.post("/jobs/{job}/approve")
    def approve(job: str, body: Approval, x_pin: Annotated[str | None, Header()] = None):
        pin.ask(store, x_pin)
        work.approve(job, body.who, body.sure)
        return {"approved_by": store.approved_by(job)}

    @app.get("/jobs/{job}/approvals")
    def approvals(job: str):
        store.job(job)
        return [a | {"day": day(a["made"], minutes=True), "why": ENDED.get(a["why"], a["why"]),
                     "kept": bool(a["who"]) and work.approved_file(a, "pdf").exists()}
                for a in reversed(store.approvals(job))]

    @app.get("/jobs/{job}/approvals/{id_}.{kind}")
    def as_approved(job: str, id_: int, kind: Literal["pdf", "xlsx"]):
        """The sheet as it was on the day of its approval."""
        found = next((a for a in store.approvals(job) if a["id"] == id_ and a["who"]), None)
        file = found and work.approved_file(found, kind)
        if not file or not file.exists():
            raise KeyError(say("there is no sheet of this approval"))
        return FileResponse(file, filename=file.name, headers=NO_STORE)

    @app.get("/jobs/{job}/practice")
    def practice(job: str):
        p = work.practice(job)
        return p.as_dict() | {"who": p.who, "made": p.made, "said": p.said}

    @app.put("/jobs/{job}/practice")
    def rate(job: str, body: Rated):
        work.rate(job, body.entered, body.who)
        return practice(job)

    @app.post("/jobs/{job}/check")
    def check(job: str, body: Approval):
        return {"checked_by": work.check(job, body.who)}

    @app.put("/jobs/{job}/pictures")
    def pictures(job: str, b: Setting):
        work.show_cues(job, bool(b.value), b.who)
        return {"pictures": bool(b.value)}

    @app.get("/jobs/{job}/lanes")
    def lanes(job: str):
        """What runs at the same time as this job, in one chart."""
        return work.side_by_side(job)

    @app.get("/compare")
    def compare(before: str, after: str):
        return work.compare(before, after)

    @app.get("/jobs/{job}/stopwatch")
    def stopwatches(job: str):
        return [{k: w[k] for k in ("name", "who")} | {
            "day": day(w["made"]), "repeats": len(w["times"])} for w in work.stopwatches(job)]

    @app.post("/jobs/{job}/stopwatch")
    def add_stopwatch(job: str, b: Watched):
        return {"id": work.add_stopwatch(job, b.name, b.text, b.who)}

    @app.get("/find/{mark}")
    def find(mark: str):
        """Which state of the study a printed sheet stands for."""
        return work.find(mark)

    @app.get("/jobs/{job}/ready")
    def ready(job: str):
        return work.ready(job)

    @app.put("/jobs/{job}/needs")
    def change_need(job: str, b: Needs):
        """Fewer or more repeats for the first test. The report says so when they are fewer."""
        return change_needs(work, job, b.model_dump(exclude={"who"}), b.who)

    @app.post("/jobs/{job}/exam")
    def exam(job: str, x_pin: Annotated[str | None, Header()] = None):
        """Opens once, and only when the ready list is complete."""
        pin.ask(store, x_pin)
        return {"report": work.exam(job, language=SPOKEN.get())}

    @app.get("/jobs/{job}/exam")
    def exam_report(job: str):
        return {"report": work.exam_report(job)}

    @app.get("/jobs/{job}/summary")
    def summary(job: str):
        return work.summary(job)


def lines(app: FastAPI, work: Work):
    """Several jobs as the stations of one line."""
    store = work.store

    @app.get("/lines")
    def lines():
        return [{k: r[k] for k in ("id", "name", "who", "approved_by")}
                | {"day": day(r["made"]), "content": r["content"]} for r in saved_lines(work)]

    @app.post("/lines/try")
    def try_line(content: dict):
        """The numbers of a line that nobody has saved yet."""
        return of_content(work, content)

    @app.put("/lines/{name}")
    def save_line(name: str, b: NewLine):
        return {"id": save(work, name, b.content, b.who)}

    @app.post("/lines/{name}/approve")
    def approve_line(name: str, b: Approval, x_pin: Annotated[str | None, Header()] = None):
        pin.ask(store, x_pin)
        approve_the_line(work, name, b.who)
        return {"approved_by": b.who}

    def _line(name: str) -> dict:
        found = next((r for r in saved_lines(work) if r["name"] == name), None)
        if not found:
            raise KeyError(say("no line {name}", name=name))
        return found

    @app.get("/lines/{name}.{kind}")
    def line_file(name: str, kind: Literal["xlsx", "pdf"]):
        r = _line(name)
        b = of_content(work, r["content"]) | {"name": name, "approved_by": r["approved_by"]}
        if kind == "pdf":
            made = line_report(b, SPOKEN.get(), store.setting("paper") or usual_paper(),
                               store.setting("company"))
        else:
            f = io.BytesIO()
            book(b, SPOKEN.get()).save(f)
            made = f.getvalue()
        return _download(made, f"line.{kind}", kind)


def repeats(app: FastAPI, work: Work):
    """Labels and guesses: repeats, edges, pauses."""
    store = work.store

    @app.get("/videos/{id_}/repeats")
    def repeats(id_: int, job: str, blind: bool = False, round: int = 1):
        """blind hides everything that a model guessed. The labelling page always asks for that."""
        out = []
        for row in store.rows(id_, job, round=round, source="person" if blind else None):
            n, r = row["id"], as_repeat(row)
            out.append({"id": n, "start": r.start, "end": r.end, "kind": r.kind,
                        "reason": row["reason"], "split": row["split"], "source": row["source"],
                        "approved": bool(row["approved"]), "asks": row["asks"],
                        "note": row["note"], "setup": bool(row["setup"]), "pauses": r.pauses,
                        "edges": [{k: e[k] for k in ("id", "step", "seconds", "doubt", "source")}
                                  for e in row["edges"]]})
        return out

    @app.get("/videos/{id_}/look-again")
    def again(id_: int, job: str, round: Annotated[int, Query(ge=1, le=2)]):
        """Where the two people who labelled the exam are far apart. It gives no answer away."""
        return look_again(store, job, id_, round)

    @app.post("/videos/{id_}/repeats")
    def add_repeat(id_: int, b: NewRepeat):
        store.video(id_)
        r = Repeat(b.start, b.ends, b.kind)
        settle(work.doubts_about(id_, b.job, r) if b.ends else [], b.sure)
        return {"id": store.add_repeat(id_, b.job, r, split=b.split, who=b.who, round=b.round,
                                       reason=b.reason)}

    @app.get("/videos/{id_}/likely")
    def likely(id_: int, job: str, after: float = 0):
        return {"at": work.likely(id_, job, after)}

    @app.post("/videos/{id_}/accept-rest")
    def accept_rest(id_: int, b: Rest):
        return work.accept_rest(id_, b.job, b.who, b.sure)

    @app.patch("/repeats/{id_}")
    def review(id_: int, b: Review):
        store.review(id_, approved=None if b.approved is None else int(b.approved), kind=b.kind,
                     reason=b.reason, note=b.note, who=b.who)
        if b.setup is not None:
            store.set_setup(id_, b.setup, b.who)
        return store.repeat_row(id_)

    @app.put("/repeats/{id_}/pauses")
    def pauses(id_: int, b: Paused):
        store.set_pauses(id_, b.pauses, b.who)
        return {"pauses": b.pauses}

    @app.delete("/repeats/{id_}")
    def remove(id_: int, who: str = ""):
        store.remove_repeat(id_, who or None)
        return {"removed": id_}

    @app.post("/repeats/{id_}/restore")
    def restore(id_: int, b: Approval):
        store.restore(id_, b.who)
        return {"restored": id_}

    @app.post("/repeats/{id_}/revise")
    def revise(id_: int, b: Revision):
        return {"proposals": store.revise_guess(id_, b.who, b.at)}

    @app.post("/repeats/{id_}/join")
    def join(id_: int, b: Approval):
        return {"proposals": store.join(id_, b.who)}

    @app.post("/repeats/{id_}/edges")
    def add_edge(id_: int, b: NewEdge):
        return {"id": store.add_edge(id_, b.step, b.seconds, b.who)}

    @app.get("/edges/{id_}/history")
    def history(id_: int):
        e = store.edge(id_)
        return [{k: h[k] for k in ("id", "seconds", "source", "who", "account", "made")}
                | {"day": day(h["made"], minutes=True)}
                for h in store.history(e["repeat"], e["step"])]

    @app.patch("/edges/{id_}")
    def correct(id_: int, b: Correction):
        e = store.edge(store.correct(id_, b.seconds, b.who))
        return {"id": e["id"], "history": history(e["id"])}

    @app.get("/jobs/{job}/clip/{edge}")
    def edge_clip(job: str, edge: int):
        e = store.edge(edge)
        r = store.repeat_row(e["repeat"])
        if r["job"] != job:
            raise KeyError(say("no edge {edge} in {job}", edge=edge, job=job))
        file = work.proxy_file(r["video"])
        return Response(_clip(file, file.stat().st_mtime_ns, e["seconds"]),
                        media_type="video/mp4", headers=NO_STORE)


def sheets(app: FastAPI, work: Work):
    """Every file that a person can take along."""
    store = work.store

    @app.get("/jobs/{job}/sheet.xlsx")
    def sheet(job: str):
        f = io.BytesIO()
        work.workbook(job, SPOKEN.get()).save(f)
        return _gone_out(job, f.getvalue(), "xlsx")

    @app.get("/jobs/{job}/form.xlsx")
    def form(job: str):
        """The Excel form of the firm, filled with the times of this job."""
        file = work.root / "settings" / "form.xlsx"
        if not file.exists():
            raise KeyError(say("there is no form of your own yet. Bring one in under Settings"))
        f = io.BytesIO()
        work.fill_form(job, file).save(f)
        return _gone_out(job, f.getvalue(), "xlsx")

    @app.get("/jobs/{job}/times.{kind}")
    def data(job: str, kind: Literal["csv", "json"]):
        """For planning and ERP programs. docs/FILES.md describes both files."""
        made = (work.as_csv(job) if kind == "csv"
                else json.dumps(work.as_data(job), ensure_ascii=False, indent=1))
        return _gone_out(job, made.encode("utf-8-sig" if kind == "csv" else "utf-8"), kind)

    def _gone_out(job: str, made: bytes, kind: str):
        name = work.file_name(job, kind)
        store.note("export", job, None, new={"file": name, "mark": work.mark(job)})
        return _download(made, name, kind)

    @app.get("/jobs/{job}/sheet.pdf")
    def pdf(job: str):
        return _gone_out(job, work.pdf(job, SPOKEN.get()), "pdf")

    @app.get("/jobs/{job}/sheet.html")
    def readable(job: str):
        """The same sheet for a screen reader."""
        return _gone_out(job, work.readable(job, SPOKEN.get()).encode(), "html")

    @app.get("/jobs/{job}/preview.pdf")
    def preview(job: str):
        """To look at before the approval. It opens inside the page and saves no file."""
        return Response(work.pdf(job, SPOKEN.get()), media_type="application/pdf", headers={
            "content-disposition": "inline", **NO_STORE,
            "content-security-policy": "default-src 'self'; frame-ancestors 'self'"})
