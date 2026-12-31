"""The page in a real browser. jsdom, which the other page tests use, knows no layout, no focus
and no video, and several faults got through because of that.

Needs `pip install playwright` and `playwright install chromium`. STEPCLOCK_BROWSER names another
browser: `msedge`, or the path of a Chromium. Without any of them these tests are skipped.
"""
import os
from io import BytesIO
from pathlib import Path

import openpyxl
import pytest

from stepclock.demo import draw
from stepclock.sheet import load
from stepclock.words import languages

expect = pytest.importorskip("playwright.sync_api").expect
SHEET = load("configs/jobs/made_up_box.yaml")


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


AXE = Path("tests/page/node_modules/axe-core/axe.min.js")


def faults(page) -> list[str]:
    """What axe calls serious or critical, with the element that has it."""
    if "axe" not in (page.evaluate("Object.keys(window).filter(k => k === 'axe')") or []):
        page.evaluate(AXE.read_text(encoding="utf-8"))      # the page allows no script from outside
    found = page.evaluate("axe.run(document, {resultTypes: ['violations']})")["violations"]
    return [f"{v['id']}: {n['target']} {v['help']}" for v in found
            if v["impact"] in ("serious", "critical") for n in v["nodes"]]


@pytest.mark.skipif(not AXE.exists(), reason="npm ci --prefix tests/page gets axe")
@pytest.mark.parametrize("colours", ["light", "dark"])
def test_no_serious_fault_for_people_who_use_a_screen_reader(page, study, colours):
    page.emulate_media(color_scheme=colours)
    assert faults(page) == []
    review(page)
    assert faults(page) == []
    page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })")
    page.wait_for_timeout(300)
    assert faults(page) == []
    page.click("#mode-results")
    page.wait_for_timeout(300)
    assert faults(page) == []
    for id_ in ("help-dialog", "job-dialog"):
        page.evaluate(f"document.getElementById('{id_}').showModal()")
        assert faults(page) == [], id_
        page.evaluate(f"document.getElementById('{id_}').close()")


def test_the_key_does_not_stay_in_the_address(page):
    assert "key" not in page.url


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
    for id_ in ("around", "next", "divide", "dismiss", "mode-review", "learn"):
        page.click("#next")
        tab_to(page, id_)
        page.keyboard.press("Enter")
        page.wait_for_timeout(120)
        if page.locator("#ask-dialog").is_visible():
            page.click("#ask-no")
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
    middle = (truth[4].start + truth[4].end) / 2
    plays = page.evaluate("document.querySelector('video').readyState > 0")
    if plays:
        page.evaluate("(t) => { document.querySelector('video').currentTime = t; }", middle)
        page.click("#divide")
        page.click("#ask-yes")
        expect(page.locator("#queue tbody tr")).to_have_count(12)
        page.click("#dismiss")
        page.click("#ask-yes")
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


def rate(page):
    page.click("#rate")
    expect(page.locator("#rate-steps [name=rating]")).to_have_count(5)
    for field in page.locator("#rate-steps [name=rating]").all():
        field.fill("100")
    for field in page.locator("#rate-steps [name=allowance]").all():
        field.fill("12")
    page.click("#save-rate")
    expect(page.locator("#rated")).to_contain_text("QA on")


def test_the_sheet_can_be_looked_at_before_it_is_approved(page):
    review(page)
    page.click("#look-at")
    expect(page.locator("#preview-dialog")).to_be_visible()
    assert "/preview.pdf" in page.locator("#preview").get_attribute("src")
    page.click("#preview-close")
    expect(page.locator("#preview-dialog")).to_be_hidden()


def test_the_form_of_a_firm_says_why_it_cannot_be_had(page, study):
    """A link to a file that is refused saves nothing and says nothing."""
    review(page)
    page.click("summary:has-text('Other files')")
    button = page.get_by_role("link", name="Your own Excel form")
    button.click()
    expect(page.locator("#message")).to_contain_text("no form of your own yet", timeout=3000)
    folder, book = study[0].root / "settings", openpyxl.Workbook()
    folder.mkdir(exist_ok=True)
    book.active["A1"] = "{nonsense}"
    book.save(folder / "form.xlsx")
    button.click()
    expect(page.locator("#message")).to_contain_text("nonsense", timeout=3000)
    book.active["A1"] = "{mean_1}"
    book.save(folder / "form.xlsx")
    with page.expect_download() as got:
        button.click()
    assert got.value.suggested_filename.endswith(".xlsx")
    assert openpyxl.load_workbook(BytesIO(got.value.path().read_bytes())).active["A1"].value > 0


