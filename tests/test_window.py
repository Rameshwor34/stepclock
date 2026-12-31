"""The program in its own window. GitHub's Windows computer opens the real one; here a stand-in."""
import json
import socket
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

from stepclock import cli
from stepclock.app import desktop, launch, window
from stepclock.app.work import Work


@pytest.fixture
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def webview(monkeypatch):
    """Stands in for pywebview: `start` returns when the person closes the window."""
    fake = types.SimpleNamespace(settings={"ALLOW_DOWNLOADS": False}, made=[], started=[],
                                 before_ready=lambda: None, while_open=lambda: None)

    class Event(list):
        def __iadd__(self, f):
            self.append(f)
            return self

    def create_window(title, url=None, **k):
        w = types.SimpleNamespace(title=title, url=url, confirm_close=False, options=k, said=[],
                                  events=types.SimpleNamespace(closing=Event(), closed=Event()))
        w.run_js, w.load_url = w.said.append, lambda url: setattr(w, "url", url)
        w.destroy = lambda: setattr(w, "gone", True)
        fake.made.append(w)
        return w

    def start(func=None, **k):
        fake.started.append(k)
        t = threading.Thread(target=func or (lambda: None))
        t.start()
        fake.before_ready()
        t.join(30)
        fake.while_open()
        for f in fake.made[-1].events.closing:
            assert f() is not False         # that would forbid closing the window
    fake.create_window, fake.start = create_window, start
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(window, "possible", lambda: True)
    return fake


def app(tmp_path, port, *more):
    return cli.main(["app", "--data", str(tmp_path), "--encoder", "tiny", "--port", str(port),
                     *more])


def test_the_window_shows_the_page_and_closing_it_stops_the_program(tmp_path, port, webview):
    webview.while_open = lambda: webview.made[0].__setattr__("answer", launch.running(port))
    assert app(tmp_path, port, "--window") == 0
    [w] = webview.made
    assert w.url.startswith(f"http://127.0.0.1:{port}/?key=") and w.answer
    assert w.title == "Stepclock"
    assert launch.running(port) is None                     # nothing goes on unseen
    assert w.options["text_select"] is True
    assert webview.settings["ALLOW_DOWNLOADS"] is True      # the Excel sheet
    [k] = webview.started
    assert k["private_mode"] is False and Path(k["storage_path"]).is_relative_to(tmp_path)
    assert Path(k["icon"]).is_file()
    assert "js_api" not in w.options                        # the page gets no way into the computer


def test_the_window_is_there_before_anything_slow_and_says_what_it_does(tmp_path, port, webview):
    """Loading PyTorch takes many seconds the first time. Without a word, people click again."""
    slow = [m for m in ("torch", "uvicorn", "numpy") if m in run_alone(
        "import sys; import stepclock.cli, stepclock.app.opening; print(*sys.modules)").split()]
    assert not slow, "these are loaded before the window can show anything"
    assert app(tmp_path, port, "--window") == 0
    [w] = webview.made
    assert "Stepclock" in w.options["html"] and "http" not in w.options["html"]
    said = [json.loads(s[s.index("=") + 1:].strip(" ;")) for s in w.said]
    assert [s.split(".")[0] for s in said] == [
        "Loading the program", "Opening your study", "Starting the page"]
    assert w.url.startswith(f"http://127.0.0.1:{port}/?key=")


def run_alone(code):
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=True).stdout


def test_a_start_that_fails_closes_the_window_and_says_why(tmp_path, port, webview, monkeypatch,
                                                           capsys):
    monkeypatch.setattr(cli, "_work", lambda a: (_ for _ in ()).throw(OSError("no such disk")))
    assert app(tmp_path, port, "--window") == 2
    assert webview.made[0].gone and "no such disk" in capsys.readouterr().err
    assert launch.running(port) is None


def test_closing_the_window_while_it_loads_starts_nothing(tmp_path, port, webview, monkeypatch):
    closed, real = threading.Event(), cli._work
    monkeypatch.setattr(cli, "_work", lambda a: closed.wait(10) and real(a))

    def close():
        [f() for f in webview.made[0].events.closed]
        closed.set()
    webview.before_ready = close
    assert app(tmp_path, port, "--window") == 0
    assert launch.running(port) is None and webview.made[0].url is None


