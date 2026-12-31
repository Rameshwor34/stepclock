"""The web server for one person on one laptop. It only answers this computer."""
import io
import json
import mimetypes
import tempfile
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Thread
from typing import Annotated, Literal

from fastapi import BackgroundTasks, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .. import __version__
from ..ask import Question, settle
from ..ingest.cut import clip
from ..line import approve as approve_the_line
from ..line import book, of_content, save
from ..line import lines as saved_lines
from ..ready import change_needs
from ..recordings import described
from ..repeats import Repeat
from ..sheet import parse
from ..two_people import look_again
from ..words import SPOKEN, Listed, Said, about, day, known, languages, say, tell, texts, why
from .db import ENDED, as_repeat
from .guard import HEADERS, detail, from_elsewhere, is_key
from .pdf import line_report
from .phone import Phone, qr
from .sheets import usual_paper
from .work import Work

STATIC = Path(__file__).parent / "static"
NO_STORE = {"cache-control": "no-store"}     # no picture of a worker outside the data folder
# Some Windows machines say that .js is plain text, and then the browser refuses to run it.
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/javascript", ".js")


MEDIA = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "pdf": "application/pdf", "csv": "text/csv; charset=utf-8", "json": "application/json",
         "html": "text/html; charset=utf-8"}


def _download(made: bytes, name: str, kind: str) -> Response:
    return Response(made, media_type=MEDIA[kind], headers={
        "content-disposition": f'attachment; filename="{name}"', **NO_STORE})


class Told(JSONResponse):
    """An answer in the language of the page that asked. The cookie of the page names it."""
    def render(self, content) -> bytes:
        return super().render(tell(content, SPOKEN.get()))


class Answered(BaseModel):
    """sure: the questions to which the person said yes. See ask.py."""
    sure: list[str] = []


class NewVideo(Answered):
    path: str
    consent: str
    camera: Literal["head", "fixed"]
    factory: str
    worker: str
    delete_after: str | None = None
    facts: dict[str, str] = {}
    who: str = ""


class ChangedVideo(BaseModel):
    who: str = Field(min_length=1)
    consent: str | None = None
    camera: Literal["head", "fixed"] | None = None
    factory: str | None = None
    worker: str | None = None
    delete_after: str | None = None
    facts: dict[str, str] | None = None


class NewRepeat(Answered):
    job: str
    start: float
    ends: dict[int, float]
    who: str = Field(min_length=1)
    split: Literal["learn", "tune", "exam", "work"] = "work"
    kind: Literal["normal", "odd", "unfinished"] = "normal"
    reason: str | None = None
    round: Literal[1, 2] = 1


class Learn(BaseModel):
    method: Literal["step model", "matching"] | None = None     # None: what the exam tested
    rounds: int = Field(300, ge=1, le=5000)
    videos: list[int] | None = None         # the ones that show this job


class Correction(BaseModel):
    seconds: float
    who: str = Field(min_length=1)


class Review(BaseModel):
    approved: bool | None = None
    kind: Literal["normal", "odd", "unfinished"] | None = None
    reason: str | None = None
    note: str | None = Field(None, max_length=300)
    setup: bool | None = None               # one of the first pieces after a change
    who: str = Field(min_length=1)


class Approval(Answered):
    who: str = Field(min_length=1)


class Setting(Approval):
    value: int | float | str | None


class Rated(Approval):
    entered: dict


class Watched(Approval):
    name: str = Field(max_length=80)
    text: str = Field(max_length=2_000_000)     # the CSV with the times


class NewLine(Approval):
    content: dict


class Paused(Approval):
    pauses: list[tuple[float, float]]


class Needs(Approval):
    learn: int
    tune: int
    exam: int
    second: int


class Settings(Approval):
    company: str | None = Field(None, max_length=80)
    paper: Literal["", "a4", "letter"] | None = None


class Revision(Approval):
    at: float | None = None


class NewEdge(Approval):
    step: int
    seconds: float


class Rest(Approval):
    job: str


# What the fields of a request are called on the page.
FIELDS = {"consent": say("Number of the consent"), "camera": say("Camera"),
          "factory": say("Factory code"), "worker": say("Worker code"),
          "delete_after": say("Agreed deletion date"), "path": say("Copy"),
          "who": say("Your initials"), "seconds": say("Time"), "rounds": say("Training rounds"),
          "note": say("Remark"), "round": say("Labelling"), "value": say("Value")}


