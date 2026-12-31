"""What the README and the website say has to be what the program does.

Texts fall behind without anybody noticing. Each test here takes a claim from a text and asks the
code. A new number in the code then breaks a test until the text says the same.
"""
import hashlib
import re
from pathlib import Path

import pytest

from stepclock import pilot
from stepclock.exam import MOST_MINUTES, decide
from stepclock.ready import MOST_WOBBLE, NEED

ROOT = Path(__file__).parent.parent


def text(name):
    return (ROOT / name).read_text(encoding="utf-8")


def words(name):
    plain = re.sub(r"<[^>]+>", " ", text(name)) if name.endswith(".html") else text(name)
    return re.sub(r"[\s|*]+", " ", plain)


GOOD = {"found": 20, "of": 20, "false": 0, "repeat_error_pct": 1.0, "edge_median": .1,
        "inner_median": .1, "step_error_s": {}, "step_error_pct": {}}


@pytest.mark.parametrize("name", ["docs/ROADMAP.md", "docs/index.html"])
def test_the_limits_of_the_exam_are_the_ones_in_the_code(name):
    rows = [  # the words in the text, then values just inside and outside: (change, minutes, grade)
        ("18 or more, at most 1 false 16 or 17 15 or fewer", 0, [
            ({"found": 18, "false": 1}, 1, "pass"), ({"found": 18, "false": 2}, 1, "again"),
            ({"found": 17}, 1, "again"), ({"found": 16}, 1, "again"), ({"found": 15}, 1, "stop")]),
        ("5% or less 5 to 8% over 8%", 1, [
            ({"repeat_error_pct": 5}, 1, "pass"), ({"repeat_error_pct": 8}, 1, "again"),
            ({"repeat_error_pct": 8.1}, 1, "stop")]),
        ("0.5 s or less, and at most a quarter of the shortest step 0.5 to 0.8 s over 0.8 s, or "
         "over 40% of the shortest step", 2, [
            ({"edge_median": .5}, 1, "pass"), ({"edge_median": .8}, 1, "again"),
            ({"edge_median": .81}, 1, "stop")]),
        ("a quarter better better no better", 3, [
            ({"inner_median": .3}, 1, "pass"), ({"inner_median": .39}, 1, "again"),
            ({"inner_median": .4}, 1, "stop")]),
        ("30 min or less 30 to 45 min more", 4, [
            ({}, 30, "pass"), ({}, 45, "again"), ({}, 46, "stop")]),
        ("Steps whose mean time is more than 10% off none one or more", 5, [
            ({}, 1, "pass"), ({"step_error_s": {1: .5}, "step_error_pct": {1: 11}}, 1, "again")]),
    ]
    for said, row, cases in rows:
        assert said in words(name), said
        for change, minutes, grade in cases:
            graded, _ = decide(GOOD | change, .4, minutes)
            assert graded[row][2] == grade, (said, change)
    short = [decide(GOOD | {"edge_median": e}, .4, 1, shortest=1.)[0][2][2] for e in (.25, .4, .41)]
    assert short == ["pass", "again", "stop"]


@pytest.mark.parametrize("name", ["docs/guide.html", "docs/FIRST_TEST.md", "docs/ROADMAP.md"])
def test_the_number_of_labels_is_the_one_the_page_waits_for(name):
    said = words(name)
    assert re.search(rf"Label {NEED['learn']} repeats (for learning|to learn from)", said)
    assert re.search(rf"\b{NEED['tune']} (for tuning|to tune with)", said)
    assert re.search(rf"[Ll]abel {NEED['exam']} (exam repeats|repeats for the exam)", said)
    assert re.search(rf"label {NEED['second']} of (them|the exam repeats) again", said)


def test_two_labellings_and_labelling_time_have_the_limits_of_the_code():
    for name in ("docs/guide.html", "docs/ROADMAP.md"):
        assert f"more than {MOST_WOBBLE} seconds in the median" in words(name)
    assert MOST_MINUTES == 30


@pytest.mark.parametrize("name", ["docs/guide.html", "docs/PILOT.md"])
def test_the_pilot_needs_as_many_cycles_as_the_texts_say(name):
    said = words(name)
    assert re.search(rf"Film (at least )?{pilot.NEED + 1} repeats", said)
    assert str(pilot.NEED) in said and not re.search(r"\b20 of them in a row", said)


