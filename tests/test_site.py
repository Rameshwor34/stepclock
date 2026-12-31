"""The website in docs/ must hold together: links, no outside files, and numbers from the demo."""
import importlib.util
import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

from stepclock.synthetic import made_up_times

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"
INSTALL = ["index.html", "guide.html"]
SPOKEN = ["de", "es", "tr", "bn", "ne", "hi"]
PAGES = [*INSTALL, "answers.html", "limits.html", "compare.html", "privacy.html",
         *(f"{la}/index.html" for la in SPOKEN)]
HOME = "https://rameshwor34.github.io/stepclock/"
REPO = "https://github.com/Rameshwor34/stepclock/blob/main/"


class Page(HTMLParser):
    def __init__(self, name):
        super().__init__()
        self.ids, self.links, self.loads, self.meta, self.other = [], [], [], {}, {}
        self.feed((DOCS / name).read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.ids += [a["id"]] if "id" in a else []
        if tag == "a":
            self.links.append(a["href"])
        elif tag in ("script", "img", "video", "source", "track") and "src" in a:
            self.loads.append(a["src"])
        elif tag == "meta" and "content" in a:
            self.meta[a.get("name") or a.get("property")] = a["content"]
        elif tag == "link" and a["rel"] == "alternate":
            self.other[a["hreflang"]] = a["href"]
        elif tag == "link" and a["rel"] != "canonical":
            self.loads.append(a["href"])


def study():
    text = (DOCS / "assets" / "data.js").read_text(encoding="utf-8")
    return json.loads(re.search(r"const STUDY = (\{.*\});", text, re.S)[1])


@pytest.mark.parametrize("name", PAGES)
def test_every_link_leads_somewhere(name):
    page = Page(name)
    assert len(page.ids) == len(set(page.ids))
    for link in page.links:
        if link.startswith(REPO):
            assert (ROOT / link.removeprefix(REPO)).exists(), link
        elif not link.startswith("https://"):
            file, _, anchor = link.partition("#")
            there = (DOCS / name).parent / file if file else DOCS / name
            assert there.is_file(), link
            assert not anchor or anchor in Page(there.relative_to(DOCS)).ids, link


def test_git_keeps_every_file_that_the_site_loads():
    """Git leaves out videos, because no study may go online. Only the film is an exception."""
    if not shutil.which("git") or not (ROOT / ".git").exists():
        pytest.skip("not a clone")
    files = [((DOCS / name).parent / f).resolve().relative_to(ROOT).as_posix()
             for name in PAGES for f in Page(name).loads
             if not f.startswith(("https://", "data:"))]
    assert any(f.endswith(".mp4") for f in files)
    r = subprocess.run(["git", "check-ignore", *files], cwd=ROOT, capture_output=True, text=True)
    assert r.stdout == ""


@pytest.mark.parametrize("name", PAGES)
def test_the_site_loads_nothing_from_other_servers(name):
    for file in Page(name).loads:
        assert "//" not in file and ((DOCS / name).parent / file).exists(), file


def test_the_repeats_shown_are_those_of_the_demo():
    truth = [[t.start, *t.ends.values()] for t in made_up_times(40, 5, 0)]
    shown = study()["truth"]
    assert len(shown) == 40
    for a, b in zip(shown, truth, strict=True):
        assert a == pytest.approx(b, abs=.006)


def test_the_curve_shown_is_the_one_in_the_docs():
    spec = importlib.util.spec_from_file_location("site_data", ROOT / "scripts" / "site_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    plot = (DOCS / "label-curve.svg").read_text(encoding="utf-8")
    assert study()["curve"] == module.label_curve(plot)


@pytest.mark.parametrize("name", PAGES)
def test_search_and_shared_links_show_the_page_well(name):
    meta, text = Page(name).meta, (DOCS / name).read_text(encoding="utf-8")
    address = HOME + name.removesuffix("index.html")
    assert 20 <= len(re.search(r"<title>(.*)</title>", text)[1]) <= 60
    assert 50 <= len(meta["description"]) <= 160
    assert f'<link rel="canonical" href="{address}">' in text and meta["og:url"] == address
    picture = (DOCS / meta["og:image"].removeprefix(HOME)).read_bytes()
    size = [int.from_bytes(picture[i:i + 4], "big") for i in (16, 20)]     # as a PNG states it
    assert size == [int(meta["og:image:width"]), int(meta["og:image:height"])]


def test_the_guide_has_the_commands_of_the_program():
    """The guide once missed a new command. The README and the program lead, the guide follows."""
    from stepclock.cli import parser
    known = parser()._subparsers._group_actions[0].choices
    guide = (DOCS / "guide.html").read_text(encoding="utf-8")
    code = re.findall(r"<code>(.*?)</code>", guide, re.S)
    shown = set(re.findall(r"^stepclock (\S+)", "\n".join(code), re.M))
    assert shown <= set(known)
    study = (ROOT / "README.md").read_text(encoding="utf-8").split("## Use it on a job")[1]
    used = set(re.findall(r"^stepclock (\S+)", study.split("```")[1], re.M))
    assert used - {"scout"} <= shown


@pytest.mark.parametrize("name", INSTALL)
def test_the_site_installs_like_the_readme(name):
    def lines(file):
        found = re.findall(r"^(?:git clone|python -m venv|pip install) .*$",
                           (ROOT / file).read_text(encoding="utf-8"), re.M)
        return [line.split("#")[0].strip() for line in found]
    assert lines(f"docs/{name}") == lines("README.md")[:len(lines(f"docs/{name}"))]
    assert "--require-hashes" in " ".join(lines(f"docs/{name}"))


def test_the_guide_names_what_the_page_shows():
    page = (ROOT / "stepclock" / "app" / "static" / "index.html").read_text(encoding="utf-8")
    guide = (DOCS / "guide.html").read_text(encoding="utf-8")
    for name in ("New job", "Change steps", "Add a video", "This computer"):
        assert f"<strong>{name}</strong>" in guide and f">{name}<" in page, name


@pytest.mark.parametrize("dark", [False, True])
def test_text_can_be_read_in_light_and_dark(dark):
    """The web standard asks for a contrast of 4.5 to 1 between text and what is behind it."""
    css = (DOCS / "assets" / "site.css").read_text(encoding="utf-8")
    css = css.split(":root {")[1].split("}")[0]        # the drawn paper sheet is always light
    colour = {k: b if dark and b else a for k, a, b in
              re.findall(r"--([\w-]+): (?:light-dark\()?(#\w+)(?:, (#\w+)\))?", css)}

    def light(name):
        h = colour[name].lstrip("#")
        h = h if len(h) == 6 else "".join(c * 2 for c in h)
        parts = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        parts = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in parts]
        return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]

    pairs = [(t, b) for t in ("ink", "soft", "link", "doubt", "bad") for b in ("ground", "tint")]
    for text, back in [*pairs, *((t, "mat") for t in ("on-mat", "on-mat-soft", "yellow"))]:
        a, b = sorted((light(text), light(back)), reverse=True)
        assert (a + .05) / (b + .05) >= 4.5, (text, back)


