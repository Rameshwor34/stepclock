import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from stepclock.app import launch
from stepclock.app.work import Work
from stepclock.demo import draw
from stepclock.sheet import load


@pytest.fixture(scope="session", autouse=True)
def settings_of_this_run(tmp_path_factory):
    """The tests never read or change what Stepclock remembers for the person at this computer."""
    os.environ["STEPCLOCK_SETTINGS"] = str(tmp_path_factory.mktemp("settings"))
    os.environ["STEPCLOCK_LANGUAGE"] = "en"


@pytest.fixture(autouse=True)
def nothing_chosen_by_another_test():
    """A test that picks a folder for the study must not send the next one there."""
    for name in ("study.txt", "last.txt"):
        (Path(os.environ["STEPCLOCK_SETTINGS"]) / name).unlink(missing_ok=True)


@pytest.fixture(scope="session")
def ffmpeg_video(tmp_path_factory):
    """Makes small test pictures with ffmpeg: video(name, seconds, *extra_args)."""
    folder, made = tmp_path_factory.mktemp("video"), {}

    def make(name, seconds=4, rate=30, size="320x180", extra=()):
        out, asked = folder / name, (seconds, rate, size, tuple(extra))
        assert made.setdefault(name, asked) == asked, f"another test makes {name} differently"
        if not out.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            f"testsrc=size={size}:rate={rate}:duration={seconds}", *extra,
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
        return out
    return make


@pytest.fixture(scope="session")
def changing_rate(ffmpeg_video):
    """Two seconds at 30 frames a second, then two seconds at 10, like a phone in bad light."""
    return ffmpeg_video("vfr.mp4", extra=("-vf", "select='lt(t,2)+not(mod(n,3))'",
                                          "-fps_mode", "vfr"))


@pytest.fixture(scope="session")
def browser():
    """See test_browser.py."""
    playwright = pytest.importorskip("playwright.sync_api")
    wanted = os.environ.get("STEPCLOCK_BROWSER", "")
    how = {"executable_path": wanted} if os.sep in wanted else {"channel": wanted} if wanted else {}
    with playwright.sync_playwright() as p:
        try:
            # A drawn camera, which asks nobody. Every other site of the tests is this computer.
            b = p.chromium.launch(args=["--use-fake-device-for-media-stream",
                                        "--use-fake-ui-for-media-stream",
                                        *(["--no-sandbox"] if os.name == "posix" else [])], **how)
        except playwright.Error as e:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no browser here: {str(e).splitlines()[0]}")
        yield b
        b.close()


@pytest.fixture(scope="session")
def drawn(tmp_path_factory):
    """Four labelled repeats and one guess that waits for a person."""
    work = Work(tmp_path_factory.mktemp("drawn") / "study", encoder="tiny")
    sheet = load("configs/jobs/made_up_box.yaml")
    work.store.save_job(sheet)
    truth = draw(work.root / "raw" / "box.mp4", repeats=5)
    v = work.add("raw/box.mp4", consent="synthetic", camera="fixed", factory="f", worker="w1")
    work.make_features(v)
    for r in truth[:4]:
        work.store.add_repeat(v, sheet.job, r, split="learn", who="AA")
    work.store.add_repeat(v, sheet.job, truth[4], source="model", asks=2)
    work.store.close()
    return work.root, truth


@pytest.fixture
def study(tmp_path, drawn):
    folder, truth = drawn
    work = Work(shutil.copytree(folder, tmp_path / "study"), encoder="tiny")
    server, up = launch.server(work, 0), threading.Event()
    server.config.port = 0
    thread = threading.Thread(target=launch.run, args=(server, lambda _: up.set()), daemon=True)
    thread.start()
    assert up.wait(20)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield work, f"http://127.0.0.1:{port}/?key={server.key}", truth
    server.should_exit = True
    thread.join(20)
    work.store.close()


@pytest.fixture
def page(browser, study):
    context = browser.new_context(viewport={"width": 1366, "height": 820}, locale="en-US")
    p, wrong = context.new_page(), []
    p.on("pageerror", lambda e: wrong.append(str(e)))
    p.on("console", lambda m: wrong.append(m.text) if m.type == "error" else None)
    p.goto(study[1])
    p.wait_for_selector("#plan-rows li", state="attached")
    yield p
    context.close()
    assert not [w for w in wrong if not re.search("40[049]", w)], "errors in the console"
