"""Every table and figure of the paper from two saved files. Tried on made-up results only."""
import csv
import json

import pytest

from stepclock import cli, paper
from stepclock.factories import clean


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    folder = tmp_path_factory.mktemp("saved")
    files = {}
    for name, result in paper.made_up_results().items():
        files[name] = folder / f"factories-{name}-abc.json"
        files[name].write_text(json.dumps(clean(result), allow_nan=False))
    return files


@pytest.fixture(scope="module")
def built(saved, tmp_path_factory):
    out = tmp_path_factory.mktemp("paper")
    paper.build(saved["exam"], saved["calibrate"], out)
    return out


def rows(folder, name):
    [f] = folder.glob(f"*{name}.csv")
    with f.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def change(file, tmp_path, how):
    data = json.loads(file.read_text())
    how(data)
    out = tmp_path / file.name
    out.write_text(json.dumps(data))
    return out


def test_all_tables_and_figures_are_there(built):
    names = {f.name.removeprefix("MADE-UP-") for f in built.iterdir()}
    for table in ("study", "main", "tests", "jobs", "constant", "ranges"):
        assert {f"table-{table}.csv", f"table-{table}.tex"} <= names
    for figure in ("labels", "factories", "ranges", "edges"):
        assert {f"figure-{figure}.svg", f"figure-{figure}.pdf"} <= names
    assert "results.md" in names


def test_made_up_results_say_so_in_every_single_file(built):
    from pypdf import PdfReader
    for f in built.iterdir():
        assert f.name.startswith("MADE-UP-"), f.name
        if f.suffix == ".pdf":
            assert "MADE-UP DATA" in PdfReader(f).pages[0].extract_text()
        elif f.suffix != ".csv":            # a comment line would break a table
            assert "MADE-UP DATA" in f.read_text(encoding="utf-8")


def test_unmarked_results_count_as_made_up_and_real_ones_do_not(saved, tmp_path):
    for value, want in ((None, True), (False, False)):
        def mark(data, value=value):
            data.pop("made_up", None)
            if value is not None:
                data["made_up"] = value
        files = [change(saved[k], tmp_path, mark) for k in ("exam", "calibrate")]
        paper.build(*files, tmp_path / str(want))
        marked = [f.name.startswith("MADE-UP-") for f in (tmp_path / str(want)).iterdir()]
        assert marked and all(m is want for m in marked)
        if not want:
            assert not any(b"MADE-UP" in f.read_bytes() for f in (tmp_path / str(want)).iterdir())


def test_the_same_files_give_the_same_bytes(saved, built, tmp_path):
    """So that a reader can check that nobody touched a figure by hand."""
    paper.build(saved["exam"], saved["calibrate"], tmp_path)
    for f in built.iterdir():
        assert (tmp_path / f.name).read_bytes() == f.read_bytes(), f.name


def test_the_main_table_repeats_the_numbers_of_the_study(saved, built):
    data = json.loads(saved["exam"].read_text())
    want = next(s for s in data["summary"] if (s["labels"], s["method"]) == (10, "step model"))
    row = next(r for r in rows(built, "table-main")
               if (r["Labels"], r["Method"]) == ("10", "step model"))
    m = want["misbooked_pct"]
    assert row["Misbooked, %"] == f"{m['mean']:.2f} ({m['low']:.2f} to {m['high']:.2f})"
    assert len(rows(built, "table-jobs")) == 12         # every exam job, not only the mean
    five = rows(built, "table-tests")
    assert [r["Verdict"] for r in five] == [t["verdict"] for t in data["five_tests"]["tests"]]
    text = next(built.glob("*results.md")).read_text(encoding="utf-8")
    assert "stopwatch" in text and "general AI model" in text       # what the files cannot say


@pytest.mark.parametrize("how, word", [
    (lambda d: d["jobs"][0]["scores"].update(misbooked_pct=.01), "do not fit"),
    (lambda d: d["five_tests"]["tests"][0].update(verdict="passed", limit=1), "do not fit"),
    (lambda d: d.update(commit="other"), "commit"),
    (lambda d: d.update(part="tune"), "exam"),
])
def test_a_file_that_was_changed_is_refused(saved, tmp_path, how, word):
    with pytest.raises(ValueError, match=word):
        paper.build(change(saved["exam"], tmp_path, how), saved["calibrate"], tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_a_job_that_left_the_study_is_named(saved, tmp_path):
    def out(d):
        d["left_out"] = [{"factory": "factory_099", "job": "j", "median": .41,
                          "reason": "two people do not agree, also after one fix"}]
    paper.build(change(saved["exam"], tmp_path, out), saved["calibrate"], tmp_path / "o")
    assert "factory_099" in next((tmp_path / "o").glob("*results.md")).read_text(encoding="utf-8")


def test_the_command(saved, tmp_path, capsys):
    assert cli.main(["paper", str(saved["exam"]), str(saved["calibrate"]), "--out",
                     str(tmp_path / "a")]) == 0
    assert "made-up" in capsys.readouterr().out.lower()
    assert cli.main(["paper", "--made-up", "--out", str(tmp_path / "b")]) == 0
    assert list((tmp_path / "b").glob("*.pdf"))
    assert cli.main(["paper", "--out", str(tmp_path / "c")]) == 2


def test_tex_and_csv_survive_odd_names():
    t = paper.Table("x", "50% of a_b & c", ["A_1", "B, %"], [["f_1 & g", "3%"]])
    assert r"f\_1 \& g & 3\%" in t.tex("") and r"50\% of a\_b \& c" in t.tex("")
    assert t.csv().splitlines()[0] == 'A_1,"B, %"'