def test_a_line_is_made_changed_saved_and_approved(page, study):
    review(page)
    rate(page)
    page.click("#mode-results")
    expect(page.locator("#results-side")).to_be_visible()
    page.click("#line > summary")
    rows = page.locator("#line-stations tbody tr")
    expect(rows).to_have_count(2)
    rows.nth(0).locator("[name=label]").fill("Left")
    rows.nth(1).locator("[name=label]").fill("Right")
    page.fill("#line-form [name=takt]", "8")
    page.click("text=Work it out")
    expect(page.locator("#line-chart svg")).to_be_visible()
    expect(page.locator("#line-said")).to_contain_text("Takt 8.0 s")
    page.locator("#line-chart select").first.select_option("1")     # a step to the other station
    expect(page.locator("text=Put all steps back")).to_be_visible()
    page.fill("#line-form [name=name]", "Hall 2")
    page.click("#save-line")
    expect(page.locator("#line-saved")).to_have_value("Hall 2")
    page.click("#approve-line")
    page.click("#ask-yes")
    expect(page.locator("#line-saved")).to_contain_text("approved by QA")
    [line] = study[0].store.lines()
    assert line["content"]["moves"] == [{"job": SHEET.job, "step": 1, "to": 1}]
    if folder := os.environ.get("STEPCLOCK_PICTURES"):
        page.screenshot(path=Path(folder) / "line.png", full_page=True)


def test_somebody_new_is_led_through_the_first_steps(browser, tmp_path):
    import threading

    from stepclock.app import launch
    from stepclock.app.work import Work
    work, up = Work(tmp_path / "study", encoder="tiny"), threading.Event()
    server = launch.server(work, 0)
    server.config.port = 0
    thread = threading.Thread(target=launch.run, args=(server, lambda _: up.set()), daemon=True)
    thread.start()
    assert up.wait(20)
    port = server.servers[0].sockets[0].getsockname()[1]
    context = browser.new_context(viewport={"width": 1366, "height": 820}, locale="en-US")
    page = context.new_page()
    page.goto(f"http://127.0.0.1:{port}/?key={server.key}")
    expect(page.locator("#tour")).to_be_visible()
    page.click("#tour-try")
    expect(page.locator("#video option")).to_have_count(1, timeout=30_000)
    expect(page.locator("#tour-steps li.ok")).to_have_count(2)
    page.click("#help")
    expect(page.locator("#help-dialog")).to_contain_text("The order of work")
    page.click("#help-close")
    page.click("#tour-close")
    page.reload()
    expect(page.locator("#video option")).to_have_count(1)
    expect(page.locator("#tour")).to_be_hidden()
    context.close()
    server.should_exit = True
    thread.join(20)
    work.store.close()


def test_a_pause_is_marked_and_taken_out_again(page, study):
    work = study[0]
    if not page.evaluate("document.querySelector('video').readyState > 0"):
        pytest.skip("this browser has no codec for the video")
    review(page)
    page.click("#done summary")
    page.locator("#accepted").get_by_role("button", name="Edges").first.click()
    expect(page.locator("#open-repeat")).to_be_visible()
    r = next(r for r in work.store.repeats(1, SHEET.job, approved=1) if r[1].kind == "normal")[1]

    def go(t):
        page.evaluate("(t) => { document.querySelector('video').currentTime = t; }", t)
        page.wait_for_function("(t) => Math.abs(document.querySelector('video').currentTime - t) "
                               "< .1 && !document.querySelector('video').seeking", arg=t)
    expect(page.locator("#pause-to")).to_be_disabled()
    go(r.start + .4)
    page.click("#pause-from")
    go(r.start + .9)
    page.click("#pause-to")
    expect(page.locator("#open-pauses button")).to_have_count(1)
    [(a, b)] = [p for _, r in work.store.repeats(1, SHEET.job, approved=1) for p in r.pauses]
    assert b - a == pytest.approx(.5, abs=.15)
    page.click("#open-pauses button")
    expect(page.locator("#open-pauses button")).to_have_count(0)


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
    page.locator(".job-step button", has_text="Remove").last.click()
    assert page.evaluate("document.querySelector('dialog').scrollWidth <= "
                         "document.querySelector('dialog').clientWidth")
    page.click("#save-job")
    expect(page.locator("#job")).to_have_value("sample_job")
    expect(page.locator("#steps button")).to_have_count(2)
    expect(page.locator("#starts")).to_contain_text("Item arrives")
