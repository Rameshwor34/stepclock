"""Start the page, open it in the browser, and notice when it runs already."""
import json
import threading
import time
import webbrowser
from contextlib import suppress
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn

from . import window
from .api import make_app
from .work import Work


def address(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def running(port: int) -> str | None:
    """The version of the Stepclock on this port, or None if there is none."""
    try:
        with urlopen(f"{address(port)}/about", timeout=2) as r:     # noqa: S310, this computer
            about = json.loads(r.read(1000))
        return about["version"] if about.get("program") == "Stepclock" else None
    except (URLError, OSError, ValueError, AttributeError, KeyError):
        return None


def server(work: Work, port: int) -> uvicorn.Server:
    return uvicorn.Server(uvicorn.Config(make_app(work), host="127.0.0.1", port=port,
                                         log_level="warning"))


def run(server: uvicorn.Server, port: int, browser=None):
    """browser: what opens the page. It is called once, when the server answers."""
    def wait():
        for _ in range(200):
            if server.started:
                browser(address(port))
                return
            time.sleep(.1)
    if browser:
        threading.Thread(target=wait, daemon=True).start()
    server.run()


def _taken(port: int) -> RuntimeError:
    return RuntimeError(f"another program uses port {port}. Try --port {port + 1}")


def start(work: Work, port: int, show: bool, own_window=False):
    """show: open it in the browser. own_window: open it without one, until it is closed."""
    if own_window:
        return _in_window(work, port)
    browser = webbrowser.open if show else None
    if running(port):
        print(f"Stepclock runs already at {address(port)}")
        if browser:
            browser(address(port))
        return
    print(f"Open {address(port)} in your browser. Ctrl+C or closing this window stops the program.")
    s = server(work, port)
    try:
        run(s, port, browser)
    except SystemExit:                  # uvicorn leaves like this when the port is taken
        raise _taken(port) from None
    if not s.started:
        raise _taken(port)


def _in_window(work: Work, port: int):
    if not window.possible():
        raise RuntimeError("this computer cannot show the window. Use --open for the browser")
    if running(port):                   # a second window on the same program. It goes on after it
        window.show(address(port), work.root)
        return
    s = server(work, port)

    def serve():
        with suppress(SystemExit):
            s.run()
    # The window has to live in the main thread, so the server gets another one.
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    while not s.started:
        if not t.is_alive():
            raise _taken(port)
        time.sleep(.05)
    try:
        window.show(address(port), work.root, work.at_work)
    finally:
        s.should_exit = s.force_exit = True
        t.join(10)
