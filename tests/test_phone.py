"""A phone may send a video over the local network, and nothing else."""
import hashlib
import json
import ssl
import subprocess
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from stepclock.app.api import make_app
from stepclock.app.phone import PART, Phone, certificate, fingerprint, phone_app
from stepclock.app.work import Work
from stepclock.ingest import blur

HOST = "https://192.168.1.5:8322"


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.setattr(blur, "detector", lambda model: lambda image: [])
    return Work(tmp_path, encoder="tiny")


@pytest.fixture
def phone(work):
    p = Phone(work)
    p.host = "192.168.1.5"
    return p


@pytest.fixture
def web(phone):
    return TestClient(phone_app(phone), base_url=HOST, headers={"x-code": phone.code})


def send(web, data, name="shop.mp4", part=50_000):
    id_ = web.post("/begin", json={"name": name, "size": len(data)}).json()["id"]
    at = 0
    while at < len(data):
        r = web.put(f"/part/{id_}", params={"at": at}, content=data[at:at + part])
        assert r.status_code == 200, r.text
        at = r.json()["at"]
    return id_


def test_a_video_from_the_phone_is_blurred_like_any_other(web, work, ffmpeg_video):
    clip = ffmpeg_video("phone.mp4", seconds=1).read_bytes()
    id_ = send(web, clip)
    assert web.post(f"/done/{id_}").status_code == 200
    for _ in range(100):
        if (state := web.get(f"/state/{id_}").json())["state"] != "blurring":
            break
        time.sleep(.05)
    assert state["state"] == "ready"
    assert [f["name"] for f in work.waiting()] == ["shop.blurred.mp4"]
    assert not any(work.incoming.iterdir())


def test_after_a_dropped_part_it_goes_on_at_the_right_place(web, work):
    data = bytes(range(256)) * 10
    id_ = web.post("/begin", json={"name": "a.mp4", "size": len(data)}).json()["id"]
    assert web.put(f"/part/{id_}", params={"at": 0}, content=data[:1000]).json() == {"at": 1000}
    # The answer got lost, so the phone sends the same part again, or one too far ahead.
    for at in (0, 2000):
        r = web.put(f"/part/{id_}", params={"at": at}, content=data[at:at + 100])
        assert r.status_code == 409 and r.json() == {"at": 1000}
    assert web.post(f"/done/{id_}").status_code == 400                  # not complete yet
    assert web.put(f"/part/{id_}", params={"at": 1000}, content=data[1000:]).json()["at"] == 2560
    [part] = work.incoming.iterdir()
    assert hashlib.sha256(part.read_bytes()).digest() == hashlib.sha256(data).digest()


def test_nothing_works_without_the_code(phone, work):
    stranger = TestClient(phone_app(phone), base_url=HOST)
    for headers in ({}, {"x-code": "guess"}):
        for method, path in (("post", "/begin"), ("put", "/part/x?at=0"), ("post", "/done/x"),
                             ("get", "/state/x")):
            assert getattr(stranger, method)(path, headers=headers).status_code == 403
    assert stranger.get("/").status_code == 200             # the page itself holds no secret
    assert phone.code not in stranger.get("/").text
    assert not any(work.incoming.iterdir())


def test_the_study_cannot_be_reached_from_the_phone(web):
    for path in ("/jobs", "/videos", "/files", "/computer", "/openapi.json", "/static/app.mjs",
                 "/phone", "/docs"):
        assert web.get(path).status_code == 404, path


def test_the_open_page_gives_no_other_file(phone, work):
    """Before the first version was ready, ?name=... would have read any file of the laptop."""
    (work.root / "secret.txt").write_text("a label")
    stranger = TestClient(phone_app(phone), base_url=HOST)
    page = stranger.get("/").text
    for name in ("app.mjs", str(work.root / "secret.txt"), "../../../pyproject.toml"):
        for path in ("/", "/phone.mjs", "/style.css"):
            r = stranger.get(path, params={"name": name})
            assert "a label" not in r.text and "[project]" not in r.text
        assert stranger.get("/", params={"name": name}).text == page


def test_a_camera_can_read_the_picture():
    import re

    import cv2
    import numpy as np

    from stepclock.app.phone import qr
    address = "https://192.168.100.200:8322/#" + "aB3_-" * 4
    svg = qr(address)
    n = int(re.search(r'viewBox="0 0 (\d+)', svg)[1])
    pic = np.full((n, n), 255, np.uint8)
    for x, y in re.findall(r"M(\d+) (\d+)h1", svg):
        pic[int(y), int(x)] = 0
    text, *_ = cv2.QRCodeDetector().detectAndDecode(np.kron(pic, np.ones((8, 8), np.uint8)))
    assert text == address