def _misfit(e) -> Said:
    """One wrong field in words. pydantic says it for programmers, and only in English."""
    name = next((str(part) for part in reversed(e["loc"]) if isinstance(part, str)), "")
    field, kind, limits = FIELDS.get(name, name), e["type"], e.get("ctx", {})
    if kind == "missing" or kind == "string_too_short" or (kind.endswith("_type")
                                                           and e.get("input") is None):
        return say("{field}: this is empty", field=field)
    if kind == "string_too_long":
        return say("{field}: at most {n} letters fit here", field=field, n=limits["max_length"])
    if kind.startswith(("float", "int")):
        return say("{field}: write a number", field=field)
    return say("{field}: this does not fit here", field=field)


def make_app(work: Work, key: str | None = None) -> FastAPI:
    """key: what a browser has to know. Other programs and accounts on this computer can reach the
    server too, and they do not know it. None: open to all of them, only for a made-up study."""
    @asynccontextmanager
    async def goes_on(_):
        Thread(target=work.go_on, daemon=True).start()
        yield

    changes = Counter[str]()

    # Without the usual help pages: they load their code from the internet.
    app = FastAPI(title="Stepclock", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=goes_on, default_response_class=Told)

    @app.middleware("http")
    async def guard(request, answer):
        """Some orders need no body, such as opening the exam. A browser lets any web page send
        those to this computer, so the server has to refuse them itself."""
        SPOKEN.set(known(request.cookies.get("language")))
        cookie = f"stepclock-{request.url.port or 80}"      # two studies can be open at once
        path = request.url.path
        if key and path == "/" and is_key(request.query_params.get("key"), key):
            # Another address, so that the key does not stay in sight.
            r: Response = RedirectResponse("/", 303)
            r.set_cookie(cookie, key, httponly=True, samesite="strict")
        elif key and path != "/about" and not (is_key(request.cookies.get(cookie), key)
                                               or is_key(request.headers.get("x-key"), key)):
            text = say("This page belongs to an earlier start, or it was opened without its key. "
                       "Open Stepclock again")
            r = (Response(tell(text, SPOKEN.get()), 403, media_type="text/plain") if path == "/"
                 else Response(detail(text), 403, media_type="application/json"))
        elif request.method not in ("GET", "HEAD") and from_elsewhere(request):
            r = Response(detail(say("this came from another site, so nothing was done")), 403,
                         media_type="application/json")
        else:
            r = await answer(request)
        for name, value in HEADERS.items():
            r.headers.setdefault(name, value)      # the preview says itself who may frame it
        page = request.headers.get("x-page", "")
        if request.method not in ("GET", "HEAD") and r.status_code < 300:
            changes[page] += 1
        # How much the other windows changed, so that a page knows when it shows something old.
        r.headers["x-others"] = str(sum(changes.values()) - changes[page])
        return r

    # A page on the internet must not reach this server through a trick with its own address.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    store, phone = work.store, Phone(work)
    work.clear_incoming()

    @app.exception_handler(ValueError)
    async def bad(_, e):
        return Response(detail(e), 400, media_type="application/json")

    @app.exception_handler(RequestValidationError)
    async def misfit(_, e):
        return Told({"detail": Listed([_misfit(x) for x in e.errors()[:5]], ". ")}, 422)

    @app.exception_handler(Question)
    async def unsure(_, e):
        return Told({"detail": why(e), "ask": [{"id": n, "text": t} for n, t in e.items]}, 409)

    @app.exception_handler(KeyError)
    async def missing(_, e):
        return Response(detail(e), 404, media_type="application/json")

    @app.get("/about")
    def about_program():
        return {"program": "Stepclock", "version": __version__}

    @app.get("/words")
    def every_language():
        return [about(la) for la in languages()]

    @app.get("/words/{language}")
    def one_language(language: str):
        if language not in languages():
            raise KeyError(say("no language {language}", language=language))
        return about(language) | {"texts": texts(language)}

    @app.get("/computer")
    def computer():
        """What is missing on this computer, for the page of someone who just installed it."""
        return [{"id": str(name), "name": name, "ok": bool(ok), "tell": text}
                for name, ok, text in work.computer()]

    @app.post("/computer/{what}")
    def get_it(what: Literal["weights", "detector", "copies"], later: BackgroundTasks):
        """Download what is missing, or blur old copies again, on the order of the person."""
        work.order(what)
        later.add_task(work.get, what)
        return work.getting[what]

    @app.get("/computer/{what}")
    def how_far(what: Literal["weights", "detector", "copies"]):
        return work.getting[what]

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

    @app.get("/files")
    def files():
        return work.waiting()

    @app.post("/files")
    async def bring_in(request: Request, name: str, later: BackgroundTasks, blur: bool = True):
        """The body is the video itself, written straight to disk because it can be large."""
        size = request.headers.get("content-length", "")
        if not size.isdigit():
            raise ValueError(say("the browser did not say how large the video is"))
        target = work.expect(name, blur, int(size))
        copy = work.new_copy()
        try:
            with copy.open("xb") as f:
                async for part in request.stream():
                    f.write(part)
        except BaseException:           # also when the page is closed halfway
            copy.unlink(missing_ok=True)
            work.give_up(target)
            raise
        later.add_task(work.bring_in, copy, target, blur)
        return {"name": target}

    @app.get("/files/{name}")
    def look(name: str):
        """To check the blurred copy for missed faces before it is added."""
        if name not in {f["name"] for f in work.waiting() if f["state"] == "ready"}:
            raise KeyError(say("no file {name}", name=name))
        return FileResponse(work.raw / name, media_type="video/mp4", headers=NO_STORE)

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
        id_ = work.add(v.path, **given)
        later.add_task(work.try_features, id_)
        return {"id": id_}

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

    @app.get("/study")
    def study():
        """What the page shows around the videos: this program, and what has to be deleted soon."""
        soon = [r for r in store.retention() if r["status"] != "scheduled" or r["days"] <= 7]
        return {"version": __version__, "encoder": work.encoder, "folder": str(work.root),
                "name": work.root.name, "delete": soon, "keep_days": store.setting("keep_days", 30)}

    @app.put("/study/keep_days")
    def keep_days(b: Setting):
        if not isinstance(b.value, int) or not 1 <= b.value <= 3650:
            raise ValueError(say("write a number of days from 1 to 3650"))
        store.change_setting("keep_days", b.value, b.who)
        return {"keep_days": b.value}

    @app.post("/tour")
    def tour(later: BackgroundTasks):
        id_ = work.tour()
        later.add_task(work.try_features, id_)
        return {"video": id_}

    @app.get("/settings")
    def settings():
        own = work.root / "settings"
        return {"company": store.setting("company") or "", "paper": store.setting("paper") or "",
                "usual_paper": usual_paper(), "logo": (own / "logo.png").exists(),
                "form": (own / "form.xlsx").exists(),
                "keep_days": store.setting("keep_days", 30)}

    @app.put("/settings")
    def change_settings(b: Settings):
        for name in ("company", "paper"):
            if (value := getattr(b, name)) is not None:
                store.change_setting(name, value.strip(), b.who)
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

    @app.get("/videos/{id_}/file")
    def file(id_: int):
        store.video(id_)
        return FileResponse(work.proxy_file(id_), media_type="video/mp4", headers=NO_STORE)

    @app.get("/jobs")
    def jobs():
        return [store.job(j).as_dict() | {"approved_by": store.approved_by(j)}
                for j in store.jobs()]

    @app.put("/jobs/{job}")
    def save_job(job: str, body: dict):
        sheet = parse(body)
        if sheet.job != job:
            raise ValueError(say("the name in the address and in the sheet differ"))
        store.save_job(sheet)
        return sheet.as_dict()

    @app.patch("/jobs/{job}")
    def reword(job: str, body: dict, who: str):
        """Better words for the same steps, so the labels stay."""
        sheet = parse(body)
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

    @app.post("/jobs/{job}/approve")
    def approve(job: str, body: Approval):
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
    def approve_line(name: str, b: Approval):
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
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "clip.mp4"
            clip(work.proxy_file(r["video"]), out, e["seconds"])
            return Response(out.read_bytes(), media_type="video/mp4", headers=NO_STORE)

    @app.get("/jobs/{job}/ready")
    def ready(job: str):
        return work.ready(job)

    @app.put("/jobs/{job}/needs")
    def change_need(job: str, b: Needs):
        """Fewer or more repeats for the first test. The report says so when they are fewer."""
        return change_needs(work, job, b.model_dump(exclude={"who"}), b.who)

    @app.post("/jobs/{job}/exam")
    def exam(job: str):
        """Opens once, and only when the ready list is complete."""
        return {"report": work.exam(job, language=SPOKEN.get())}

    @app.get("/jobs/{job}/exam")
    def exam_report(job: str):
        return {"report": work.exam_report(job)}

    @app.get("/jobs/{job}/summary")
    def summary(job: str):
        return work.summary(job)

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

    @app.get("/")
    def page():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
