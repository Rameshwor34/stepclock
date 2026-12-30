"""Start the page, open it in the browser, and notice when it runs already."""
import sqlite3
import threading
import time
import webbrowser
from contextlib import suppress

import uvicorn

from .api import make_app
from .opening import address, running, taken
from .work import Work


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


def _copy_labels(work: Work):
    try:
        work.store.backup()
    except (OSError, sqlite3.Error) as e:       # a full disk must not lock anybody out
        print(f"Your labels could not be copied: {e}")


def start(work: Work, port: int, show: bool, own_window=False):
    """show: open it in the browser. own_window: opening.py shows it. Returns what stops it."""
    if own_window:
        _copy_labels(work)
        return _behind_window(work, port)
    browser = webbrowser.open if show else None
    if running(port):
        print(f"Stepclock runs already at {address(port)}")
        if browser:
            browser(address(port))
        return
    _copy_labels(work)
    print(f"Open {address(port)} in your browser. Ctrl+C or closing this window stops the program.")
    s = server(work, port)
    try:
        run(s, port, browser)
    except SystemExit:                  # uvicorn leaves like this when the port is taken
        raise taken(port) from None
    if not s.started:
        raise taken(port)


def _behind_window(work: Work, port: int):
    """The window has to live in the main thread, so the server gets another one."""
    s = server(work, port)

    def serve():
        with suppress(SystemExit):
            s.run()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    while not s.started:
        if not t.is_alive():
            raise taken(port)
        time.sleep(.05)

    def stop():
        s.should_exit = s.force_exit = True
        t.join(10)
    return stop