def test_another_site_or_another_address_is_refused(phone, web):
    r = web.post("/begin", json={"name": "a.mp4", "size": 5}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    other = TestClient(phone_app(phone), base_url="https://evil.example")
    assert other.get("/").status_code == 400


def test_more_than_announced_is_not_written(web, work):
    id_ = web.post("/begin", json={"name": "a.mp4", "size": 10}).json()["id"]
    assert web.put(f"/part/{id_}", params={"at": 0}, content=b"x" * 11).status_code == 400
    assert web.post("/begin", json={"name": "b.mp4", "size": 0}).status_code == 422
    big = web.post("/begin", json={"name": "c.mp4", "size": PART * 3}).json()["id"]
    assert web.put(f"/part/{big}", params={"at": 0}, content=b"x" * (PART + 1)).status_code == 400
    assert sum(f.stat().st_size for f in work.incoming.iterdir()) == 0
    assert web.post("/begin", json={"name": "x.exe", "size": 5}).status_code == 400


def test_turning_it_off_throws_half_a_video_away(phone, web, work):
    id_ = web.post("/begin", json={"name": "a.mp4", "size": 100}).json()["id"]
    web.put(f"/part/{id_}", params={"at": 0}, content=b"x" * 50)
    old = phone.code
    phone.stop()
    assert not any(work.incoming.iterdir()) and work.waiting() == []
    assert phone.code != old and web.get(f"/state/{id_}").status_code == 403


def test_the_owner_turns_it_on_and_the_line_is_encrypted(work, monkeypatch):
    monkeypatch.setattr("stepclock.app.phone.own_address", lambda: "127.0.0.1")
    with TestClient(make_app(work), base_url="http://127.0.0.1") as page:
        assert page.get("/phone").json() == {"on": False}
        assert page.get("/phone/qr.svg").status_code == 404
        r = page.post("/phone")
        assert r.status_code == 200, r.text
        info = page.get("/phone").json()
        assert info["on"] and info["address"].startswith("https://127.0.0.1:")
        address, code = info["address"].split("/#")
        qr = page.get("/phone/qr.svg")
        assert qr.headers["content-type"] == "image/svg+xml" and "<svg" in qr.text
        try:
            with pytest.raises(httpx.ConnectError):         # a stranger's certificate is noticed
                httpx.get(address)
            trust = ssl.create_default_context(cadata=info["certificate"])
            r = httpx.post(f"{address}/begin", json={"name": "a.mp4", "size": 5}, verify=trust,
                           headers={"x-code": code})
            assert r.status_code == 200 and r.json()["id"]
        finally:
            assert page.delete("/phone").json() == {"on": False}
        with pytest.raises(httpx.TransportError):
            httpx.get(address, verify=trust)


def test_it_turns_itself_off(phone, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("stepclock.app.phone.time.monotonic", lambda: now[0])
    phone.touch()
    now[0] += 29 * 60
    assert not phone.forgotten()
    now[0] += 2 * 60
    assert phone.forgotten()


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("stepclock.app.phone.time.monotonic", lambda: now[0])
    return now


def test_an_upload_that_was_left_does_not_keep_it_on(phone, web, work, clock):
    """SECURITY.md promises 30 minutes. A video that never arrived counted as work for ever."""
    phone.touch()
    id_ = web.post("/begin", json={"name": "a.mp4", "size": 100}).json()["id"]
    web.put(f"/part/{id_}", params={"at": 0}, content=b"x" * 50)
    assert [f["state"] for f in work.waiting()] == ["arriving"]
    clock[0] += 29 * 60
    assert not phone.forgotten()
    clock[0] += 2 * 60
    assert phone.forgotten()
    # What is whole and being blurred is work, however long that takes.
    web.put(f"/part/{id_}", params={"at": 50}, content=b"x" * 50)
    phone.finish(id_)
    clock[0] += 60 * 60
    assert [f["state"] for f in work.waiting()] == ["blurring"] and not phone.forgotten()


def test_the_same_video_can_be_sent_again_after_a_minute_of_silence(web, work, clock):
    first = web.post("/begin", json={"name": "a.mp4", "size": 100}).json()["id"]
    web.put(f"/part/{first}", params={"at": 0}, content=b"x" * 50)
    r = web.post("/begin", json={"name": "a.mp4", "size": 100})
    assert r.status_code == 400 and "already" in r.json()["detail"]
    clock[0] += 61
    assert web.post("/begin", json={"name": "a.mp4", "size": 100}).status_code == 200
    assert web.get(f"/state/{first}").status_code == 404
    [copy] = work.incoming.iterdir()
    assert copy.stat().st_size == 0             # the half with faces is gone


def test_no_more_than_two_arrive_at_once(web, clock):
    for name in ("a.mp4", "b.mp4"):
        assert web.post("/begin", json={"name": name, "size": 5}).status_code == 200
    r = web.post("/begin", json={"name": "c.mp4", "size": 5})
    assert r.status_code == 400 and "two videos" in r.json()["detail"]


def test_it_turns_itself_off_after_many_wrong_codes(phone):
    phone.server = type("Server", (), {"should_exit": False})()     # as if it were on
    phone.certificate = certificate("192.168.1.5")[0].decode()
    stranger = TestClient(phone_app(phone), base_url=HOST)
    for _ in range(30):                                     # a phone asks for an icon, for example
        stranger.get("/favicon.ico")
    assert phone.info()["on"]
    for n in range(20):
        stranger.get("/state/x", headers={"x-code": f"guess {n}"})
    for _ in range(100):
        if not phone.server:
            break
        time.sleep(.02)
    info = phone.info()
    assert info["on"] is False and "20 wrong codes" in info["why"]


def test_the_laptop_shows_what_the_phone_can_compare():
    cert, _ = certificate("192.168.1.5")
    want = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.decode())).hexdigest().upper()
    said = fingerprint(cert.decode())
    assert said.replace(":", "") == want and said.count(":") == 31


