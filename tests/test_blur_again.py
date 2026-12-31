"""Copies that an older version blurred may show faces. Making them again must cost no label."""
import hashlib
import inspect
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from stepclock import cli
from stepclock.app import again, arrivals
from stepclock.app.api import make_app
from stepclock.app.work import Work
from stepclock.ingest import blur, pictures
from stepclock.ingest.probe import fingerprint, frame_times
from stepclock.repeats import Repeat
from stepclock.sheet import parse

ABOUT = {"camera": "fixed", "factory": "f", "worker": "w", "consent": "C-001"}
SHEET = parse({"job": "a_job", "version": 1, "repeat_starts": "touch",
               "steps": [{"id": 1, "name": "A", "ends": "x"}, {"id": 2, "name": "B", "ends": "y"}]})


def finds(*boxes):
    return lambda model: lambda image: list(boxes)


@pytest.fixture
def study(tmp_path, changing_rate, monkeypatch):
    """One labelled video. The older version saw no face in it, the newer one does."""
    monkeypatch.setattr(blur, "detector", finds())
    monkeypatch.setattr(blur, "VERSION", blur.VERSION - 1)
    work = Work(tmp_path, encoder="tiny")
    blur.blur_video(changing_rate, work.raw / "a.blurred.mp4", None)
    v = work.add("raw/a.blurred.mp4", **ABOUT)
    work.make_features(v)
    work.store.save_job(SHEET)
    work.store.add_repeat(v, "a_job", Repeat(.5, {1: 1.5, 2: 3}), split="exam", who="me")
    work.store.approve_job("a_job", "QA")
    monkeypatch.setattr(blur, "VERSION", blur.VERSION + 1)
    monkeypatch.setattr(blur, "detector", finds((0, 0, 320, 180)))
    return work, v


def picture(path):
    with pictures.reading(path) as frames:
        return next(frames)[1].mean(2)


def test_a_change_of_the_blur_needs_a_new_version():
    """Otherwise nobody could tell which copies were made before the change."""
    code = "".join(inspect.getsource(f) for f in (blur.detector, blur.carried, blur.steady,
                                                 blur.obscure)) + blur.YUNET
    now = hashlib.sha256(code.encode()).hexdigest()[:12]
    assert blur.LOOKS == now, (f"The search or the blur in blur.py changed. If it finds or hides "
                               f"faces differently, raise VERSION. Then set LOOKS to {now!r}")


def test_every_blurred_copy_says_which_version_made_it(study):
    work, _ = study
    file = work.raw / "a.blurred.mp4"
    assert blur.made_by(file) == blur.VERSION - 1
    assert again.old_copies(work) == [file]
    blur.blur_video(file, work.raw / "b.blurred.mp4", None)
    assert blur.made_by(work.raw / "b.blurred.mp4") == blur.VERSION
    assert again.old_copies(work) == [file]


def test_a_copy_without_a_mark_is_older_than_all_marks(study, changing_rate):
    work, _ = study
    unmarked = work.raw / "c.blurred.mp4"
    unmarked.write_bytes(changing_rate.read_bytes())
    (work.raw / "never.mp4").write_bytes(changing_rate.read_bytes())    # added without blurring
    assert blur.made_by(unmarked) == 0
    assert again.old_copies(work) == [work.raw / "a.blurred.mp4", unmarked]


def test_the_new_copy_hides_more_and_keeps_every_label_and_every_time(study):
    work, v = study
    file, proxy = work.raw / "a.blurred.mp4", work.proxy_file(v)
    before = {"times": frame_times(file), "labels": work.store.repeats(v, "a_job"),
              "features": np.load(work.feature_file(v)), "seen": picture(proxy).std()}
    assert again.blur_again(work, file) == (len(before["times"]),) * 2
    assert again.old_copies(work) == []
    assert frame_times(file) == pytest.approx(before["times"], abs=.002)
    assert work.store.repeats(v, "a_job") == before["labels"]
    assert work.store.approved_by("a_job") == "QA"
    assert work.store.exam_seen_by_a_model("a_job") == []
    # Nothing that was made from the old pictures stays: not the viewing copy, not the features.
    assert picture(proxy).std() < 40 < before["seen"]
    features = np.load(work.feature_file(v))
    assert len(features) == len(before["features"])
    assert not np.array_equal(features, before["features"])
    # The study knows the new file, so it still notices when somebody adds it a second time.
    assert work.store.video(v)["sha256"] == fingerprint(file)
    with pytest.raises(ValueError, match="already added"):
        work.store.new_to_study(fingerprint(file))


