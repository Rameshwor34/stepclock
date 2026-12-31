"""Bringing a video in, in a real browser: the camera, the area, the check, the second view."""
import json
import re
import subprocess
import time

import pytest

from stepclock.ingest import blur
from stepclock.ingest.probe import probe
from stepclock.repeats import Repeat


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
    assert .8 < made.seconds < 6 and made.fps > 5       # a busy computer begins late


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


def test_a_study_is_packed_and_a_task_comes_back_on_the_page(page, study, tmp_path):
    from stepclock import share
    from stepclock.app.db import Store
    work = study[0]
    page.fill("#who", "RP")
    page.click("#mode-results")
    page.click("#share > summary")
    page.click("#pack")
    with page.expect_download() as d:
        page.click("#pack-far a")
    d.value.save_as(tmp_path / "s.zip")
    share.unpack(tmp_path / "s.zip", tmp_path / "there")
    until(page, "!document.querySelector('#pack').disabled")
    assert not list(work.incoming.iterdir()), "the second copy is gone"
    with page.expect_download() as d:
        page.click("#task")
    d.value.save_as(tmp_path / "t.zip")
    page.set_input_files("#unpack-form [name=file]", str(tmp_path / "t.zip"))
    page.fill("#unpack-form [name=folder]", str(tmp_path / "other"))
    page.click("#unpack-form button")
    until(page, "/arrived whole/.test(document.querySelector('#message').textContent)")
    other = Store(tmp_path / "other" / share.DB)
    other.add_repeat(1, "made_up_box", study[2][0], split="exam", round=2, who="BB")
    (tmp_path / "a.json").write_text(json.dumps(share.answers(other, "made_up_box")))
    other.close()
    page.set_input_files("#take-answers", str(tmp_path / "a.json"))
    until(page, "/1 new repeat/.test(document.querySelector('#message').textContent)")
    assert len(work.store.rows(1, "made_up_box", round=2)) == 1


def test_the_page_says_how_well_somebody_labels(page, study):
    work = study[0]
    v = work.tour()
    t = work.store.video(v)["facts"]["truth"][0]
    work.store.add_repeat(v, "made_up_box", Repeat(t[0], dict(enumerate(t[1:], 1))), who="RP")
    page.evaluate("localStorage.removeItem('tour')")
    page.goto("about:blank")      # else the open page writes its own video into the address
    page.goto(f"{study[1].split('?')[0]}#video={v}&job=made_up_box&view=label")
    page.wait_for_selector("#plan-rows li", state="attached")
    page.select_option("#round", "1")
    if page.locator("#tour").is_hidden():
        page.evaluate("document.querySelector('#tour').hidden = false")
        page.evaluate("document.querySelector('#tour-score').hidden = false")
    page.click("#tour-score")
    until(page, "/labelled 1 of 9/.test(document.querySelector('#message').textContent)")
    assert "0.00 s from the truth" in page.inner_text("#message")


def test_the_page_turns_round_for_arabic_and_time_does_not(page):
    page.evaluate("document.documentElement.dir = 'rtl'")
    assert page.evaluate("getComputedStyle(document.querySelector('th, td')).textAlign") == "start"
    assert page.evaluate("getComputedStyle(document.querySelector('#strip')).direction") == "ltr"
    wide = "document.documentElement.scrollWidth <= innerWidth"
    assert page.evaluate(wide), "nothing hangs out at the side"


def test_minutes_count_only_while_somebody_works(page):
    page.evaluate("import('/static/spent.mjs').then((m) => { window.spent = m; })")
    until(page, "window.spent")
    page.keyboard.press("Shift")
    assert page.evaluate("spent.atWork()")
    assert not page.evaluate("(() => { const real = performance.now.bind(performance);"
                             "performance.now = () => real() + 61_000; const a = spent.atWork();"
                             "performance.now = real; return a; })()")


def test_a_wide_report_scrolls_and_does_not_push_the_page(page):
    page.evaluate("""() => { document.querySelector('#plan').open = true;
      const r = document.querySelector('#report'); r.hidden = false;
      r.innerHTML = '<table><tr>' + '<td>Seconds_of_every_method</td>'.repeat(20) + '</tr></table>';
    }""")
    wide, side = (page.evaluate(f"document.querySelector('{x}').getBoundingClientRect().right")
                  for x in ("#report", "#label-side"))
    assert wide <= side + 1