def phone_file(path, kind):
    """What a phone writes: held upright with the turn only noted, with sound, a place and, on newer
    ones, HEVC with HDR."""
    turned = path.with_name("flat.mov")
    codec = (["-c:v", "libx265", "-x265-params", "log-level=none", "-pix_fmt", "yuv420p10le",
              "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace",
              "bt2020nc", "-tag:v", "hvc1"] if kind == "iPhone" else
             ["-c:v", "libx264", "-qp", "8", "-pix_fmt", "yuv420p"])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=s=640x360:r=30:d=4,noise=alls=40:allf=t", "-f", "lavfi", "-i",
                    "sine=440:d=4", *codec, "-c:a", "aac", "-metadata", "location=+27.7+85.3/",
                    str(turned)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(turned),
                    "-c", "copy", str(path)], check=True)
    return path


@pytest.mark.parametrize("kind, screen, language", [("Android", (412, 839), "de"),
                                                    ("iPhone", (390, 664), "ne")])
def test_a_browser_with_the_screen_of_a_phone_sends_its_video(
        browser, work, tmp_path, monkeypatch, kind, screen, language):
    """The real page over its real encrypted address. It stands in for a phone, not for a hand that
    holds one: only the screen, the touch and the file are those of a phone."""
    monkeypatch.setattr("stepclock.app.phone.own_address", lambda: "127.0.0.1")
    if kind == "iPhone" and "libx265" not in subprocess.run(
            ["ffmpeg", "-v", "error", "-encoders"], capture_output=True, text=True).stdout:
        pytest.skip("this ffmpeg writes no HEVC")
    clip = phone_file(tmp_path / f"IMG 0042 {kind}.MOV", kind)
    assert clip.stat().st_size > 1_000_000
    phone = Phone(work)
    phone.start()
    context = browser.new_context(ignore_https_errors=True, is_mobile=True, has_touch=True,
                                  device_scale_factor=3, locale=language,
                                  viewport={"width": screen[0], "height": screen[1]})
    try:
        page = context.new_page()
        dropped = []

        def flaky(route):
            """The first two parts get lost, as in a hall with bad Wi-Fi."""
            if len(dropped) < 2:
                dropped.append(route.request.url)
                route.abort()
            else:
                route.continue_()
        page.route("**/part/**", flaky)
        for _ in range(100):
            if phone.server.started:
                break
            time.sleep(.05)
        page.goto(f"https://127.0.0.1:{phone.port}/#{phone.code}")
        words = json.loads(Path(f"stepclock/languages/{language}.json").read_text("utf-8"))
        words = words["machine"] | words["checked"]
        page.get_by_text(words["Send a video to Stepclock"]).first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("label.big").bounding_box()["height"] >= 44     # for a thumb
        page.locator("#pick").set_input_files(str(clip))
        done = words["Done. Watch the blurred copy on the laptop before you delete the video here."]
        page.get_by_text(done).wait_for(timeout=60_000)
        assert len(dropped) == 2
    finally:
        context.close()
        phone.stop()
    [copy] = work.waiting()
    file = next(work.incoming.parent.rglob(copy["name"]))
    said = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(file)],
        capture_output=True, text=True, check=True).stdout)
    assert [s["codec_type"] for s in said["streams"]] == ["video"]
    assert (said["streams"][0]["width"], said["streams"][0]["height"]) == (360, 640)
    assert "location" not in str(said["format"].get("tags", {})).lower()