def test_contact_sheets_of_the_old_copy_go_too(study):
    work, v = study
    scout = work.root / "scout"
    scout.mkdir()
    old = [scout / "a.blurred.jpg", scout / f"{work.store.video(v)['sha256'][:24]}.tiny.html"]
    for f in [*old, scout / "other.jpg"]:
        f.write_bytes(b"x")
    again.blur_again(work, work.raw / "a.blurred.mp4")
    assert [f.name for f in scout.iterdir()] == ["other.jpg"]


@pytest.mark.parametrize("where", ["blur", "proxy", "clock"])
def test_when_it_fails_the_old_copy_stays_and_is_still_on_the_list(study, monkeypatch, where):
    work, v = study
    file = work.raw / "a.blurred.mp4"
    before = file.read_bytes(), work.proxy_file(v).read_bytes()

    def broken(*a, **k):
        raise ValueError("no space left")
    if where == "clock":
        real = blur.blur_video

        def shorter(src, dst, model, areas):
            real(src, dst, model, areas)
            monkeypatch.setattr(again, "frame_times", lambda f: [0.] * (1 + (f == src)))
        monkeypatch.setattr(blur, "blur_video", shorter)
    elif where == "blur":
        monkeypatch.setattr(blur, "blur_video", broken)
    else:
        monkeypatch.setattr(arrivals, "make_proxy", broken)
    with pytest.raises(ValueError):
        again.blur_again(work, file)
    assert (file.read_bytes(), work.proxy_file(v).read_bytes()) == before
    assert again.old_copies(work) == [file]
    assert not list(work.incoming.iterdir()) and len(list(work.proxy.iterdir())) == 1
    assert work.feature_file(v).exists()


def test_a_stop_in_the_middle_leaves_nothing_with_the_old_pictures_unlisted(study, monkeypatch):
    """The mark in the file decides, so the file is changed last."""
    work, v = study
    file, real = work.raw / "a.blurred.mp4", again.os.replace
    done = []

    def stops(a, b):
        done.append(b)
        if b == file:
            raise KeyboardInterrupt
        return real(a, b)
    monkeypatch.setattr(again.os, "replace", stops)
    with pytest.raises(KeyboardInterrupt):
        again.blur_again(work, file)
    monkeypatch.setattr(again.os, "replace", real)
    assert done == [work.proxy_file(v), file]
    assert again.old_copies(work) == [file] and work.state(v) == "working"
    again.blur_again(work, file)
    assert again.old_copies(work) == [] and work.state(v) == "ready"


def test_a_file_that_a_player_has_open_is_told_and_tried_later(study, monkeypatch):
    work, v = study
    file, real = work.raw / "a.blurred.mp4", again.os.replace

    def held(a, b):
        if b == file:
            raise PermissionError(13, "used by another process")
        return real(a, b)
    monkeypatch.setattr(again.os, "replace", held)
    with pytest.raises(ValueError, match="open somewhere"):
        again.blur_again(work, file)
    monkeypatch.setattr(again.os, "replace", real)
    assert work.state(v) == "ready" and again.old_copies(work) == [file]
    again.blur_again(work, file)
    assert again.old_copies(work) == []


def test_the_command_lists_them_first_and_changes_nothing(study, capsys, monkeypatch):
    work, _ = study
    file = work.raw / "a.blurred.mp4"
    before = file.read_bytes()
    args = ["blur-again", "--data", str(work.root), "--encoder", "tiny"]
    assert cli.main(args) == 0
    said = capsys.readouterr().out
    assert "a.blurred.mp4" in said and "--go" in said and file.read_bytes() == before
    assert cli.main([*args, "--go"]) == 0
    said = capsys.readouterr().out
    assert "faces in" in said and "Check" in said and again.old_copies(work) == []
    assert cli.main(args) == 0 and "No copy" in capsys.readouterr().out


def test_the_page_offers_it_with_one_click(study, monkeypatch):
    work, _ = study
    monkeypatch.setattr(blur, "YUNET", "")
    web = TestClient(make_app(work), base_url="http://127.0.0.1")

    def row():
        return next(r for r in web.get("/computer").json() if r["name"] == "blurred copies")
    assert not row()["ok"] and "1 " in row()["tell"]
    assert web.post("/computer/copies").status_code == 200
    for _ in range(100):
        state = web.get("/computer/copies").json()
        if state["state"] != "working":
            break
        time.sleep(.1)
    assert state["state"] == "ready" and (state["done"], state["total"]) == (1, 1)
    assert row()["ok"]