def test_a_second_start_shows_the_program_that_runs_already(tmp_path, port, webview):
    server = launch.server(Work(tmp_path, encoder="tiny"), port)
    up = threading.Event()
    t = threading.Thread(target=launch.run, args=(server, lambda url: up.set()), daemon=True)
    t.start()
    assert up.wait(20)
    assert app(tmp_path, port, "--window") == 0
    assert webview.made[0].url == server.page
    assert launch.running(port)                             # it belongs to the first window
    server.should_exit = True
    t.join(20)


def test_closing_asks_first_while_something_runs(tmp_path, webview):
    for busy in (True, False):
        window.show("http://127.0.0.1:1", tmp_path, lambda busy=busy: busy)
        assert webview.made[-1].confirm_close is busy
    assert "still" in webview.started[0]["localization"]["global.quitConfirmation"]


def test_the_exam_and_a_video_count_as_work(tmp_path):
    work = Work(tmp_path, encoder="tiny")
    assert not work.at_work()
    with work.busy:
        assert work.at_work()
    work.arriving["a.mp4"] = ("blurring", "")
    assert work.at_work()
    work.arriving.clear()
    work.getting["weights"]["state"] = "working"
    assert work.at_work()
    work.getting["weights"]["state"] = "idle"
    seen = []
    work.store.job = lambda job: seen.append(work.at_work()) or {}["no such job"]
    for f in (work.learn, work.exam):
        with pytest.raises(KeyError):
            f("box")
    assert seen == [True, True] and not work.at_work()


def test_without_the_needed_part_of_windows_it_says_so(tmp_path, port, monkeypatch, capsys):
    monkeypatch.setattr(window, "possible", lambda: False)
    assert app(tmp_path, port, "--window") == 2
    assert "--open" in capsys.readouterr().err


def test_a_taken_port_is_told_and_opens_no_window(tmp_path, port, webview, capsys):
    with socket.socket() as other:
        other.bind(("127.0.0.1", port))
        other.listen()
        assert app(tmp_path, port, "--window") == 2
    assert "another program uses port" in capsys.readouterr().err and not webview.made


@pytest.fixture
def calls(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(desktop, "tell", lambda text: seen.append(text))
    seen: list = []

    def call(args, stdout=None, **k):
        seen.append(([str(a) for a in args], k["creationflags"]))
        if stdout:
            stdout.write("Traceback\nstepclock: another program uses port 8321\n")
        return call.code
    call.code = 0
    monkeypatch.setattr(desktop.subprocess, "call", call)
    seen.append(call)
    return seen


def test_the_double_click_starts_it_without_a_black_window(calls, monkeypatch):
    call = calls.pop()
    monkeypatch.setattr(window, "possible", lambda: True)
    assert desktop.main(["--data", "d"]) == 0
    [(args, flags)] = calls
    assert args[1:] == ["-m", "stepclock.cli", "app", "--window", "--data", "d"]
    assert args[0].endswith("python.exe") and flags == desktop.NO_BLACK_WINDOW
    call.code = 2                                   # nobody would see an error in a hidden window
    assert desktop.main([]) == 2
    assert "another program uses port 8321" in calls[-1] and "Traceback" not in calls[-1]


def test_an_older_windows_gets_the_browser_and_a_window_to_close(calls, monkeypatch):
    calls.pop()
    monkeypatch.setattr(window, "possible", lambda: False)
    desktop.main([])
    [(args, flags)] = calls
    assert args[-2:] == ["app", "--open"] and flags == desktop.OWN_BLACK_WINDOW


@pytest.mark.skipif(sys.platform == "win32", reason="there the answer depends on the computer")
def test_elsewhere_there_is_no_window():
    assert window.possible() is False


def test_the_flags_are_those_of_windows():
    if sys.platform == "win32":
        assert desktop.NO_BLACK_WINDOW == subprocess.CREATE_NO_WINDOW
        assert desktop.OWN_BLACK_WINDOW == subprocess.CREATE_NEW_CONSOLE