def test_the_readme_opens_the_website():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    badge = re.search(r"\[!\[[^\]]+\]\(([^)]+)\)\]\(([^)]+)\)", readme)
    assert (ROOT / badge[1]).exists() and badge[2] == HOME
    assert f"[Website]({HOME})" in readme.split("## ")[0]


def test_every_page_is_on_the_list_for_search_engines():
    listed = re.findall(r"<loc>(.*?)</loc>", (DOCS / "sitemap.xml").read_text(encoding="utf-8"))
    assert sorted(listed) == sorted(HOME + p.removesuffix("index.html") for p in PAGES)


def test_the_first_page_and_its_translations_name_each_other():
    want = {"x-default": HOME, "en": HOME, **{la: f"{HOME}{la}/" for la in SPOKEN}}
    first = (DOCS / "index.html").read_text(encoding="utf-8")
    for name in ("index.html", *(f"{la}/index.html" for la in SPOKEN)):
        assert Page(name).other == want, name
    for la in SPOKEN:
        text = (DOCS / la / "index.html").read_text(encoding="utf-8")
        assert f'<html lang="{la}">' in text and f'href="{la}/index.html"' in first
        assert text.count("<li>") == (DOCS / "de/index.html").read_text(encoding="utf-8").count(
            "<li>")


def _script():
    spec = importlib.util.spec_from_file_location("site_pictures",
                                                  ROOT / "scripts" / "site_pictures.py")
    module = importlib.util.module_from_spec(spec)
    pytest.importorskip("playwright")
    spec.loader.exec_module(module)
    return module


def test_the_guide_shows_every_picture_and_tells_what_is_on_it():
    guide = (DOCS / "guide.html").read_text(encoding="utf-8")
    shown = dict(re.findall(r'<img src="assets/page-(\w+)\.webp" alt="([^"]+)"', guide))
    assert shown == _script().PICTURES
    from PIL import Image
    for name, wide, high in re.findall(r'page-(\w+)\.webp" .*?width="(\d+)" height="(\d+)"', guide):
        assert Image.open(DOCS / f"assets/page-{name}.webp").size == (int(wide), int(high)), name


def test_the_printed_guide_has_every_part_of_the_page():
    from pypdf import PdfReader
    flat = "".join("".join(p.extract_text().split()) for p in
                   PdfReader(DOCS / "assets" / "stepclock-guide.pdf").pages)
    guide = (DOCS / "guide.html").read_text(encoding="utf-8")
    said = [re.sub(r"<[^>]+>|\s", "", x) for x in
            re.findall(r"<(?:h2|h3|dt|strong)>(.*?)</(?:h2|h3|dt|strong)>",
                       guide.split("<main")[1])]
    assert len(said) > 60
    missing = [s for s in said if s not in flat and "&" not in s]
    assert not missing, "run python scripts/site_pictures.py data-demo --only-manual"


def test_a_number_from_the_drawn_video_says_so_in_its_own_sentence():
    text = re.sub(r"<[^>]+>", " ", (DOCS / "index.html").read_text(encoding="utf-8"))
    for sentence in re.split(r"(?<=[.!?])\s|\n", text):
        if re.search(r"\b\d+ of \d+ .*found|found all \d+", sentence):
            assert re.search("drawn|made-up", sentence), sentence
