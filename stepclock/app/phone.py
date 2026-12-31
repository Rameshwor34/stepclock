"""Let a phone on the same Wi-Fi send a video to this laptop. Off until a person turns it on.

This is a second, tiny server. It can take a video and say how far it is, and it knows nothing
about the study. A visitor needs the code from the picture on the laptop's screen. The line is
encrypted with a certificate that this program makes for itself, so the phone warns once.
"""
import ipaddress
import secrets
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi import BackgroundTasks, FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..words import SPOKEN, about, known, languages, say, tell, texts
from .guard import HEADERS, detail, from_elsewhere

STATIC = Path(__file__).parent / "static"
OPEN = {"/": "phone.html", "/phone.mjs": "phone.mjs", "/sender.mjs": "sender.mjs",
        "/words.mjs": "words.mjs", "/style.css": "style.css"}
PART = 8 * 1024 * 1024          # the most that one request may carry
IDLE = 30 * 60                  # seconds without a visit, then it turns itself off
SILENT = 60                     # seconds without a part, then the name of a video is free again
AT_ONCE = 2                     # videos that may arrive at the same time
GUESSES = 20                    # wrong codes, then it turns itself off
PORT = 8322


class Begin(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    size: int = Field(gt=0)


def own_address() -> str:
    """The address of this laptop in the local network. Nothing is sent to find it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))             # an address that nobody has
            return s.getsockname()[0]
        except OSError:
            raise ValueError(say("this laptop is in no network. Connect it to Wi-Fi first")
                             ) from None


def certificate(host: str) -> tuple[bytes, bytes]:
    """A key and a certificate for this address, good for one day."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Stepclock on this laptop")])
    now = datetime.now(UTC)
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address(host))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                           critical=False)              # iPhones ask for this
            .sign(key, hashes.SHA256()))
    return (made.public_bytes(serialization.Encoding.PEM),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()))


class Phone:
    """What is going on between this laptop and one phone."""
    def __init__(self, work):
        self.work, self.server, self.thread = work, None, None
        self.host, self.port, self.certificate = "", 0, ""
        self.lock, self.why = threading.RLock(), ""     # why: it turned itself off
        self.forget()

    def forget(self):
        """A new code, and no transfer that was begun with the old one."""
        self.code, self.wrong = secrets.token_urlsafe(16), 0
        self.transfers: dict[str, dict] = {}
        self.touch()

    def touch(self):
        self.last = time.monotonic()

    def forgotten(self) -> bool:
        busy = any(self.state(i)["state"] == "blurring" for i in self.transfers)
        return not busy and time.monotonic() - self.last > IDLE

    # ---- one video ----
    def begin(self, name: str, size: int) -> str:
        with self.lock:
            self._drop_silent()
            if sum(not t["whole"] for t in self.transfers.values()) >= AT_ONCE:
                raise ValueError(say("two videos are arriving already. Wait until one is done"))
            target = self.work.expect(name, True, size)
            id_, copy = uuid4().hex, self.work.new_copy()
            copy.touch()
            self.transfers[id_] = {"target": target, "copy": copy, "size": size, "whole": False,
                                   "last": time.monotonic()}
            return id_

    def _drop(self, id_: str):
        """Half a video, with faces."""
        t = self.transfers.pop(id_)
        t["copy"].unlink(missing_ok=True)
        self.work.give_up(t["target"])

    def _drop_silent(self):
        """A phone that left halfway must not keep the name and the place for the next try."""
        now = time.monotonic()
        for id_ in [i for i, t in self.transfers.items()
                    if not t["whole"] and now - t["last"] > SILENT]:
            self._drop(id_)

    def guessed(self):
        """Somebody without the code asked for something."""
        with self.lock:
            self.wrong += 1
            if self.wrong == GUESSES and self.server:
                self.why = say("It turned itself off, because something on this network sent "
                               "{n} wrong codes", n=GUESSES)
                # Not from here: this very server has to end first.
                threading.Thread(target=self.stop, daemon=True).start()

    def transfer(self, id_: str) -> dict:
        if id_ not in self.transfers:
            raise KeyError(say("no such transfer. Choose the video again"))
        return self.transfers[id_]

    def add(self, id_: str, at: int, data: bytes) -> tuple[bool, int]:
        """(was it the right place, how much is here now). A part counts once, also if resent."""
        with self.lock:
            t = self.transfer(id_)
            t["last"] = time.monotonic()
            here = t["copy"].stat().st_size if not t["whole"] else t["size"]
            if at != here:
                return False, here
            if here + len(data) > t["size"]:
                raise ValueError(say("this is more than the phone announced"))
            with t["copy"].open("ab") as f:
                f.write(data)
            return True, here + len(data)

    def finish(self, id_: str) -> dict:
        with self.lock:
            t = self.transfer(id_)
            if not t["whole"] and t["copy"].stat().st_size != t["size"]:
                raise ValueError(say("the video is not complete yet"))
            first, t["whole"] = not t["whole"], True
            if first:
                self.work.arriving[t["target"]] = ("blurring", say("copying"))
            return t | {"first": first}

    def state(self, id_: str) -> dict:
        state, tell = self.work.arriving.get(self.transfer(id_)["target"], ("ready", ""))
        return {"state": state, "tell": tell}

    # ---- on and off ----
    def start(self):
        with self.lock:
            if self.server:
                return
            self.why = ""
            self.host = own_address()
            cert, key = certificate(self.host)
            self.certificate = cert.decode()
            with TemporaryDirectory() as d:         # the server reads both files only once
                files = Path(d) / "cert.pem", Path(d) / "key.pem"
                files[0].write_bytes(cert)
                files[1].write_bytes(key)
                config = uvicorn.Config(phone_app(self), host=self.host, log_level="warning",
                                        ssl_certfile=str(files[0]), ssl_keyfile=str(files[1]))
                config.load()
            listen = self._listen()
            self.port = listen.getsockname()[1]
            self.touch()
            self.server = uvicorn.Server(config)
            self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [listen]},
                                           daemon=True)
            self.thread.start()
            threading.Thread(target=self._watch, args=(self.server,), daemon=True).start()

    def _listen(self) -> socket.socket:
        for port in (PORT, 0):                      # 0: any free one
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind((self.host, port))
                return s
            except OSError:
                s.close()
        raise ValueError(say("no port is free for the phone"))

    def _watch(self, server):
        while self.server is server:
            if self.forgotten():
                self.stop()
            time.sleep(5)

    def stop(self):
        with self.lock:
            server, thread, self.server, self.thread = self.server, self.thread, None, None
            for id_ in [i for i, t in self.transfers.items() if not t["whole"]]:
                self._drop(id_)
            self.forget()
        if server and thread:
            server.should_exit = True
            thread.join(10)

    def info(self) -> dict:
        if not self.server:
            return {"on": False} | ({"why": self.why} if self.why else {})
        return {"on": True, "address": f"https://{self.host}:{self.port}/#{self.code}",
                "certificate": self.certificate, "fingerprint": fingerprint(self.certificate)}


