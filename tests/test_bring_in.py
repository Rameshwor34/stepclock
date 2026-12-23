"""Bringing a video in from the page: copied, blurred, checked by a person, then added."""
import time

import pytest
from fastapi.testclient import TestClient

from stepclock.app.api import make_app
from stepclock.app.work import Work
from stepclock.ingest import blur


@pytest.fixture
def seen(monkeypatch):
    """A stand-in for the face detector, which is a file to download."""
    calls = []

    def boxes(image):
        calls.append(image.shape)
        return [(20, 20, 30, 30)]
    monkeypatch.setattr(blur, "detector", lambda model: boxes)
    return calls


@pytest.fixture
def web(tmp_path):
    return TestClient(make_app(Work(tmp_path, encoder="tiny")), base_url="http://127.0.0.1")


def wait(web, name):
    for _ in range(200):
        row = next(r for r in web.get("/files").json() if r["name"] == name)
        if row["state"] != "blurring":
            return row
        time.sleep(.05)
    raise AssertionError("it never finished")


def test_a_video_is_blurred_and_the_copy_with_faces_is_gone(web, tmp_path, seen, ffmpeg_video):
    clip = ffmpeg_video("bring.mp4", seconds=1).read_bytes()
    r = web.post("/files", params={"name": "My clip 1.MP4"}, content=clip)
    assert r.status_code == 200 and r.json() == {"name": "My_clip_1.blurred.mp4"}
    row = wait(web, "My_clip_1.blurred.mp4")
    assert row == {"name": "My_clip_1.blurred.mp4", "state": "ready", "tell": "faces in 30 of 30 "
                   "pictures", "path": "raw/My_clip_1.blurred.mp4"}
    assert seen and list((tmp_path / "incoming").iterdir()) == []
    assert web.get("/files/My_clip_1.blurred.mp4").headers["content-type"] == "video/mp4"
    # After it is added, it is a video of the study and not a waiting file.
    r = web.post("/videos", json={"path": row["path"], "consent": "c1", "camera": "head",
                                  "factory": "f", "worker": "w"})
    assert r.status_code == 200 and web.get("/files").json() == []


def test_half_a_blurred_file_never_looks_finished(web, tmp_path, monkeypatch, ffmpeg_video):
    """If the computer stops while blurring, the next start must not offer half a video."""
    during = []

    def boxes(image):
        during.append([f.name for f in (tmp_path / "raw").iterdir()])
        return []
    monkeypatch.setattr(blur, "detector", lambda model: boxes)
    web.post("/files", params={"name": "a.mp4"},
             content=ffmpeg_video("bring.mp4", seconds=1).read_bytes())
    assert wait(web, "a.blurred.mp4")["state"] == "ready"
    assert during and not any(during)


def test_a_clip_without_people_can_skip_the_blur(web, tmp_path, ffmpeg_video):
    clip = ffmpeg_video("bring.mp4", seconds=1).read_bytes()
    assert web.post("/files", params={"name": "drawn.mp4", "blur": False},
                    content=clip).json() == {"name": "drawn.mp4"}
    assert wait(web, "drawn.mp4")["state"] == "ready"
    assert (tmp_path / "raw" / "drawn.mp4").read_bytes() == clip


def test_a_file_that_is_no_video_says_so_and_leaves_nothing_behind(web, tmp_path, seen):
    web.post("/files", params={"name": "notes.mp4"}, content=b"hello")
    row = wait(web, "notes.blurred.mp4")
    assert row["state"] == "failed" and row["tell"]
    assert not any((tmp_path / "raw").iterdir()) and not any((tmp_path / "incoming").iterdir())
    # The next try may use the same name.
    assert web.post("/files", params={"name": "notes.mp4"}, content=b"x").status_code == 200


@pytest.mark.parametrize("name", ["../../evil.mp4", "..\\evil.mp4", "C:\\x\\evil.mp4"])
def test_the_name_cannot_lead_out_of_the_folder(web, tmp_path, seen, name):
    r = web.post("/files", params={"name": name}, content=b"x")
    assert r.json() == {"name": "evil.blurred.mp4"}
    assert not (tmp_path.parent / "evil.mp4").exists()


def test_what_is_refused_before_a_single_byte_is_written(web, tmp_path, seen, ffmpeg_video):
    def send(name, **more):
        r = web.post("/files", params={"name": name} | more, content=b"x")
        assert r.status_code == 400
        return r.json()["detail"]
    assert "video" in send("study.xlsx") and "video" in send(".mp4")
    (tmp_path / "raw" / "there.blurred.mp4").write_bytes(b"old")
    assert "already" in send("there.mp4")
    assert (tmp_path / "raw" / "there.blurred.mp4").read_bytes() == b"old"
    assert web.get("/files/..%2Flabels%2Fstepclock.sqlite").status_code == 404


def test_without_the_face_detector_nothing_is_accepted(web, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    r = web.post("/files", params={"name": "a.mp4"}, content=b"x")
    assert r.status_code == 400 and "face detector" in r.json()["detail"]


def test_a_full_disk_is_noticed_first(web, tmp_path, seen, monkeypatch):
    from collections import namedtuple
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr("stepclock.app.work.shutil.disk_usage", lambda p: usage(10, 9, 1))
    r = web.post("/files", params={"name": "a.mp4"}, content=b"x" * 100)
    assert r.status_code == 400 and "space" in r.json()["detail"]


def test_a_copy_that_a_crash_left_behind_is_removed_at_the_next_start(tmp_path):
    (tmp_path / "incoming").mkdir()
    (tmp_path / "incoming" / "x.part").write_bytes(b"faces")
    make_app(Work(tmp_path, encoder="tiny"))
    assert not any((tmp_path / "incoming").iterdir())
