"""What Stepclock is made of, for a buyer who asks and before a sale."""
import json
from importlib import metadata
from pathlib import PurePosixPath

import pytest

from stepclock import __version__, cli, parts


def test_every_package_the_program_needs_is_in_the_list():
    names = {p["name"].lower() for p in parts.packages()}
    assert {"numpy", "torch", "fastapi", "starlette", "openpyxl", "cryptography"} <= names
    assert not {"pytest", "ruff", "mypy"} & names      # tools of the author
    by = {p["name"].lower(): p for p in parts.packages()}
    assert by["numpy"]["version"] == metadata.version("numpy") and by["numpy"]["licence"]


def test_what_a_package_needs_for_an_extra_counts_too():
    assert parts.wanted("a ; extra == 'x'") is None
    assert parts.wanted("a[y] ; extra == 'x'", {"", "x"}) == ("a", {"", "y"})


def test_a_library_hidden_in_a_package_is_found(monkeypatch):
    """The package says BSD. The video encoder that is packed with it is under the GPL."""
    class Package:
        files = [PurePosixPath("av.libs/libx264-1f2e.so.165"), PurePosixPath("av/__init__.py")]
    assert parts._inside(Package()) == ["x264"]
    monkeypatch.setattr(parts, "_brought", lambda: [
        {"name": "av", "licence": "BSD-3-Clause", "inside": ["x264"]}])
    told = " ".join(parts.to_settle())
    assert "av" in told and "GPL" in told


def test_no_package_brings_a_library_under_the_gpl_along():
    assert not [p["name"] for p in parts.packages() if p["inside"]]
    assert "GPL" not in " ".join(parts.to_settle())


def test_the_models_are_in_the_list_with_their_terms():
    rows = {r["name"]: r for r in parts.others()}
    assert rows["V-JEPA 2.1, trained weights"]["licence"] is None
    assert rows["V-JEPA 2, trained weights"]["licence"] == "MIT"
    assert "V-JEPA 2.1" in " ".join(parts.to_settle("vitl"))
    assert "V-JEPA 2.1" not in " ".join(parts.to_settle("vitl2"))


def test_the_fonts_travel_with_their_terms():
    rows = {r["name"]: r for r in parts.others()}
    assert rows["Noto Sans Bengali and Devanagari"]["licence"] == "OFL-1.1"
    text = parts.notices()
    assert "SIL OPEN FONT LICENSE" in text and "notofonts/devanagari" in text


def test_the_list_follows_the_standard_that_buyers_read():
    bom = parts.cyclonedx()
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.6"
    assert bom["metadata"]["component"]["version"] == __version__
    refs = [c["bom-ref"] for c in bom["components"]]
    assert len(refs) == len(set(refs)) > 25
    numpy = next(c for c in bom["components"] if c["name"] == "numpy")
    assert numpy["purl"] == f"pkg:pypi/numpy@{metadata.version('numpy')}"
    assert {d["ref"] for d in bom["dependencies"]} <= {*refs, bom["metadata"]["component"][
        "bom-ref"]}
    root = next(d for d in bom["dependencies"] if d["ref"].startswith("pkg:pypi/stepclock"))
    assert any(r.startswith("pkg:pypi/torch@") for r in root["dependsOn"])
    model = next(c for c in bom["components"] if c["name"] == "V-JEPA 2.1, trained weights")
    assert model["type"] == "machine-learning-model" and "licenses" not in model


@pytest.mark.parametrize("raw, want", [
    ("numpy>=2.1", "numpy"), ("uvicorn[standard]>=0.3 ; extra == 'all'", None),
    ("colorama ; sys_platform == 'no_such_system'", None), ("typing_extensions (>=4)",
                                                            "typing_extensions")])
def test_which_requirements_count_here(raw, want):
    got = parts.wanted(raw)
    assert (got and got[0]) == want


def test_the_command_writes_both_files_and_can_stop_a_release(tmp_path, capsys):
    assert cli.main(["parts", "--out", str(tmp_path)]) == 0
    assert json.loads((tmp_path / "stepclock.cdx.json").read_text(encoding="utf-8"))["components"]
    text = (tmp_path / "THIRD_PARTY.txt").read_text(encoding="utf-8")
    assert "numpy" in text and "Redistribution and use in source and binary forms" in text
    assert "to settle before you sell" in capsys.readouterr().out
    assert cli.main(["parts", "--out", str(tmp_path), "--sale"]) == 1
