"""Record a short film of the program with the made-up study, and its subtitles.

    stepclock demo
    python scripts/film.py data-demo stepclock.mp4

It shows a drawn video, so nobody is filmed. The words are in SCENES. Read them aloud over the film,
or leave the subtitles, which are written beside it as .vtt and put into the file as well.
"""
import argparse
import importlib.util
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SPEC = importlib.util.spec_from_file_location("site_pictures",
                                              Path(__file__).with_name("site_pictures.py"))
pictures = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pictures)
SIZE = {"width": 1280, "height": 960}
SCENES = [
    ("label", 8, "Stepclock times the steps of a repeated job from video. "
                 "This one is drawn, so nobody is filmed."),
    ("play", 9, "You play the video and press a key each time a step ends. "
                "Fifteen repeats are enough to begin."),
    ("exam", 9, "Before you trust it, the program takes an exam on repeats "
                "that you labelled and it has never seen."),
    ("review", 9, "It finds the other repeats and shows you the moments it is least sure about."),
    ("correct", 8, "One key moves an edge, another accepts the repeat. The old value is kept."),
    ("rate", 9, "An engineer enters the rating and the allowance. The program never guesses them."),
    ("sheet", 9, "The sheet gives each time with its range. It stays a draft until a person "
                 "approves it."),
    ("line", 9, "Several jobs become a line, against the takt of your customers."),
    ("end", 9, "The video stays on your computer. No real factory job has been timed yet. "
               "The website says what is still to be shown."),
]


def clock(seconds: float) -> str:
    return f"{int(seconds // 60):02d}:{seconds % 60:06.3f}"


def subtitles(starts: list[float], end: float) -> str:
    rows = ["WEBVTT", ""]
    for (_, _, text), a, b in zip(SCENES, starts, [*starts[1:], end]):
        rows += [f"{clock(a)} --> {clock(b - .2)}", text, ""]
    return "\n".join(rows)


def play(page, address: str, name: str, job: str):
    """One scene. Each starts from a known place, so a change in one does not break the next."""
    def go(view, second, which=job):
        page.goto(f"{address}#video=1&job={which}&view={view}&at={second}")
        page.reload()
        page.wait_for_load_state("load")
        page.fill("#who", "RP")
        page.wait_for_timeout(2000)
    if name == "label":
        go("label", 17)
    elif name == "play":
        page.select_option("#round", "1")
        page.click("#play")
    elif name == "exam":
        page.evaluate("document.querySelector('video').pause()")
        page.evaluate("document.querySelector('#plan').open = true")
    elif name == "review":
        go("review", 0, "lift_box")
        page.click("#next")
        page.wait_for_timeout(1500)
        page.evaluate("scrollTo(0, document.querySelector('video').offsetTop - 20)")
    elif name == "correct":
        page.click("#around")
    elif name == "rate":
        go("review", 0)
        page.click("#rate")
    elif name == "sheet":
        page.goto((pictures.DOCS / "assets" / "page-sheet.webp").as_uri())
    elif name == "line":
        go("results", 0)
        page.evaluate("document.querySelector('#line').open = true")
        rows = page.locator("#line-stations tbody tr")
        for i, (label, which) in enumerate((("Lift", "lift_box"), ("Paint", "paint_box"))):
            rows.nth(i).locator("[name=label]").fill(label)
            rows.nth(i).locator("select").select_option(which)
        page.fill("#line-form [name=takt]", "9")
        page.get_by_role("button", name="Work it out").click()
        page.locator("#line-chart").scroll_into_view_if_needed()
    else:
        page.goto((pictures.DOCS / "limits.html").as_uri())


def keep_looking(page, folder: Path, shots: list, until: float):
    """Pictures of the page, about ten in a second, each with its time."""
    while (now := time.time()) < until:
        name = f"{len(shots):06d}.jpg"
        page.screenshot(path=folder / name, type="jpeg", quality=92)
        shots.append((now, name))
        page.wait_for_timeout(max(1, 1000 * (now + .1 - time.time())))


def timed(shots: list[tuple[float, str]], first: float, end: float) -> str:
    """The list that ffmpeg joins. Each picture stays until the next one."""
    kept = [(max(t, first), name) for t, name in shots]
    rows = ["ffconcat version 1.0"]
    for (t, name), (after, _) in zip(kept, [*kept[1:], (end, "")]):
        rows += [f"file {name}", f"duration {after - t:.4f}"]
    return "\n".join([*rows, f"file {kept[-1][1]}"]) + "\n"


def film(study: Path, out: Path, scenes=SCENES):
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        copy = Path(folder) / "made-up study"
        shutil.copytree(study, copy)
        with pictures.served(copy) as (work, address):
            pictures.more_jobs(work.store)
            work.learn("lift_box", method="matching")
            browser = p.chromium.launch(executable_path=os.environ.get("STEPCLOCK_BROWSER"))
            page = browser.new_page(viewport=SIZE, color_scheme="light", locale="en-GB")
            page.goto(address)
            page.wait_for_selector("#plan-rows li", state="attached")
            page.evaluate("localStorage.setItem('tour', 'done')")
            starts, shots = [], []
            for name, seconds, _ in scenes:
                play(page, address, name, pictures.JOB)
                starts.append(time.time())
                keep_looking(page, Path(folder), shots, starts[-1] + seconds)
            end = time.time()
            browser.close()
        first = starts[0]
        texts = out.with_suffix(".vtt")
        texts.write_text(subtitles([s - first for s in starts], end - first), encoding="utf-8")
        listed = Path(folder) / "shots.txt"
        listed.write_text(timed(shots, first, end), encoding="utf-8")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", str(listed), "-i",
                        str(texts), "-map", "0:v", "-map", "1", "-r", "25", "-c:v", "libx264",
                        "-crf", "24", "-pix_fmt", "yuv420p", "-c:s", "mov_text", "-movflags",
                        "+faststart", str(out)], check=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("study", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args(argv)
    film(a.study, a.out)


if __name__ == "__main__":
    main()
