"""More of the page in a real browser: the player, corrections, and what the page remembers."""
import re
from datetime import date, timedelta

import pytest

from stepclock.sheet import load

expect = pytest.importorskip("playwright.sync_api").expect
SHEET = load("configs/jobs/made_up_box.yaml")


def at(page):
    return page.evaluate("document.querySelector('#player').currentTime")


def review(page, who="QA"):
    page.fill("#who", who)
    page.click("#mode-review")
    expect(page.locator("#stats tbody tr")).to_have_count(6)


def label(page, who="QA"):
    page.fill("#who", who)
    page.select_option("#round", "1")
    expect(page.locator("#labels tbody tr")).to_have_count(4)


def test_a_repeat_opens_and_its_edge_moves_without_a_mouse(page, study):
    work, _, truth = study
    label(page)
    page.locator("#labels button", has_text="Edges").first.focus()
    page.keyboard.press("Enter")
    expect(page.locator("#open-repeat")).to_be_visible()
    expect(page.locator("#open-edges tbody tr")).to_have_count(6)
    page.evaluate("(t) => { document.querySelector('#player').currentTime = t; }",
                  truth[0].ends[1] + .3)
    page.wait_for_timeout(200)
    page.locator("#open-edges tr", has_text="End of Slide in").get_by_text("The edge is here"
                                                                            ).click()
    expect(page.locator("#open-edges tr", has_text="End of Slide in")).to_contain_text(
        f"{truth[0].ends[1] + .3:05.2f}")
    [old, new] = work.store.history(1, 1)
    assert old["seconds"] == truth[0].ends[1] and new["who"] == "QA"
    page.locator("#open-edges tr", has_text="End of Slide in").get_by_text("Earlier values").click()
    expect(page.locator("#open-edges .hint")).to_have_count(2)
    page.fill("#open-note", "left hand")
    page.keyboard.press("Tab")
    page.wait_for_function("() => document.querySelector('#message').textContent === ''")
    page.wait_for_timeout(300)
    assert work.store.repeat_row(1)["note"] == "left hand"


def test_every_row_can_be_reached_with_the_keyboard(page):
    label(page)
    for table in ("#labels", "#queue"):
        if table == "#queue":
            page.click("#mode-review")
            expect(page.locator("#queue tbody tr")).to_have_count(6)
        assert page.evaluate("""(t) => [...document.querySelectorAll(t + ' tbody tr')]
            .every((r) => r.querySelector('button'))""", table)
        assert page.evaluate("""(t) => [...document.querySelectorAll(t + ' thead th')]
            .every((h) => h.scope === 'col')""", table)


def test_a_removed_repeat_comes_back_with_undo(page, study):
    label(page)
    page.locator("#labels button", has_text="Remove").first.click()
    expect(page.locator("#labels tbody tr")).to_have_count(3)
    page.locator("#message button").click()
    expect(page.locator("#labels tbody tr")).to_have_count(4)


def test_backspace_opens_the_repeat_that_was_saved_last(page, study):
    label(page)
    page.evaluate("document.querySelector('#player').currentTime = 50")
    page.click("#begin")
    for n in range(1, 6):
        page.evaluate("(t) => { document.querySelector('#player').currentTime = t; }", 50 + n)
        page.wait_for_timeout(60)
        page.keyboard.press("Enter" if n % 2 else str(n))
    expect(page.locator("#labels tbody tr")).to_have_count(5)
    page.keyboard.press("Backspace")
    expect(page.locator("#labels tbody tr")).to_have_count(4)
    expect(page.locator("#steps li").nth(3)).to_contain_text("0:54.00")
    page.evaluate("document.querySelector('#player').currentTime = 55.5")
    page.wait_for_timeout(60)
    page.keyboard.press("5")
    expect(page.locator("#labels tbody tr")).to_have_count(5)
    assert study[0].store.repeats(1, SHEET.job, approved=1)[-1][1].ends[5] == pytest.approx(55.5)


def test_an_open_repeat_survives_a_reload(page):
    label(page)
    page.evaluate("document.querySelector('#player').currentTime = 50")
    page.click("#begin")
    page.evaluate("document.querySelector('#player').currentTime = 51.25")
    page.wait_for_timeout(60)
    page.keyboard.press("1")
    expect(page.locator("#steps li").first).to_contain_text("0:51.25")
    page.reload()
    page.select_option("#round", "1")
    expect(page.locator("#steps li").first).to_contain_text("0:51.25")
    expect(page.locator("#message")).to_contain_text("is back")


def test_the_player_has_a_bar_a_strip_and_a_line_of_the_whole_video(page):
    label(page)
    page.locator("#seek").focus()
    before = at(page)
    page.keyboard.press("ArrowRight")
    assert at(page) != before
    box = page.locator("#whole").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + 3)
    middle = page.evaluate("document.querySelector('#player').duration / 2")
    assert at(page) == pytest.approx(middle, abs=.5)
    expect(page.locator("#whole span")).to_have_count(4)
    here = at(page)
    box = page.locator("#strip").bounding_box()
    page.mouse.click(box["x"] + box["width"] * .75, box["y"] + 20)
    assert at(page) > here + 1


