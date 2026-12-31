"""The page in a real browser. jsdom, which the other page tests use, knows no layout, no focus
and no video, and several faults got through because of that.

Needs `pip install playwright` and `playwright install chromium`. STEPCLOCK_BROWSER names another
browser: `msedge`, or the path of a Chromium. Without any of them these tests are skipped.
"""
import os
import threading
from pathlib import Path

import pytest

from stepclock.app import launch
from stepclock.app.work import Work
from stepclock.demo import draw
from stepclock.sheet import load
from stepclock.words import languages

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect
SHEET = load("configs/jobs/made_up_box.yaml")


@pytest.fixture(scope="module")
def browser():
    wanted = os.environ.get("STEPCLOCK_BROWSER", "")
    how = {"executable_path": wanted} if os.sep in wanted else {"channel": wanted} if wanted else {}
    with playwright.sync_playwright() as p:
        try:
            b = p.chromium.launch(args=["--no-sandbox"] if os.name == "posix" else [], **how)
        except playwright.Error as e:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no browser here: {str(e).splitlines()[0]}")
        yield b
        b.close()


@pytest.fixture
def study(tmp_path):
    """Four labelled repeats and one guess that waits for a person."""
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(SHEET)
    truth = draw(work.root / "raw" / "box.mp4", repeats=5)
    v = work.add("raw/box.mp4", consent="synthetic", camera="fixed", factory="f", worker="w1")
    work.make_features(v)
    for r in truth[:4]:
        work.store.add_repeat(v, SHEET.job, r, split="learn", who="AA")
    work.store.add_repeat(v, SHEET.job, truth[4], source="model",
                          reason="Check for step 2: Lift")
    server, up = launch.server(work, 0), threading.Event()
    server.config.port = 0
    thread = threading.Thread(target=launch.run, args=(server, lambda _: up.set()), daemon=True)
    thread.start()
    assert up.wait(20)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield work, f"http://127.0.0.1:{port}/?key={server.key}", truth
    server.should_exit = True
    thread.join(20)
    work.store.db.close()


@pytest.fixture
def page(browser, study):
    context = browser.new_context(viewport={"width": 1366, "height": 820}, locale="en-US")
    p, wrong = context.new_page(), []
    p.on("pageerror", lambda e: wrong.append(str(e)))
    p.on("console", lambda m: wrong.append(m.text) if m.type == "error" else None)
    p.goto(study[1])
    expect(p.locator("#plan-rows li").first).to_be_attached()
    yield p
    context.close()
    assert not [w for w in wrong if "400" not in w and "404" not in w], "errors in the console"


def review(page, who="QA"):
    page.fill("#who", who)
    page.click("#mode-review")
    expect(page.locator("#stats tbody tr")).to_have_count(6)


def tab_to(page, id_):
    """Walk with the Tab key, as a person without a mouse does."""
    page.evaluate("document.activeElement.blur()")
    for _ in range(120):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.id") == id_:
            return
    raise AssertionError(f"#{id_} cannot be reached with Tab")


def approved(work):
    return sum(r["approved"] for r in work.store.rows(None, SHEET.job))


def test_the_key_does_not_stay_in_the_address(page):
    assert page.url.endswith("/") and "key" not in page.url


def test_space_presses_the_button_that_has_the_focus(page):
    tab_to(page, "mode-review")
    page.keyboard.press("Space")
    expect(page.locator("#review-side")).to_be_visible()
    page.evaluate("document.querySelector('#add summary').focus()")
    page.keyboard.press("Space")
    expect(page.locator("#add")).to_have_attribute("open", "")
    assert page.evaluate("document.querySelector('#player').paused")


def test_enter_on_a_button_in_review_does_only_what_the_button_says(page, study):
    """Enter on "Dismiss guess" accepted the guess."""
    work = study[0]
    review(page)
    page.on("dialog", lambda d: d.dismiss())
    for id_ in ("around", "next", "divide", "dismiss", "mode-review", "learn"):
        page.click("#next")
        tab_to(page, id_)
        page.keyboard.press("Enter")
        page.wait_for_timeout(120)
        assert approved(work) == 4, f"Enter on #{id_} accepted a repeat"
    page.click("#next")
    tab_to(page, "accept")
    page.keyboard.press("Enter")
    expect(page.locator("#totals")).to_contain_text("5 normal")


def test_after_a_click_with_the_mouse_the_keys_of_the_video_go_on(page, study):
    review(page)
    page.click("#next")
    page.keyboard.press("Enter")                # as the label on the button says
    expect(page.locator("#totals")).to_contain_text("5 normal")
    assert approved(study[0]) == 5


