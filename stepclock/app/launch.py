"""Start the page, open it in the browser, and notice when it runs already."""
import sqlite3
import threading
import time
import webbrowser
from contextlib import suppress

import uvicorn

from . import diary
from .api import make_app
from .opening import address, drop_key, entrance, new_key, running, taken
from .work import Work


class Server(uvicorn.Server):
    """page: the address with the key that belongs to this start."""
    page = ""

    def __init__(self, work: Work, port: int):
        self.folder, self.port, self.key = work.root, port, new_key(work.root, port)
        self.page = address(port, self.key)
        super().__init__(uvicorn.Config(make_app(work, self.key), host="127.0.0.1", port=port,
                                        log_level="warning"))

    def run(self, sockets=None):
        try:
            super().run(sockets)
        finally:
            drop_key(self.folder, self.port, self.key)
            diary.write("stop")


def server(work: Work, port: int) -> Server:
    return Server(work, port)


def run(server: Server, browser=None):
    """browser: what opens the page. It is called once, when the server answers."""
    def wait():
        for _ in range(200):
            if server.started:
                browser(server.page)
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
        diary.error(e, "backup")


def start(work: Work, port: int, show: bool):
    """show: open it in the browser."""
    browser = webbrowser.open if show else None
    if running(port):
        page = entrance(port, work.root)
        print(f"Stepclock runs already at {page}")
        if browser:
            browser(page)
        return
    diary.begin(work.root)
    _copy_labels(work)
    s = server(work, port)
    print(f"Open {s.page} in your browser. Ctrl+C or closing this window stops the program.")
    try:
        run(s, browser)
    except SystemExit:                  # uvicorn leaves like this when the port is taken
        raise taken(port) from None
    if not s.started:
        raise taken(port)


def behind_window(work: Work, port: int):
    """For opening.py. The window has to live in the main thread, so the server gets another one.

    Returns what stops it, and the address for the window.
    """
    diary.begin(work.root)
    _copy_labels(work)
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
    return stop, s.page
