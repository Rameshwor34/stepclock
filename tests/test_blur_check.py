"""The count of missed faces. A wrong count would be worse than none."""
import importlib.util
import json

import pytest

from stepclock.ingest import blur

spec = importlib.util.spec_from_file_location("blur_check", "scripts/blur_check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def test_pictures_are_taken_marked_in_a_browser_and_counted(
        browser, tmp_path, monkeypatch, ffmpeg_video, capsys):
    monkeypatch.setattr(blur, "detector", lambda model: lambda image: [(32, 18, 32, 36)])
    folder = tmp_path / "faces"
    check.take(folder, [ffmpeg_video("a1.mp4", seconds=2), ffmpeg_video("a2.mp4", seconds=2)], 4,
               "none")
    assert len(list(folder.glob("*.jpg"))) == 4
    with pytest.raises(FileExistsError):
        check.take(folder, [ffmpeg_video("a1.mp4", seconds=2)], 1, "none")
    page = browser.new_page()
    page.goto((folder / "mark.html").as_uri())
    page.wait_for_function("document.querySelector('#i').complete")
    box = page.locator("#i").bounding_box()

    def mark(x, y, r):
        page.mouse.move(box["x"] + x * box["width"], box["y"] + y * box["height"])
        page.mouse.down()
        page.mouse.move(box["x"] + x * box["width"], box["y"] + (y + r) * box["height"])
        page.mouse.up()
    mark(.15, .2, .1)                       # hidden
    mark(.7, .7, .02)                       # missed, and small
    mark(.5, .5, .1)                        # a slip of the hand, taken back
    page.locator("#p i").nth(2).click()
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    with page.expect_download() as d:
        page.click("#save")
    d.value.save_as(folder / "marks.json")
    page.close()
    rows = {name: (n, missed) for name, n, missed in check.count(folder)}
    assert rows["all"] == (2, 1) and rows["height 2 to 5%"] == (1, 1)
    assert rows["height larger than 15%"] == (1, 0) and rows["clip a1.mp4"] == (2, 1)
    assert "9.5 to 90.5%" in capsys.readouterr().out


def test_a_picture_that_nobody_looked_at_stops_the_count(tmp_path):
    (tmp_path / "found.json").write_text(json.dumps({"version": 3, "pictures": {
        "a.jpg": {"clip": "a", "boxes": []}}}))
    (tmp_path / "marks.json").write_text("{}")
    with pytest.raises(SystemExit, match="not looked at"):
        check.count(tmp_path)


def test_the_range_of_a_share_is_honest_for_few_faces():
    assert check.between(0, 20) == pytest.approx((0, 16.1), abs=.1)
    assert check.between(10, 100) == pytest.approx((5.5, 17.4), abs=.1)
    assert check.between(0, 0) == (0, 100)
