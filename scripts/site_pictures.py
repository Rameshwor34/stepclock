"""Take the pictures of the program for the website, and make the manual to print and the examples.

    stepclock demo
    python scripts/site_pictures.py data-demo

It works on a copy of the made-up study, so nobody is shown and the pictures can be made again after
every change. It needs playwright with Chromium. STEPCLOCK_BROWSER may name another browser.
"""
import argparse
import os
import shutil
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from stepclock.app import launch
from stepclock.app.work import Work
from stepclock.repeats import Repeat

DOCS = Path(__file__).resolve().parent.parent / "docs"
JOB = "made_up_box"
MANUAL = "assets/stepclock-guide.pdf"
EXAMPLES = ("examples/made-up-study.xlsx", "examples/made-up-study.pdf")
# Name of the file: what it shows, for people who cannot see it.
PICTURES = {
    "label": "The page while a person labels: a drawn video, the strip with the steps, the list "
             "for the exam, and its report",
    "review": "The page in Review: two edges the program doubts, and the times of each step",
    "add": "Adding a video: a rectangle keeps only the workplace, and faces are blurred",
    "rating": "The table for rating and allowance, one row for each step",
    "results": "Results: the standard time of each step with its range",
    "line": "A line of three stations against the takt",
    "computer": "This computer: what is ready and what is missing, with buttons that get it",
    "sheet": "The first page of the printed sheet, with the steps, their times and the range",
}


@contextmanager
def served(study: Path):
    work = Work(study, encoder="tiny")
    server = launch.server(work, 0)
    server.config.port = 0
    up = threading.Event()
    thread = threading.Thread(target=launch.run, args=(server, lambda _: up.set()), daemon=True)
    thread.start()
    up.wait(30)
    try:
        port = server.servers[0].sockets[0].getsockname()[1]
        yield work, f"http://127.0.0.1:{port}/?key={server.key}"
    finally:
        server.should_exit = True
        thread.join(15)
        work.close()


def more_jobs(store):
    """Two more jobs from parts of the same drawn repeats, so that there is a line to show."""
    whole = store.job(JOB)
    rows = [r for _, r in store.repeats(1, JOB) if r.kind == "normal"]
    for name, steps in (("lift_box", [1, 2]), ("paint_box", [3, 4, 5])):
        part = tuple(replace(s, id=s.id - steps[0] + 1) for s in whole.steps if s.id in steps)
        store.save_job(replace(whole, job=name, version=1, steps=part))
        for r in rows[:12]:
            start = r.start if steps[0] == 1 else r.ends[steps[0] - 1]
            store.add_repeat(1, name, Repeat(start, {i: r.ends[k] for i, k in
                                                   enumerate(steps, 1)}), who="RP")


def keep(picture: bytes, name: str, out: Path):
    image = Image.open(BytesIO(picture)).convert("RGB")
    image.save(out / f"page-{name}.webp", quality=82, method=6)


def pictures(browser, address: str, video: Path, out: Path):
    page = browser.new_page(viewport={"width": 1280, "height": 860}, locale="en-GB",
                            color_scheme="light", reduced_motion="reduce")
    page.goto(address)
    page.wait_for_selector("#plan-rows li", state="attached")
    page.fill("#who", "RP")
    page.evaluate("localStorage.setItem('tour', 'done'); document.querySelector('#tour').hidden = "
                  "true")

    def open_(*names):
        page.evaluate("(names) => document.querySelectorAll('details').forEach((d) => { "
                      "d.open = names.includes(d.id); })", list(names))
        page.wait_for_timeout(900)

    def whole(name, high=860):
        page.set_viewport_size({"width": 1280, "height": high})
        page.evaluate("scrollTo(0, 0)")
        page.wait_for_timeout(300)
        keep(page.screenshot(), name, out)

    def at(view, second, job=JOB):
        page.evaluate("(at) => { location.hash = at; }",
                      f"#video=1&job={job}&view={view}&at={second}")
        page.reload()
        page.wait_for_selector("#plan-rows li", state="attached")
        page.fill("#who", "RP")
        page.wait_for_timeout(2500)

    at("label", 17)
    page.select_option("#round", "1")
    open_("plan")
    whole("label", 1000)
    at("review", 0, "lift_box")
    page.click("#next")
    page.wait_for_timeout(1500)
    page.evaluate("document.querySelector('video').pause()")
    whole("review", 1160)
    at("review", 0)
    page.click("#rate")
    page.wait_for_timeout(500)
    keep(page.locator("dialog[open]").screenshot(), "rating", out)
    page.keyboard.press("Escape")
    open_("add", "cut")
    page.set_input_files("#pick", str(video))
    for field, value in (("left", 12), ("top", 18), ("wide", 60), ("high", 72)):
        page.fill(f"#cut [name={field}]", str(value))
    page.wait_for_timeout(700)
    keep(page.locator("#bring-form").screenshot(), "add", out)
    open_("computer")
    page.wait_for_timeout(2500)
    keep(page.locator("#computer").screenshot(), "computer", out)
    return page