def test_an_edge_is_pulled_on_the_strip(page, study):
    label(page)
    page.locator("#labels button").first.click()
    page.wait_for_timeout(200)
    edge = study[0].store.edges(1)[1]
    b = page.locator(f"#strip b[data-edge='{edge['id']}']").bounding_box()
    x, y = b["x"] + b["width"] / 2, b["y"] + 20
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 6, y)
    page.mouse.move(x + 12, y)
    page.mouse.up()
    page.wait_for_function("() => document.querySelector('#message').textContent === ''")
    page.wait_for_timeout(400)
    [old, new] = study[0].store.history(1, 1)
    assert .05 < new["seconds"] - old["seconds"] < 2 and new["source"] == "person"


def test_an_arrow_key_moves_by_one_picture_of_this_video(page):
    page.evaluate("document.querySelector('#player').currentTime = 2")
    page.keyboard.press("ArrowRight")
    assert at(page) == pytest.approx(2 + 1 / 15, abs=.002)    # drawn with 15 a second


def test_the_letter_keys_can_be_switched_off(page):
    label(page)
    page.uncheck("#keys")
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("s")
    expect(page.locator("#begin")).to_have_class(re.compile("next"))
    page.reload()
    expect(page.locator("#keys")).not_to_be_checked()


def test_a_video_is_deleted_only_after_its_number_was_typed(page, study):
    page.fill("#who", "QA")
    page.click("#about summary")
    page.click("#delete-video")
    expect(page.locator("#ask-yes")).to_be_disabled()
    page.fill("#ask-word", "2")
    expect(page.locator("#ask-yes")).to_be_disabled()
    page.fill("#ask-word", "1")
    page.click("#ask-yes")
    expect(page.locator("#message")).to_contain_text("Deleted video 1")
    expect(page.locator("#video option")).to_have_count(0)
    assert study[0].store.videos() == [] and not list(study[0].raw.glob("*"))


def test_what_was_typed_about_the_video_is_corrected_on_the_page(page, study):
    page.fill("#who", "QA")
    page.click("#about summary")
    page.fill("#about-form [name=worker]", "W77")
    page.click("#about-form button")
    expect(page.locator("#message")).to_contain_text("Saved")
    expect(page.locator("#video")).to_contain_text("W77")


def test_a_deadline_shows_at_the_top_of_the_page(page, study):
    expect(page.locator("#due")).to_be_hidden()
    soon = (date.today() + timedelta(days=2)).isoformat()
    study[0].store.change_video(1, "QA", delete_after=soon)
    page.reload()
    expect(page.locator("#due")).to_contain_text(soon)


def test_another_window_notices_a_change(page, study):
    label(page)
    other = page.context.new_page()
    other.goto(page.url)
    expect(other.locator("#plan-rows li").first).to_be_attached()
    label(other)
    other.locator("#labels button", has_text="Remove").first.click()
    expect(other.locator("#labels tbody tr")).to_have_count(3)
    page.select_option("#split", "tune")
    expect(page.locator("#changed")).to_be_visible()
    expect(other.locator("#changed")).to_be_hidden()


def test_a_reload_comes_back_to_the_same_moment_and_view(page):
    review(page)
    page.evaluate("document.querySelector('#player').currentTime = 30")
    page.wait_for_function("() => /review.*at=30/.test(location.hash)")
    page.reload()
    expect(page.locator("#review-side")).to_be_visible()
    page.wait_for_function(
        "() => Math.abs(document.querySelector('#player').currentTime - 30) < .2")


def test_an_order_that_needs_no_plan_asks_for_none(page):
    review(page)
    page.click("#next")
    asked = []
    page.on("request", lambda r: asked.append(r.url))
    page.click("#accept")
    expect(page.locator("#totals")).to_contain_text("5 normal")
    assert not [u for u in asked if u.endswith("/ready")]


@pytest.mark.parametrize("dark", [False, True])
def test_borders_of_fields_can_be_seen(page, dark):
    """The accessibility standard asks for 3 to 1 between the line of a field and its ground."""
    page.select_option("#theme", "dark" if dark else "light")
    ratio = page.evaluate("""() => {
      const light = (c) => { const p = document.createElement('canvas').getContext('2d');
        p.fillStyle = c; p.fillRect(0, 0, 1, 1); const d = p.getImageData(0, 0, 1, 1).data;
        const f = (v) => v < 11 ? v / 3294.6 : ((v / 255 + .055) / 1.055) ** 2.4;
        return .2126 * f(d[0]) + .7152 * f(d[1]) + .0722 * f(d[2]); };
      const s = getComputedStyle(document.querySelector('#who'));
      const [a, b] = [light(s.borderTopColor), light(s.backgroundColor)].sort((x, y) => y - x);
      return (a + .05) / (b + .05); }""")
    assert ratio >= 3
