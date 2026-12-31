"""Bringing a video in, in a real browser: the camera, the area, the check, the second view."""
import re
import subprocess
import time

import pytest

from stepclock.ingest import blur
from stepclock.ingest.probe import probe


def until(page, true, seconds=30.):
    """page.wait_for_function would need eval(), which the page forbids."""
    end = time.monotonic() + seconds
    while not page.evaluate(true):
        assert time.monotonic() < end, f"{true}: {page.inner_text('#message')}"
        page.wait_for_timeout(40)


@pytest.fixture
def add(page, study, monkeypatch):
    monkeypatch.setattr(blur, "detector", lambda model, limit=.6: (
        lambda image: [(30, 20, 40, 40)]))
    page.fill("#who", "RP")
    page.eval_on_selector("#add", "e => { e.open = true; }")
    page.wait_for_selector("#bring", state="visible")
    return page


def film(study):
    return str(study[0].raw / "box.mp4")


def test_an_area_and_a_part_are_chosen_on_the_picture(add, study):
    add.set_input_files("#pick", film(study))
    add.click("#cut > summary")
    add.wait_for_selector("#cut-picture", state="visible")
    box = add.locator("#cut-picture").bounding_box()
    add.mouse.move(box["x"] + .1 * box["width"], box["y"] + .2 * box["height"])
    add.mouse.down()
    add.mouse.move(box["x"] + .6 * box["width"], box["y"] + .9 * box["height"], steps=4)
    add.mouse.up()
    assert [add.input_value(f"#cut [name={k}]") for k in ("left", "top", "wide", "high")] == [
        "10", "20", "50", "70"]
    assert add.locator("#cut-area").is_visible()
    add.eval_on_selector("#cut-video", "v => { v.currentTime = 2; }")
    until(add, "document.querySelector('#cut-video').currentTime === 2")
    add.click("#cut-from")
    add.fill("#cut [name=end]", "5")
    add.click("#bring")
    add.wait_for_selector("#waiting >> text=Use this one", timeout=30000)
    work = study[0]
    whole, part = probe(work.raw / "box.mp4"), probe(work.raw / "box.blurred.mp4")
    assert part.seconds == pytest.approx(3, abs=.1)
    assert abs(part.width - whole.width / 2) <= 2 and abs(part.height - .7 * whole.height) <= 2
    assert add.input_value("#cut [name=left]") == "0", "the next video starts from the whole again"


def test_a_copy_is_looked_through_and_the_study_knows_by_whom(add, study):
    add.set_input_files("#pick", film(study))
    add.click("#cut > summary")
    add.fill("#cut [name=end]", "4")
    add.click("#bring")
    add.click("#waiting >> text=Look through it", timeout=30000)
    add.wait_for_selector("#copy-boxes i")
    assert re.search("Second 1 of 4. Seen: 1. Hidden here: 1", add.inner_text("#copy-far"))
    add.click("#copy-run")
    until(add, "/Seen: 4/.test(document.querySelector('#copy-far').textContent)")
    add.click("#copy-bare")
    assert "in every one" in add.inner_text("#copy-far")
    add.click("#copy-checked")
    until(add, "/tick them/.test(document.querySelector('#copy-said').textContent)")
    for box in add.query_selector_all("#copy-look input"):
        box.check()
    add.click("#copy-checked")
    add.wait_for_selector("#copy-dialog", state="hidden")
    assert study[0].origins()["box.blurred.mp4"]["checked"]["by"] == "RP"
    assert add.input_value("#add-form [name=path]") == "raw/box.blurred.mp4"
    add.fill("#add-form [name=consent]", "C2")
    add.fill("#add-form [name=factory]", "f")
    add.fill("#add-form [name=worker]", "w2")
    add.select_option("#add-form [name=ground]", "notice")
    add.click("#add-video")
    add.click("#ask-yes")                       # the drawn picture is small
    until(add, "/features are ready/.test(document.querySelector('#message').textContent)",
          60)
    facts = study[0].store.video(2)["facts"]
    assert facts["ground"] == "notice" and facts["checked"]["by"] == "RP"


def test_a_camera_at_this_computer_records_into_the_study(add, study):
    add.click("#camera > summary")
    add.click("#camera-open")
    until(add, "!document.querySelector('#camera-start').disabled")
    add.click("#camera-start")
    until(add, "/0:0[3-9]/.test(document.querySelector('#camera-far').textContent)")
    add.click("#camera-start")
    until(add, "/Recorded/.test(document.querySelector('#camera-far').textContent)")
    assert add.evaluate("document.querySelector('#camera-video').srcObject") is None, "off"
    add.click("#bring")
    add.wait_for_selector("#waiting >> text=Look through it", timeout=40000)
    [name] = [n for n in study[0].origins() if n.startswith("recorded-20")]
    made = probe(study[0].raw / name)
    assert made.seconds == pytest.approx(3, abs=1.5) and made.fps > 8


def test_two_cameras_move_together(page, study):
    work, _, _ = study
    subprocess.run(["ffmpeg", "-v", "error", "-ss", "2", "-i", film(study), "-c:v", "libx264",
                    str(work.raw / "side.mp4")], check=True)
    work.add("raw/side.mp4", consent="c", camera="fixed", factory="f", worker="w1")
    page.reload()
    page.wait_for_selector("#plan-rows li", state="attached")
    page.fill("#who", "RP")
    page.click("#about > summary")
    page.select_option("#beside-which", "2")
    page.wait_for_selector("#beside-video", state="visible")
    until(page, "document.querySelector('#beside-video').readyState >= 2")
    page.eval_on_selector("#player", "p => { p.currentTime = 7; }")
    page.eval_on_selector("#beside-video", "p => { p.currentTime = 5; }")
    until(page, "document.querySelector('#beside-video').currentTime === 5")
    page.click("#beside-same")
    until(page, "/move together/.test(document.querySelector('#message').textContent)")
    assert work.store.video(1)["facts"]["beside"] == {"video": 2, "later": 2}
    page.eval_on_selector("#player", "p => { p.currentTime = 9; }")
    until(page, "Math.abs(document.querySelector('#beside-video').currentTime - 7) < .05")
