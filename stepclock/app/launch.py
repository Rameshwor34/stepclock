"""Start the page, open it in the browser, and notice when it runs already."""
import json
import threading
import time
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn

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


def start(work: Work, port: int, show: bool):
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
        raise RuntimeError(f"another program uses port {port}. Try --port {port + 1}") from None
    if not s.started:
        raise RuntimeError(f"another program uses port {port}. Try --port {port + 1}")
