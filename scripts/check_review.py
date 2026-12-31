"""Optional browser smoke test. Uses a disposable generated study and local Edge."""
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from stepclock.app.api import make_app
from stepclock.app.work import Work
from stepclock.demo import draw
from stepclock.sheet import load
from stepclock.words import languages


def check(work, screenshot=None):
    sheet = load("configs/jobs/made_up_box.yaml")
    work.store.save_job(sheet)
    truth = draw(work.root / "raw" / "box.mp4", repeats=5)
    v = work.add("raw/box.mp4", consent="synthetic", camera="fixed", factory="f", worker="w")
    work.make_features(v)
    for r in truth[:4]:
        work.store.add_repeat(v, sheet.job, r, split="learn")
    work.store.add_repeat(v, sheet.job, truth[4], source="model", reason="Check for step 2: Lift")
    server = uvicorn.Server(uvicorn.Config(make_app(work), log_level="error"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="msedge")
                page = browser.new_page(viewport={"width": 1366, "height": 820})
                page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}")
                page.fill("#who", "QA")
                page.click("#mode-review")
                expect(page.locator("#totals")).to_contain_text("4 normal")
                expect(page.locator("#stats tbody tr")).to_have_count(6)     # and the whole
                # The standard time must show without scrolling the table sideways.
                assert page.evaluate("(() => { const seen = document.querySelector('#stats')"
                                     ".parentElement.getBoundingClientRect().right; "
                                     "return [...document.querySelectorAll('#stats th')].filter("
                                     "(h) => /Standard|Within/.test(h.textContent) && "
                                     "h.getBoundingClientRect().right <= seen + 1).length; })()"
                                     ) == 2
                # Long words of other languages must not make the page wider than the screen.
                for language in (*[la for la in languages() if la != "en"], "en"):
                    page.select_option("#language", language)
                    page.wait_for_function("(l) => document.documentElement.lang === l && "
                                           "document.querySelector('#language').value === l",
                                           arg=language)
                    page.fill("#who", "QA")
                    page.click("#mode-review")
                    expect(page.locator("#stats tbody tr")).to_have_count(6)
                    for width in (390, 1366):
                        page.set_viewport_size({"width": width, "height": 820})
                        assert page.evaluate("document.body.scrollWidth <= innerWidth"), language
                page.click("#next")
                expect(page.locator("#question")).to_contain_text("Lift")
                page.wait_for_function("document.querySelector('video').currentTime > 40 && "
                                       "!document.querySelector('video').seeking")
                if screenshot:
                    page.screenshot(path=screenshot)
                page.on("dialog", lambda dialog: dialog.accept())
                page.evaluate("(t) => { document.querySelector('video').currentTime = t; }",
                              (truth[4].start + truth[4].end) / 2)
                page.click("#divide")
                expect(page.locator("#queue tbody tr")).to_have_count(12)
                page.click("#dismiss")
                expect(page.locator("#queue tbody tr")).to_have_count(6)
                page.click("#accept")
                expect(page.locator("#totals")).to_contain_text("5 normal")
                page.click("#rate")
                page.click("#save-rate")
                expect(page.locator("#rated")).to_contain_text("QA on")
                page.click("#approve")
                expect(page.locator("#totals")).to_contain_text("Approved by QA")
                page.set_viewport_size({"width": 390, "height": 840})
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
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
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    import sys
    with tempfile.TemporaryDirectory() as folder:
        session = Work(Path(folder), encoder="tiny")
        try:
            check(session, sys.argv[1] if len(sys.argv) > 1 else None)
        finally:
            session.store.db.close()
