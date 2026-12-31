"""The helpers around a release: notes, pinned actions, and the test of the tests."""
import ast
import importlib.util
import re
from pathlib import Path

import pytest


def script(name):
    spec = importlib.util.spec_from_file_location(name, f"scripts/{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


LOG = """# Changelog

## 0.3.0, 4 January 2027
### New
- One thing

## 0.2.0, not released yet
- Another
"""


def test_a_release_gets_its_own_part_of_the_changelog():
    notes = script("release_notes").notes
    text = notes("v0.3.0", LOG, "0.3.0")
    assert "One thing" in text and "Another" not in text and "Get-FileHash" in text


@pytest.mark.parametrize(("tag", "version", "why"), [
    ("v0.2.0", "0.2.0", "write the day"), ("v0.3.0", "0.2.0", "the code says"),
    ("v0.9.0", "0.9.0", "no part")])
def test_a_release_stops_when_tag_code_and_changelog_differ(tag, version, why):
    with pytest.raises(ValueError, match=why):
        script("release_notes").notes(tag, LOG, version)


def test_an_action_is_fixed_to_a_commit_and_keeps_its_version_as_a_note():
    pin = script("pin_actions")
    before = "      - uses: github/codeql-action/init@v4\n        with: { a: b }\n"
    after = pin.pinned(before, lambda repo, tag: "a" * 40)
    assert after == before.replace("@v4", f"@{'a' * 40}  # v4")
    assert pin.pinned(after, lambda repo, tag: "b" * 40) == after       # done already


def test_every_workflow_can_be_read_and_asks_for_little():
    import yaml
    files = list(Path(".github/workflows").glob("*.yml"))
    assert len(files) >= 5
    for f in files:
        flow = yaml.safe_load(f.read_text(encoding="utf-8"))
        assert flow["permissions"] == {"contents": "read"}, f.name
        for name, job in flow["jobs"].items():
            assert job["timeout-minutes"], (f.name, name)
            writes = {k for k, v in job.get("permissions", {}).items() if v == "write"}
            assert not writes or f.name in ("release.yml", "codeql.yml"), (f.name, name)
    release = Path(".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "--draft" in release         # only a person publishes


def test_the_versions_that_are_allowed_are_the_ones_that_are_tested():
    said = re.search(r'requires-python = ">=3\.(\d+),<3\.(\d+)"',
                     Path("pyproject.toml").read_text())
    tested = re.search(r"python: \[(.+?)\]", Path(".github/workflows/tests.yml").read_text())[1]
    assert re.findall(r"3\.(\d+)", tested) == [str(n) for n in range(int(said[1]), int(said[2]))]


def test_every_dependency_stops_before_its_next_main_version():
    import tomllib
    for line in tomllib.loads(Path("pyproject.toml").read_text())["project"]["dependencies"]:
        assert re.match(r"[\w-]+>=[\d.]+,<\d+(?: ;|$)", line), line


def test_a_mistake_changes_one_place_of_the_code():
    mutate = script("mutate")
    tree = ast.parse("def f(a):\n    if a < 3:\n        return a + 1\n    return 0\n")
    places = mutate.places(tree)
    assert {kind for _, kind in places} == {"compare", "operator", "number", "condition"}
    codes = {ast.unparse(mutate.broken(tree, p)[0]) for p in places}
    assert len(codes) == len(places) and ast.unparse(tree) not in codes
