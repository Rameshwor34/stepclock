"""Starting with a double click: the page opens by itself, and a second click does no harm."""
import socket
import threading
import urllib.request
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
        with urllib.request.urlopen(url) as r:          # it must answer by now
            opened.append((url, r.status))
        up.set()

    server = launch.server(Work(tmp_path, encoder="tiny"), port)
    t = threading.Thread(target=launch.run, args=(server, port, browser), daemon=True)
    t.start()
    assert up.wait(20)
    assert opened == [(f"http://127.0.0.1:{port}", 200)]
    assert launch.running(port) == stepclock.__version__
    server.should_exit = True
    t.join(20)
    assert not t.is_alive() and launch.running(port) is None


def test_a_second_start_only_opens_the_page(tmp_path, port, monkeypatch, capsys):
    from stepclock import cli
    opened = []
    monkeypatch.setattr(launch, "running", lambda p: "0.2.0")
    monkeypatch.setattr(launch.webbrowser, "open", opened.append)
    args = ["app", "--data", str(tmp_path), "--encoder", "tiny", "--port", str(port)]
    assert cli.main([*args, "--open"]) == 0
    assert opened == [f"http://127.0.0.1:{port}"]
    assert "runs already" in capsys.readouterr().out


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
        assert cli.main(args) == 2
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