def results(page, out: Path):
    page.evaluate("document.querySelectorAll('details').forEach((d) => { d.open = false; })")
    study = page.locator("details:has(> #totals)")
    study.evaluate("(d) => { d.open = true; }")
    page.wait_for_timeout(500)
    keep(study.screenshot(), "results", out)
    page.click("#mode-results")
    page.evaluate("document.querySelector('#line').open = true")
    page.wait_for_selector("#line-stations tbody tr")
    rows = page.locator("#line-stations tbody tr")
    for i, (label, job) in enumerate((("Lift", "lift_box"), ("Paint", "paint_box"))):
        rows.nth(i).locator("[name=label]").fill(label)
        rows.nth(i).locator("select").select_option(job)
    page.fill("#line-form [name=takt]", "9")
    page.get_by_role("button", name="Work it out").click()
    page.wait_for_selector("#line-chart svg")
    page.wait_for_timeout(500)
    page.set_viewport_size({"width": 1000, "height": 860})
    keep(page.locator("#line").screenshot(), "line", out)


def examples(page, out: Path):
    """The files that an engineer gets, so that a buyer sees them without installing anything."""
    for name in EXAMPLES:
        kind = name.rsplit(".", 1)[1]
        got = page.request.get(f"{page.url.split('?')[0].split('#')[0]}jobs/{JOB}/sheet.{kind}")
        if not got.ok:
            raise ValueError(f"{name}: {got.text()}")
        file = DOCS / name
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(got.body())
    subprocess.run(["pdftoppm", "-r", "90", "-f", "1", "-l", "1", "-png", "-singlefile",
                    str(DOCS / EXAMPLES[1]), str(out / "sheet")], check=True)
    keep((out / "sheet.png").read_bytes(), "sheet", out)
    (out / "sheet.png").unlink()


def manual(browser, out: Path):
    """The guide as a file for paper or for a drive without internet."""
    page = browser.new_page(color_scheme="light")
    page.goto((DOCS / "guide.html").as_uri())
    page.wait_for_load_state("networkidle")
    page.pdf(path=out, format="A4", print_background=True, display_header_footer=True,
             header_template="<span></span>", footer_template="<div style='font: 8px sans-serif; "
             "width: 100%; text-align: center'><span class='pageNumber'></span> / "
             "<span class='totalPages'></span></div>",
             margin={"top": "14mm", "bottom": "16mm", "left": "14mm", "right": "14mm"})
    page.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("study")
    p.add_argument("--only-manual", action="store_true")
    a = p.parse_args(argv)
    out = DOCS / "assets"
    with sync_playwright() as play:         # Chromium is started once for everything
        browser = play.chromium.launch(executable_path=os.environ.get("STEPCLOCK_BROWSER"))
        if not a.only_manual:
            with tempfile.TemporaryDirectory() as folder:
                copy = Path(folder) / "made-up study"
                shutil.copytree(a.study, copy)
                with served(copy) as (work, address):
                    more_jobs(work.store)
                    work.learn("lift_box", method="matching")       # so that there is a doubt
                    page = pictures(browser, address, copy / work.store.video(1)["path"], out)
                    results(page, out)
                    examples(page, out)
        manual(browser, DOCS / MANUAL)
        browser.close()


if __name__ == "__main__":
    main()
