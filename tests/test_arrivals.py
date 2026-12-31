"""What can happen to a recording on its way into the study, and the queue of the long work."""
import shutil
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

from stepclock.app import arrivals
from stepclock.app.api import make_app
from stepclock.app.export import method_facts
from stepclock.app.work import Work
from stepclock.ingest import blur
from stepclock.ingest.probe import frame_times, probe
from stepclock.repeats import Repeat
from stepclock.sheet import load

GIVEN = {"consent": "c1", "camera": "fixed", "factory": "F1", "worker": "W1", "who": "QA",
         "sure": ["faces", "small", "unchecked", "rate"]}


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.setattr(blur, "detector", lambda model, limit=.6: lambda image: [(20, 20, 30, 30)])
    w = Work(tmp_path, encoder="tiny")
    yield w
    w.close()


@pytest.fixture
def web(work):
    return TestClient(make_app(work), base_url="http://127.0.0.1")


def send(web, file, name=None, **more):
    r = web.post("/files", params={"name": name or file.name} | more, content=file.read_bytes())
    assert r.status_code == 200, r.text
    [row] = [f for f in web.get("/files").json()
             if f["name"].split(".")[0] == r.json()["name"].split(".")[0]]
    return row


def facts(web, row, **more):
    r = web.post("/videos", json=GIVEN | more | {"path": row["path"]})
    assert r.status_code == 200, r.text
    return web.get(f"/videos/{r.json()['id']}").json()


# ---- many kinds of files ----
def drawn(file, size, *how):
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc=size={size}:rate=25:duration=1", *how, str(file)], check=True)
    return file


@pytest.mark.parametrize("kind, how", [
    (".webm", ("-c:v", "libvpx", "-deadline", "realtime")), (".mts", ("-f", "mpegts")),
    (".3gp", ()), (".wmv", ("-c:v", "wmv2")), (".mpg", ("-c:v", "mpeg1video", "-bf", "2"))])
def test_the_files_of_other_cameras_come_in_with_and_without_blurring(web, tmp_path, kind, how):
    clip = drawn(tmp_path / f"other{kind}", "352x288", *how)
    for hide, endings in ((True, (".blurred.mp4",)), (False, (".mkv", ".mp4"))):
        row = send(web, clip, blur=hide)
        assert row["state"] == "ready" and row["name"].removeprefix("other") in endings, row
        assert facts(web, row)["seconds"] == pytest.approx(1, abs=.1)


def test_what_ffmpeg_cannot_know_as_a_video_is_still_refused(web):
    r = web.post("/files", params={"name": "table.xlsx"}, content=b"x")
    assert r.status_code == 400 and ".webm" in r.json()["detail"]


def test_a_picture_with_an_odd_size_is_made_even_and_gets_an_honest_name(web, work, tmp_path):
    clip = drawn(tmp_path / "odd.mov", "321x241", "-c:v", "mjpeg")
    row = send(web, clip, blur=False)
    assert row["name"] == "odd.mp4" and probe(work.raw / "odd.mp4").width == 320
    assert list(work.origins()) == ["odd.mp4"]


# ---- a part, a place, a clock ----
def test_a_part_an_area_and_a_clock_go_into_the_copy_and_into_the_method(web, work, ffmpeg_video):
    clip = ffmpeg_video("long.mp4", seconds=6, size="640x480")
    row = send(web, clip, start=1, end=4, area="25,0,50,100", clock=.5, clock_day="2026-12-01")
    p = probe(work.raw / row["name"])
    assert (p.width, p.height) == (320, 480) and p.seconds == pytest.approx(1.5, abs=.05)
    v = facts(web, row)
    assert v["facts"]["made"] == {"start": 1.0, "end": 4.0, "area": [.25, 0, .5, 1], "clock": .5,
                                  "clock_day": "2026-12-01"}
    job = "made_up_box"
    work.store.save_job(load("configs/jobs/made_up_box.yaml"))
    ends = dict(zip(work.store.job(job).names, (.3, .5, .7, .9, 1.1)))
    work.store.add_repeat(v["id"], job, Repeat(.1, ends), who="AA")
    sheet, all_, method, signed = work._report(job)
    told = " ".join(f"{a}: {b}" for a, b in method_facts(sheet, method, signed, all_))
    for words in ("60.0 a second", "only the part from 1 s to 4 s", "only a part of the picture",
                  "0.5 real seconds", "stopwatch on 2026-12-01", "ffmpeg "):
        assert words in told, words


@pytest.mark.parametrize("wrong", [{"start": 5, "end": 4}, {"area": "10,10"}, {"clock": 0},
                                   {"area": "90,0,50,100"}, {"clock_day": "yesterday"}])
def test_a_plan_that_cannot_work_is_refused_before_the_copy_begins(web, work, wrong):
    r = web.post("/files", params={"name": "a.mp4"} | wrong, content=b"x")
    assert r.status_code == 400 and not list(work.incoming.iterdir()) and not work.origins()


