"""The web server for one person on one laptop. It only answers this computer."""
import mimetypes
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Thread

from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..ask import Question
from ..words import SPOKEN, Listed, known, say, tell, why
from . import diary, routes
from .bodies import _misfit
from .guard import HEADERS, detail, from_elsewhere, is_key
from .phone import Phone
from .pin import PinNeeded
from .work import Work

STATIC = Path(__file__).parent / "static"
# Some Windows machines say that .js is plain text, and then the browser refuses to run it.
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/javascript", ".js")


class Told(JSONResponse):
    """An answer in the language of the page that asked. The cookie of the page names it."""
    def render(self, content) -> bytes:
        return super().render(tell(content, SPOKEN.get()))


def _route(request) -> str:
    """The address as it stands in the code, without the names that somebody chose."""
    route = request.scope.get("route")
    return f"{request.method} {getattr(route, 'path', 'unknown')}"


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
            try:
                r = await answer(request)
            except Exception as e:      # the page shows a code, and the diary says where
                diary.error(e, _route(request))
                raise
            if r.status_code >= 500:
                diary.write("answer", status=r.status_code, route=_route(request))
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
    phone = Phone(work)
    work.clear_incoming()

    @app.exception_handler(PinNeeded)
    async def locked(_, e):
        return Told({"detail": why(e), "pin": True}, 403)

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

    routes.house(app, work, phone)
    for topic in (routes.sharing, routes.videos, routes.jobs, routes.lines, routes.repeats,
                  routes.sheets):
        topic(app, work)

    @app.get("/")
    def page():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
