"""Documents that name parts of the program stay true when the program changes."""
import json
import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from stepclock import __version__
from stepclock.app.api import make_app
from stepclock.app.work import Work

DOCS = Path("docs")


@pytest.fixture
def web(tmp_path):
    work = Work(tmp_path, encoder="tiny")
    work.tour()
    yield TestClient(make_app(work, "secret"), base_url="http://127.0.0.1",
                     headers={"X-Key": "secret"})
    work.close()


def test_the_ten_addresses_answer_as_described(web):
    text = (DOCS / "API.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `GET (/\S+)` \|", text, re.M)
    assert len(rows) == 10
    for address in rows:
        made = address.replace("{id}", "1").replace("{job}", "made_up_box")
        r = web.get(made + ("made_up_box" if made.endswith("job=") else ""))
        assert r.status_code == 200, (made, r.text)
    assert set(web.get("/about").json()) == {"program", "version"}
    states = set(re.findall(r"`(\w+)`", text.split("`state`:")[1].split("|")[0]))
    source = Path("stepclock/app/work.py").read_text(encoding="utf-8")
    body = source.split("def state(")[1].split("def x(")[0]
    assert states == set(re.findall(r'"(\w+)"', body))
    web.headers.pop("X-Key")
    web.cookies.clear()
    assert web.get("/jobs").status_code == 403


def test_the_page_for_it_names_every_address():
    secure = Path("SECURITY.md").read_text(encoding="utf-8").split("## What it connects to")[1]
    known = set(re.findall(r"`([\w.]+\.(?:com|org))`", secure))
    assert known and known <= set(re.findall(r"`([\w.]+\.(?:com|org))`",
                                             (DOCS / "IT.md").read_text(encoding="utf-8")))


def test_forms_and_citation_can_be_read():
    for file in Path(".github/ISSUE_TEMPLATE").glob("*.yml"):
        form = yaml.safe_load(file.read_text(encoding="utf-8"))
        assert file.name == "config.yml" or {"name", "description", "body"} <= set(form)
    cite = yaml.safe_load(Path("CITATION.cff").read_text(encoding="utf-8"))
    assert cite["version"] == __version__.split("+")[0].split(".dev")[0]
    assert cite["authors"][0]["family-names"] == "Poudel"


def test_the_build_log_has_no_gap():
    text = (DOCS / "BUILD_LOG.md").read_text(encoding="utf-8")
    numbers = [int(n) for n in re.findall(r"^## (\d+)\. ", text, re.M)]
    assert numbers == list(range(numbers[0], numbers[0] + len(numbers)))


def test_example_files_are_there_and_say_that_they_are_made_up():
    import openpyxl
    from pypdf import PdfReader
    book = openpyxl.load_workbook(DOCS / "examples" / "made-up-study.xlsx")
    words = json.dumps([[c.value for c in r] for s in book for r in s.iter_rows()], default=str)
    assert "made up box" in words or "made_up_box" in words
    first = PdfReader(DOCS / "examples" / "made-up-study.pdf").pages[0].extract_text()
    assert "made up box" in first and "DRAFT" in first


def test_every_language_of_the_notice_says_the_same_things():
    text = (DOCS / "NOTICES.md").read_text(encoding="utf-8")
    parts = text.split("\n## ")[1:]
    assert len(parts) == 6 and "no native speaker has checked them" in text
    for part in parts:
        lines = [x for x in part.splitlines() if x.startswith(">")]
        assert len(lines) == 6 and lines[0].startswith("> **"), part[:20]
        assert part.count("[") == part.count("]") >= 11, part[:20]
