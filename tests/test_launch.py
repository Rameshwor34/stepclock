"""Starting with a double click: the page opens by itself, and a second click does no harm."""
import os
import socket
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import stepclock
from stepclock.app import launch
from stepclock.app.work import Work


@pytest.fixture
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_the_page_opens_once_the_server_answers_and_a_second_start_reuses_it(tmp_path, port):
    opened, up = [], threading.Event()

    def browser(url):
        own = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        with own.open(url) as r:                        # it must answer by now
            opened.append((url, r.status))
        up.set()

    server = launch.server(Work(tmp_path, encoder="tiny"), port)
    t = threading.Thread(target=launch.run, args=(server, browser), daemon=True)
    t.start()
    assert up.wait(20)
    [(url, status)] = opened
    assert url.startswith(f"http://127.0.0.1:{port}/?key=") and status == 200
    assert launch.entrance(port, tmp_path) == url
    with pytest.raises(RuntimeError, match="another study"):
        launch.entrance(port, tmp_path / "other")
    with pytest.raises(urllib.error.HTTPError):             # nobody gets in without the key
        urllib.request.urlopen(f"http://127.0.0.1:{port}/jobs")
    assert launch.running(port) == stepclock.full_version()
    server.should_exit = True
    t.join(20)
    assert not t.is_alive() and launch.running(port) is None
    assert not list(tmp_path.glob("*.key"))


def test_a_second_start_only_opens_the_page(tmp_path, port, monkeypatch, capsys):
    from stepclock import cli
    opened = []
    server, up = launch.server(Work(tmp_path, encoder="tiny"), port), threading.Event()
    t = threading.Thread(target=launch.run, args=(server, lambda url: up.set()), daemon=True)
    t.start()
    assert up.wait(20)
    monkeypatch.setattr(launch.webbrowser, "open", opened.append)
    args = ["app", "--data", str(tmp_path), "--encoder", "tiny", "--port", str(port)]
    assert cli.main([*args, "--open"]) == 0
    assert opened == [server.page]
    assert "runs already" in capsys.readouterr().out
    assert cli.main([*args[:2], str(tmp_path / "other"), *args[3:]]) == 2
    assert "another study" in capsys.readouterr().err
    server.should_exit = True
    t.join(20)


@pytest.mark.skipif(os.name == "nt", reason="Windows protects the folder of the person instead")
def test_only_the_owner_can_read_the_key(tmp_path):
    from stepclock.app.opening import drop_key, new_key
    old, key = new_key(tmp_path, 1), new_key(tmp_path, 1)
    [file] = tmp_path.glob("*.key")
    assert old != key == file.read_text() and file.stat().st_mode & 0o77 == 0
    drop_key(tmp_path, 1, old)                  # a newer start has its own
    assert file.exists()
    drop_key(tmp_path, 1, key)
    assert not file.exists()


def test_another_program_on_this_port_is_not_mistaken_for_ours(port, capsys, tmp_path):
    from stepclock import cli

    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *a):
            pass

    other = HTTPServer(("127.0.0.1", port), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    try:
        assert launch.running(port) is None
        args = ["app", "--data", str(tmp_path), "--encoder", "tiny", "--port", str(port)]
        # In a thread of its own, because the browser tests leave an event loop in this one.
        with ThreadPoolExecutor(1) as one:
            assert one.submit(cli.main, args).result(60) == 2
        assert "--port" in capsys.readouterr().err
    finally:
        other.shutdown()
        other.server_close()


def test_the_page_can_say_what_this_computer_lacks(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from stepclock.app.api import make_app
    web = TestClient(make_app(Work(tmp_path, weights=tmp_path / "none.pt")),
                     base_url="http://127.0.0.1")
    rows = {r["name"]: r for r in web.get("/computer").json()}
    assert {"python", "gpu", "ffmpeg", "disk", "weights", "face detector"} <= rows.keys()
    assert rows["weights"]["ok"] is False and rows["ffmpeg"]["ok"] is True


def test_the_file_to_double_click_starts_the_right_program():
    text = Path("Stepclock.cmd").read_text()
    assert r".venv\Scripts\pythonw.exe -m stepclock.app.desktop" in text and "%~dp0" in text


def test_the_proxy_of_a_firm_is_never_asked_about_this_computer(tmp_path, monkeypatch):
    """It cannot know this computer, and the key of the page is none of its business."""
    from stepclock.app import opening
    asked = {"here": [], "proxy": []}

    def server(name):
        class Answer(BaseHTTPRequestHandler):
            def do_GET(self):
                asked[name].append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"program": "Stepclock", "version": "' + name.encode() + b'"}')

            def log_message(self, *a):
                pass
        s = HTTPServer(("127.0.0.1", 0), Answer)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s
    here, proxy = server("here"), server("proxy")
    # Python remembers the proxies of its first question. The program asks with a fresh Python.
    monkeypatch.setattr(urllib.request, "_opener", None)
    try:
        for name in ("HTTP_PROXY", "http_proxy"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.server_port}")
        for name in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(name, raising=False)
        key = opening.new_key(tmp_path, here.server_port)
        assert opening.running(here.server_port) == "here"
        assert opening.entrance(here.server_port, tmp_path).endswith(key)
        assert asked == {"here": ["/about", "/jobs"], "proxy": []}
    finally:
        for s in (here, proxy):
            s.shutdown()
            s.server_close()