def test_no_key_works_behind_an_open_window(page, study):
    review(page)
    page.click("#next")
    page.click("#rate")
    expect(page.locator("#rate-dialog")).to_be_visible()
    page.evaluate("document.querySelector('#cancel-rate').focus()")
    page.keyboard.press("d")
    page.keyboard.press("Enter")                # presses Cancel
    expect(page.locator("#rate-dialog")).to_be_hidden()
    assert approved(study[0]) == 4 and len(study[0].store.rows(None, SHEET.job)) == 5


def test_nothing_is_wider_than_the_screen_in_any_language(page):
    review(page)
    # The standard time must show without scrolling the table sideways.
    assert page.evaluate("""() => { const t = document.querySelector('#stats');
        const right = t.parentElement.getBoundingClientRect().right;
        return [...t.querySelectorAll('th')].slice(1, 3)
          .every((h) => h.getBoundingClientRect().right <= right + 1); }""")
    for language in (*[la for la in languages() if la != "en"], "en"):
        page.select_option("#language", language)
        page.wait_for_function("(l) => document.documentElement.lang === l && "
                               "document.querySelector('#language').value === l", arg=language)
        review(page)
        for width in (390, 1366):
            page.set_viewport_size({"width": width, "height": 820})
            assert page.evaluate("document.body.scrollWidth <= innerWidth"), (language, width)


def test_a_guess_is_split_dismissed_accepted_rated_and_approved(page, study, tmp_path):
    truth = study[2]
    review(page)
    page.click("#next")
    expect(page.locator("#question")).to_contain_text("Lift")
    page.on("dialog", lambda dialog: dialog.accept())
    middle = (truth[4].start + truth[4].end) / 2
    plays = page.evaluate("document.querySelector('video').readyState > 0")
    if plays:
        page.evaluate("(t) => { document.querySelector('video').currentTime = t; }", middle)
        page.click("#divide")
        expect(page.locator("#queue tbody tr")).to_have_count(12)
        page.click("#dismiss")
        expect(page.locator("#queue tbody tr")).to_have_count(6)
        expect(page.locator("#dismiss")).to_be_enabled()        # the other half is chosen now
    page.click("#accept")
    expect(page.locator("#totals")).to_contain_text("5 normal")
    page.click("#rate")
    page.click("#save-rate")                    # empty: the browser stops it
    expect(page.locator("#rate-dialog")).to_be_visible()
    for field in page.locator("#rate-steps [name=rating]").all():
        field.fill("100")
    for field in page.locator("#rate-steps [name=allowance]").all():
        field.fill("12")
    page.click("#save-rate")
    expect(page.locator("#rated")).to_contain_text("QA on")
    page.click("#approve")
    expect(page.locator("#totals")).to_contain_text("Approved by QA")
    if folder := os.environ.get("STEPCLOCK_PICTURES"):
        page.screenshot(path=Path(folder) / "review.png", full_page=True)


def test_a_copy_is_watched_inside_the_page(page, study):
    """A link to a new window opens the normal browser on Windows. That one has no key."""
    draw(study[0].root / "raw" / "new.mp4", repeats=2)
    page.click("#add summary")
    page.get_by_role("button", name="Watch").or_(page.get_by_role("link", name="Watch")).click()
    expect(page.locator("#copy-dialog")).to_be_visible(timeout=2000)
    assert page.locator("#copy-video").get_attribute("src") == "/files/new.mp4"
    assert page.evaluate("async () => (await fetch(document.querySelector('#copy-video').src))"
                         ".status") == 200
    page.click("#copy-close")
    expect(page.locator("#copy-dialog")).to_be_hidden()
    expect(page.locator("#copy-video[src]")).to_have_count(0)      # it does not go on playing
    assert len(page.context.pages) == 1


def test_a_new_job_is_made_on_a_narrow_screen(page):
    page.set_viewport_size({"width": 390, "height": 840})
    page.click("#new-job")
    page.fill("[name=code]", "sample_job")
    page.fill("[name=starts]", "Item arrives")
    for i, name in enumerate(("Lift", "Place")):
        step = page.locator(".job-step").nth(i)
        step.locator("[name=name]").fill(name)
        step.locator("[name=ends]").fill(f"{name} ends")
    page.click("#append-step")
    page.locator(".job-step button").last.click()
    assert page.evaluate("document.querySelector('dialog').scrollWidth <= "
                         "document.querySelector('dialog').clientWidth")
    page.click("#save-job")
    expect(page.locator("#job")).to_have_value("sample_job")
    expect(page.locator("#steps button")).to_have_count(2)
    expect(page.locator("#starts")).to_contain_text("Item arrives")
