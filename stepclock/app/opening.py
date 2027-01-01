"""The first thing people see: a window that says what Stepclock is doing while it loads.

Loading PyTorch takes many seconds, most of all the first time. This file loads nothing slow, so
the window is there at once. Then it loads the program next to it and turns into the real page.
"""
import json
import os
import secrets
import socket
import threading
from contextlib import suppress
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from ..words import of_computer, say, tell
from . import window

PAGE = """<!doctype html><meta charset="utf-8"><title>Stepclock</title><style>
:root { color-scheme: light dark }
body { font: 16px/1.5 "Segoe UI", system-ui, sans-serif; display: grid; place-content: center;
  height: 100vh; margin: 0; text-align: center; color: #163648; background: #fafbf8 }
@media (prefers-color-scheme: dark) { body { color: #e4ecea; background: #13201f } }
progress { width: 18rem; accent-color: #00574d }
</style><h1>Stepclock</h1><p id="now" role="status">Starting</p><progress></progress>"""


# For this computer only. The proxy of a firm cannot know it, and must not get the key of the page.
_ask_here = build_opener(ProxyHandler({})).open


def address(port: int, key: str = "") -> str:
    return f"http://127.0.0.1:{port}" + (f"/?key={key}" if key else "")


def _key_file(folder, port: int) -> Path:
    return Path(folder).resolve() / f"open-{port}.key"


def new_key(folder, port: int) -> str:
    """A key for this start. Whoever may read the study may read it, and so open the page."""
    file, key = _key_file(folder, port), secrets.token_urlsafe(24)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.unlink(missing_ok=True)
    with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(key)
    return key


def drop_key(folder, port: int, key: str):
    """After the program has stopped. A newer start may have written its own key by then."""
    file = _key_file(folder, port)
    with suppress(OSError):
        if file.read_text() == key:
            file.unlink()


def entrance(port: int, folder) -> str:
    """The address, with its key, of the Stepclock that runs on this port with this very study."""
    try:
        key = _key_file(folder, port).read_text()
        ask = Request(f"{address(port)}/jobs", headers={"x-key": key})      # noqa: S310
        with _ask_here(ask, timeout=5):
            return address(port, key)
    except (URLError, OSError, ValueError):
        raise RuntimeError(say("Stepclock runs on port {port} already, with another study or for "
                               "another person. Close it, or try --port {next}", port=port,
                               next=port + 1)) from None


def running(port: int) -> str | None:
    """The version of the Stepclock on this port, or None if there is none."""
    try:
        with _ask_here(f"{address(port)}/about", timeout=2) as r:
            about = json.loads(r.read(1000))
        return about["version"] if about.get("program") == "Stepclock" else None
    except (URLError, OSError, ValueError, AttributeError, KeyError):
        return None


def taken(port: int) -> RuntimeError:
    return RuntimeError(say("another program uses port {port}. Try --port {other}", port=port,
                            other=port + 1))


def _free(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) != 0


def in_window(make_work, port: int, folder):
    """make_work() opens the study. It may be slow. folder: where the study lies."""
    if not window.possible():
        raise RuntimeError(say("this computer cannot show the window. Use --open for the browser"))
    folder = Path(folder).resolve()
    if running(port):                   # a second window on the same program. It goes on after it
        window.show(entrance(port, folder), folder)
        return
    if not _free(port):
        raise taken(port)
    closed, server, failed = threading.Event(), [], []
    work, language = None, of_computer()
    first = PAGE.replace("Starting", tell(say("Starting"), language))

    def load(w):
        nonlocal work

        def show(text):
            with suppress(Exception):   # the window may be gone already
                w.run_js("document.getElementById('now').textContent = "
                         f"{json.dumps(tell(text, language))};")
        try:
            show(say("Loading the program. The first time takes longest."))
            from . import launch
            show(say("Opening your study."))
            work = make_work()
            show(say("Starting the page."))
            if closed.is_set():
                return
            stop, page = launch.behind_window(work, port)
            server.append(stop)
            w.load_url(page)
        except BaseException as e:      # raised again below, in the main thread
            failed.append(e)
            w.destroy()
    try:
        window.show(None, folder, lambda: bool(work and work.at_work()), load, closed.set, first)
    finally:
        for stop in server:
            stop()
    if failed:
        raise failed[0]