def test_a_part_behind_the_end_says_how_long_the_recording_is(web, ffmpeg_video):
    row = send(web, ffmpeg_video("long.mp4", seconds=6, size="640x480"), start=60)
    assert row["state"] == "failed" and "only 6 seconds" in row["tell"]


def test_two_parts_of_one_video_are_two_copies_and_the_same_part_is_one(web, ffmpeg_video):
    clip = ffmpeg_video("long.mp4", seconds=6, size="640x480")
    assert send(web, clip, end=2)["name"] == "long.blurred.mp4"
    assert web.post("/files", params={"name": "long.mp4", "start": 2}, content=clip.read_bytes()
                    ).json()["name"] == "long-2.blurred.mp4"
    r = web.post("/files", params={"name": "long.mp4", "end": 2}, content=clip.read_bytes())
    assert r.status_code == 400 and "already" in r.json()["detail"]


def test_files_that_belong_together_become_one_copy(web, work, ffmpeg_video):
    a = ffmpeg_video("part1.mp4", seconds=2)
    for name in ("cam_1.mp4", "cam_2.mp4"):
        send(web, a, name)
    r = web.post("/files/join", json={"names": ["cam_1.blurred.mp4", "cam_2.blurred.mp4"]})
    assert r.status_code == 200, r.text
    [row] = web.get("/files").json()
    assert row["name"] == r.json()["name"] == "cam_1-joined.blurred.mp4"
    file = work.raw / row["name"]
    times = frame_times(file)
    assert len(times) == 120 and times == sorted(times)
    assert times[-1] == pytest.approx(3.97, abs=.05)
    assert blur.made_by(file) == blur.VERSION
    assert [int(s) for s, _ in work.seen(row["name"])["seconds"]] == [0, 1, 2, 3]
    assert facts(web, row)["facts"]["made"] == {"joined": 2}
    assert web.post("/files/join", json={"names": ["x.mp4", "y.mp4"]}).status_code == 404


# ---- the check of a copy ----
def test_the_study_knows_who_looked_through_a_copy(web, work, ffmpeg_video):
    row = send(web, ffmpeg_video("part1.mp4", seconds=2))
    seen = web.get(f"/files/{row['name']}/seen").json()
    assert [round(s) for s, _ in seen["seconds"]] == [0, 1] and seen["checked"] is None
    assert seen["seconds"][0][1][0] == pytest.approx([20 / 320, 20 / 180, 30 / 320, 30 / 180],
                                                     abs=.001)
    r = web.post("/videos", json=GIVEN | {"path": row["path"], "sure": ["small"]})
    assert [q["id"] for q in r.json()["ask"]] == ["unchecked"]
    every = [x["id"] for x in seen["look_for"]]
    r = web.post(f"/files/{row['name']}/checked", json={"who": "RP", "looked_for": every[1:]})
    assert r.status_code == 400 and "mirrors" in r.json()["detail"]
    r = web.post(f"/files/{row['name']}/checked", json={"who": "RP", "looked_for": every})
    assert r.status_code == 200
    v = facts(web, row, sure=["small"])
    assert v["facts"]["checked"]["by"] == "RP"
    file = work.seen_file(row["name"])
    assert file.exists() and web.delete(f"/videos/{v['id']}", params={"who": "RP", "number": 1})
    assert not file.exists()


def test_a_copy_can_be_stopped_and_leaves_nothing(web, work, ffmpeg_video, monkeypatch):
    def slow(image):
        work.discard("part1.blurred.mp4")
        return []
    monkeypatch.setattr(blur, "detector", lambda model: slow)
    web.post("/files", params={"name": "part1.mp4"},
             content=ffmpeg_video("part1.mp4", seconds=2).read_bytes())
    assert web.get("/files").json() == [] and not work.origins()
    assert not list(work.raw.iterdir()) and not list(work.incoming.iterdir())


# ---- adding, and the queue ----
@pytest.fixture
def two(web, work, ffmpeg_video):
    for n in (1, 2):
        shutil.copy(ffmpeg_video(f"q{n}.mp4", seconds=1 + n, size="640x480"), work.raw)
    return ["raw/q1.mp4", "raw/q2.mp4"]


def test_adding_answers_before_the_viewing_copy_is_made(work, two, monkeypatch):
    id_ = work.add_now(two[0], consent="c", camera="fixed", factory="f", worker="w1")
    assert work.state(id_) == "copying" and "gaps" not in work.store.video(id_)["facts"]
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    r = web.get(f"/videos/{id_}/file")
    assert r.status_code == 404 and "still being made" in r.json()["detail"]
    work.prepare(id_)
    assert work.state(id_) == "ready" and work.store.video(id_)["facts"]["gaps"] == []


def test_a_viewing_copy_that_fails_is_shown_and_made_at_the_next_start(work, two, monkeypatch):
    def full(*a):
        raise ValueError("No space left on device")
    id_ = work.add_now(two[0], consent="c", camera="fixed", factory="f", worker="w1")
    with monkeypatch.context() as m:
        m.setattr(arrivals, "make_proxy", full)
        work.prepare(id_)
    assert work.state(id_) == "failed" and "No space" in work.errors[id_]
    work.errors.clear()
    work.go_on()
    assert work.state(id_) == "ready"


