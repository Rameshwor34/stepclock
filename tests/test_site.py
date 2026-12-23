"""The website in docs/ must hold together: links, no outside files, and numbers from the demo."""
import importlib.util
import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from stepclock.synthetic import made_up_times

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"
PAGES = ["index.html", "guide.html"]
HOME = "https://rameshwor34.github.io/stepclock/"
REPO = "https://github.com/Rameshwor34/stepclock/blob/main/"


class Page(HTMLParser):
    def __init__(self, name):
        super().__init__()
        self.ids, self.links, self.loads = [], [], []
        self.feed((DOCS / name).read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.ids += [a["id"]] if "id" in a else []
        if tag == "a":
            self.links.append(a["href"])
        elif tag in ("script", "img") and "src" in a:
            self.loads.append(a["src"])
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
            assert (DOCS / (file or name)).exists(), link
            assert not anchor or anchor in Page(file or name).ids, link


@pytest.mark.parametrize("name", PAGES)
def test_the_site_loads_nothing_from_other_servers(name):
    for file in Page(name).loads:
        assert "//" not in file and (DOCS / file).exists(), file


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


def test_the_readme_opens_the_website():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    badge = re.search(r"\[!\[[^\]]+\]\(([^)]+)\)\]\(([^)]+)\)", readme)
    assert (ROOT / badge[1]).exists() and badge[2] == HOME