def fingerprint(certificate: str) -> str:
    """The way phones and browsers write it, so that two people can compare it."""
    return x509.load_pem_x509_certificate(certificate.encode()).fingerprint(
        hashes.SHA256()).hex(":").upper()


def qr(text: str) -> str:
    """The address as a picture for the camera of a phone."""
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
    code = QRCode(None, QRErrorCorrectLevel.M)
    code.addData(text)
    code.make()
    n = code.getModuleCount()
    dark = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y in range(n) for x in range(n)
                   if code.isDark(y, x))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n + 8} {n + 8}" '
            'shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="#fff"/><path fill="#000" d="{dark}"/></svg>')


def phone_app(phone: Phone) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, answer):
        given = request.headers.get("x-code", "")
        SPOKEN.set(known(request.cookies.get("language")))
        free = request.url.path in OPEN or request.url.path.startswith("/words")
        if not free and not secrets.compare_digest(
                given.encode(), phone.code.encode()):
            if given:                               # a browser asks for its own icon without one
                phone.guessed()
            r = Response(detail(say("Scan the picture on the laptop again")), 403,
                         media_type="application/json")
        elif request.method not in ("GET", "HEAD") and from_elsewhere(request):
            r = Response(detail(say("this came from another site, so nothing was done")), 403,
                         media_type="application/json")
        else:
            if not free:
                phone.touch()
            r = await answer(request)
        r.headers.update(HEADERS | {"cache-control": "no-store"})
        return r

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[phone.host])

    @app.exception_handler(ValueError)
    async def bad(_, e):
        return Response(detail(e), 400, media_type="application/json")

    @app.exception_handler(KeyError)
    async def missing(_, e):
        return Response(detail(e), 404, media_type="application/json")

    def give(name: str):
        # Without arguments, because FastAPI would take any argument from the address.
        return lambda: FileResponse(STATIC / name)

    for address, name in OPEN.items():
        app.get(address)(give(name))

    @app.get("/words")
    def every_language():
        return [about(la) for la in languages()]

    @app.get("/words/{language}")
    def one_language(language: str):
        return about(known(language)) | {"texts": texts(known(language))}

    @app.post("/begin")
    def begin(b: Begin):
        return {"id": phone.begin(b.name, b.size)}

    @app.put("/part/{id_}")
    async def part(id_: str, at: int, request: Request):
        data = bytearray()
        async for piece in request.stream():
            data += piece
            if len(data) > PART:
                raise ValueError(say("this part is too large"))
        right, here = phone.add(id_, at, bytes(data))
        return JSONResponse({"at": here}, 200 if right else 409)

    @app.post("/done/{id_}")
    def done(id_: str, later: BackgroundTasks):
        t = phone.finish(id_)
        if t["first"]:                              # the phone may ask twice
            later.add_task(phone.work.bring_in, t["copy"], t["target"], True)
        return {"name": t["target"]}

    @app.get("/state/{id_}")
    def state(id_: str):
        return tell(phone.state(id_), SPOKEN.get())

    return app