def wait(ready):
    for _ in range(400):
        if ready():
            return
        time.sleep(.01)
    raise AssertionError("it never came")


def test_waiting_videos_change_places_and_can_be_stopped(web, work, two, monkeypatch):
    go, order = threading.Event(), []

    def slow(video, tell=None):
        order.append(video)
        go.wait(20)
    monkeypatch.setattr(work, "make_features", slow)
    first = threading.Thread(target=work.work_off, args=(1, 2, 3, 4))
    first.start()
    wait(lambda: order)
    work.work_off(5, 2)                         # joins the queue and comes back at once
    assert work.queue == [2, 3, 4, 5] and work.at_work()
    work.first(4)
    work.stop(3)
    with pytest.raises(ValueError, match="wait"):
        work.first(1)
    with pytest.raises(ValueError, match="nothing runs"):
        work.stop(3)
    go.set()
    first.join(20)
    assert order == [1, 4, 2, 5] and "stopped" in work.errors[3] and not work.at_work()


def test_stopping_features_keeps_the_finished_parts(web, work, two, monkeypatch):
    v = web.post("/videos", json=GIVEN | {"path": two[0]}).json()["id"]
    work.feature_file(v).unlink()
    real, begun = work._pace, []

    def pace(video, *far):
        if not begun:
            begun.append(video)
            r = web.post(f"/videos/{video}/work/stop")
            assert r.status_code == 200, r.text
        real(video, *far)
    monkeypatch.setattr(work, "_pace", pace)
    assert web.post(f"/videos/{v}/work/go-on").status_code == 200
    row = web.get(f"/videos/{v}").json()
    assert row["state"] == "failed" and row["error"] == "You stopped this."
    web.post(f"/videos/{v}/work/go-on")
    assert web.get(f"/videos/{v}").json()["state"] == "ready"


def test_learning_can_be_stopped_and_changes_nothing(study, monkeypatch):
    work, job = study[0], "made_up_box"
    real, heard = work._learned, []

    def learned(share):
        heard.append(share)
        if share > .2:
            work.stop("learn")
        real(share)
    monkeypatch.setattr(work, "_learned", learned)
    runs = len(work.store.runs(job))
    with pytest.raises(ValueError, match="stopped the learning"):
        work.learn(job, rounds=5)
    assert heard == sorted(heard) and heard[-1] < 1
    assert len(work.store.runs(job)) == runs and not work.stopping
    with pytest.raises(ValueError, match="nothing runs"):
        work.stop("learn")


# ---- smaller things ----
def test_the_viewing_copy_has_720_lines_when_there_is_room(work, web, two, monkeypatch, tmp_path):
    from collections import namedtuple
    room = namedtuple("usage", "total used free")
    for free, lines in ((60e9, 720), (20e9, 360)):
        with monkeypatch.context() as m:
            m.setattr(arrivals.shutil, "disk_usage", lambda p, free=free: room(0, 0, free))
            assert work.lines() == lines
    web.put("/settings", json={"who": "QA", "lines": 360})
    assert work.lines() == web.get("/settings").json()["lines_now"] == 360
    work.viewing_copy(work.root / two[0], tmp_path / "v.mp4")
    assert probe(tmp_path / "v.mp4").height == 360
    web.put("/settings", json={"who": "QA", "lines": 720})
    work.viewing_copy(work.root / two[0], tmp_path / "w.mp4")
    assert probe(tmp_path / "w.mp4").height == 480, "never more than the video has"


def test_a_second_camera_stands_beside_the_first(web, work, two):
    for file in two:
        web.post("/videos", json=GIVEN | {"path": file})
    r = web.put("/videos/1/beside", json={"who": "QA", "other": 2, "later": 1.23456})
    assert r.json()["facts"]["beside"] == {"video": 2, "later": 1.235}
    for wrong in (1, 9):
        assert web.put("/videos/1/beside", json={"who": "QA", "other": wrong}).status_code >= 400
    assert "beside" not in web.put("/videos/1/beside", json={"who": "QA"}).json()["facts"]


def test_the_ground_of_filming_and_its_day_are_kept(web, two):
    more = {"ground": "agreement", "noticed": "2026-11-30"}
    v = facts(web, {"path": two[0]}, facts=more)
    assert more.items() <= v["facts"].items()
    for wrong in ({"ground": "because"}, {"noticed": "30.11."}):
        assert web.patch("/videos/1", json={"who": "QA", "facts": wrong}).status_code == 400


def test_the_same_clip_is_cut_once(study, monkeypatch):
    from stepclock.app import routes
    work, job = study[0], "made_up_box"
    web, cut, real = TestClient(make_app(work), base_url="http://127.0.0.1"), [], routes.clip
    monkeypatch.setattr(routes, "clip", lambda *a: (cut.append(a), real(*a)))
    edge = work.store.rows(1, job)[0]["edges"][0]["id"]
    a, b = (web.get(f"/jobs/{job}/clip/{edge}").content for _ in range(2))
    assert a == b and len(cut) == 1
