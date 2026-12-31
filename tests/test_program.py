"""ffmpeg must not wait for ever, and its errors name the file and the reason."""
import os
import stat
import subprocess
import sys
import time

import pytest

from stepclock.features import extract
from stepclock.ingest import cut, pictures, program


def test_an_error_names_the_file_and_the_reason(tmp_path):
    src = tmp_path / "hall.mp4"
    src.write_bytes(b"not a video" * 50)
    with pytest.raises(ValueError, match=r"ffmpeg failed on hall.mp4: .*Invalid data"):
        cut.only_pictures(src, tmp_path / "out.mp4", ".mp4")
    assert program.last_line(b"first\n\n  the reason \n") == "the reason"
    assert program.last_line(None) == ""
    with pytest.raises(ValueError, match="hall.mp4"):
        cut.clip(src, tmp_path / "c.mp4", 1)


def test_a_video_remembers_which_ffmpeg_read_it(tmp_path):
    from stepclock.app.work import Work
    from stepclock.demo import draw
    work = Work(tmp_path / "study", encoder="tiny")
    draw(work.raw / "a.mp4", repeats=1)
    v = work.add("raw/a.mp4", consent="C", camera="fixed", factory="f", worker="w1")
    assert work.store.video(v)["facts"]["ffmpeg"] == program.version() != "?"
    work.close()


@pytest.fixture
def hanging(tmp_path, monkeypatch):
    """A program in the place of ffmpeg that opens its pipes and then does nothing."""
    if os.name == "nt":
        pytest.skip("needs a script that starts by its name")
    for name in ("ffmpeg", "ffprobe"):
        f = tmp_path / name
        f.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(60)\n")
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(program, "QUIET", .4)
    monkeypatch.setattr(program, "size_limit", lambda path: .4)
    return tmp_path


def first_picture(file):
    with pictures.reading(file) as frames:
        next(frames)


@pytest.mark.parametrize("use", [
    lambda f: cut.only_pictures(f, "x.mp4", ".mp4"),
    first_picture,
    lambda f: next(extract.frames(f)),
])
def test_a_program_that_hangs_is_stopped_and_the_file_is_named(hanging, monkeypatch, use):
    monkeypatch.setattr(extract, "begins", lambda path: 0)
    since = time.monotonic()
    with pytest.raises(ValueError, match="did not finish with hall.mp4"):
        use(hanging / "hall.mp4")
    assert time.monotonic() - since < 10


def test_a_slow_reader_does_not_count_as_a_program_that_hangs():
    p = subprocess.Popen([sys.executable, "-c", "print('ab', end='')"], stdout=subprocess.PIPE)
    w = program.Watch(p, quiet=.2)
    assert w.read(p.stdout, 1) == b"a"
    time.sleep(.6)
    assert w.read(p.stdout, 1) == b"b" and not w.stopped
    w.end()
    p.stdout.close()
    p.wait()