def test_the_licence_is_the_exact_text_and_every_page_names_it():
    """A changed word would make it another licence. The text comes from polyformproject.org."""
    notice, _, terms = text("LICENSE.md").partition("\n\n")
    assert notice.startswith("Required Notice: Copyright Rameshwor Poudel")
    assert hashlib.sha256(terms.encode()).hexdigest() == (
        "c0ea4a896d2c8c394b29f9427589996db826cd501c512279ff0ed3ef48fabbe5")
    assert 'license = "PolyForm-Noncommercial-1.0.0"' in text("pyproject.toml")
    for name in ("README.md", "CONTRIBUTING.md", "docs/index.html", "docs/guide.html"):
        said = words(name)
        assert "PolyForm Noncommercial" in said, name
        assert not re.search("no licence (file )?yet", said), name


def test_the_readme_runs_every_test_file():
    named = text("README.md").split("## Tests")[1]
    for file in [*ROOT.glob("tests/*.mjs"), *ROOT.glob("tests/page/*.test.mjs")]:
        path = file.relative_to(ROOT).as_posix()
        assert path in named or f"{Path(path).parent.as_posix()}/*.test.mjs" in named, path


def test_the_architecture_page_names_every_module_and_every_address():
    page = text("docs/ARCHITECTURE.md")
    for file in (ROOT / "stepclock").rglob("*.py"):
        assert file.name == "__init__.py" or file.name in page, file.name
    code = text("stepclock/app/api.py") + text("stepclock/app/routes.py")
    calls = re.findall(r'@app\.(get|post|put|patch|delete)\("([^"]+)"', code)
    assert len(calls) > 70
    for method, path in calls:
        said = f"`{method.upper()} {re.sub(r'{[a-z_]+}', '{}', path)}`"
        assert path == "/" or said in re.sub(r"{[a-z_]+}", "{}", page), said


def test_the_keys_are_the_ones_of_the_page():
    code = text("stepclock/app/static/app.mjs").split("const keys = {")[1].split("};")[0]
    label, review = (dict(re.findall(r"(\w+): \w+\.(\w+)", part)) for part in
                     re.findall(r"\{(.*?)\}", code, re.S))
    said = words("docs/guide.html")
    for key, does in {"s": "a repeat starts", "o": "odd, ends here", "Backspace": "undo",
                      "Enter": "the next step ends"}.items():
        assert key in label and f"{key.capitalize()} {does}" in said
    for key, does in {"n": "next edge", "p": "play around it", "e": "the edge is here",
                      "Enter": "repeat is right", "x": "odd repeat", "s": "split in two",
                      "d": "dismiss a false one", "j": "join with the next"}.items():
        assert key in review and f"{key.capitalize()} {does}" in said
    assert len(label) == 4 and len(review) == 8


def test_the_numbers_beside_the_drawn_study_come_from_that_study():
    from test_site import study
    s, said = study(), words("docs/index.html")
    three = s["scores"]["3"]
    assert f"found all {three['found']} others" in said and three["found"] == three["of"] == 37
    assert f"Half of all edges are within {three['edge']:.2f} s" in said
    names = [step["name"] for step in s["steps"]]
    worst = max(range(6), key=lambda k: abs(three["bias"][k]))
    assert (f"the end of “{names[worst - 1]}” comes about {-three['bias'][worst]:.2f} s early"
            in said)
    shown = {k: s["curve"][k] for k in ("plain average", "matching", "step model")}
    assert min(shown, key=lambda k: shown[k][0]) == "matching"
    assert min(shown, key=lambda k: shown[k][3]) == "step model"
    assert "With one label matching leads, with ten the step model does" in said


@pytest.mark.parametrize("name", ["README.md", "docs/index.html", "SECURITY.md",
                                  "docs/ARCHITECTURE.md"])
def test_the_one_way_in_from_the_network_is_not_hidden(name):
    assert "phone" in words(name) and re.search("until you|only when you|only after you",
                                                words(name))


def test_the_security_page_names_every_place_the_program_connects_to():
    said = text("SECURITY.md")
    code = "\n".join(f.read_text(encoding="utf-8") for d in ("ingest", "features", "app")
                     for f in (ROOT / "stepclock" / d).glob("*.py"))
    hosts = set(re.findall(r"https://([a-z0-9.-]+\.[a-z]+)/", code))
    assert "dl.fbaipublicfiles.com" in hosts
    assert {h for h in hosts if f"`{h}`" not in said} == set()


def test_the_page_for_employers_keeps_its_promises():
    """What it says the program cannot do must not appear in what the program can do."""
    said = words("docs/WORKERS.md")
    assert "comparing workers" in said and "stepclock forget" in said and "Blurring is not" in said
    from stepclock.practice import FACTS, Rule
    assert not {"worker", "name", "person"} & {*FACTS, *vars(Rule())}
