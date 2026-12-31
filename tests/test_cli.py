import json

import pytest

from stepclock import cli
from stepclock.app.db import Store


def test_doctor_ends_with_an_error_code_when_something_is_missing(tmp_path, capsys):
    assert cli.main(["doctor", "--weights", str(tmp_path / "none.pt")]) == 1
    assert "weights" in capsys.readouterr().out


def test_bench_writes_what_it_measured(tmp_path, capsys):
    cli.main(["bench", "--models", "tiny", "--batch", "2", "--rounds", "1", "--dev", "cpu",
              "--data", str(tmp_path)])
    [r] = json.loads((tmp_path / "runs" / "bench.json").read_text())["results"]
    assert r["model"] == "tiny"
    assert "minutes" in capsys.readouterr().out


def test_scout_makes_one_sheet_for_each_clip(ffmpeg_video, tmp_path):
    cli.main(["scout", str(ffmpeg_video("a.mp4")), "--data", str(tmp_path), "--every", "1"])
    assert (tmp_path / "scout" / "a.jpg").exists()


def test_a_mistake_is_one_clear_line_and_no_wall_of_code(tmp_path, capsys):
    assert cli.main(["exam", "no_such_job", "--data", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "no job no_such_job" in err and "Traceback" not in err


def test_from_a_video_to_its_removal(ffmpeg_video, tmp_path, capsys, monkeypatch):
    d = ["--data", str(tmp_path), "--encoder", "tiny"]
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "a.mp4").write_bytes(ffmpeg_video("a.mp4").read_bytes())
    cli.main(["job", "configs/jobs/pack_shirt.yaml", *d])
    add = ["add", "raw/a.mp4", "--consent", "C-7", "--camera", "fixed", "--factory", "f",
           "--worker", "w1", *d]
    assert cli.main(add) == 1 and "faces may show" in capsys.readouterr().out
    assert cli.main([*add, "--sure", "--who", "QA"]) == 0
    cli.main(["features", *d])
    assert (tmp_path / "feat" / "v0001.tiny.npy").exists()
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert cli.main(["forget", "C-7", *d]) == 1
    assert (tmp_path / "raw" / "a.mp4").exists()
    assert cli.main(["about", "C-7", "--out", str(tmp_path / "about.txt"), *d]) == 0
    assert "raw/a.mp4" in (tmp_path / "about.txt").read_text(encoding="utf-8")
    assert cli.main(["forget", "C-7", "--video", "9", *d]) == 1
    monkeypatch.setattr("builtins.input", lambda _: "C-7")
    assert cli.main(["forget", "C-7", *d]) == 0
    assert not list(tmp_path.rglob("*.mp4")) and not list(tmp_path.rglob("*.npy"))
    assert Store(tmp_path / "labels" / "stepclock.sqlite").videos() == []
    capsys.readouterr()
    assert cli.main(["retention", "--days", "14", "--who", "QA", *d]) == 0
    said = capsys.readouterr().out
    assert "after 14 days" in said and "C-7, 1 video," in said


def test_a_sheet_never_replaces_a_file_without_a_word(tmp_path, capsys):
    d = ["--data", str(tmp_path / "data"), "--encoder", "tiny"]
    out = tmp_path / "mine.pdf"
    out.write_text("approved by hand")
    cli.main(["job", "configs/jobs/pack_shirt.yaml", *d])
    assert cli.main(["sheet", "pack_shirt", "--out", str(out), *d]) == 2
    assert "--force" in capsys.readouterr().err and out.read_text() == "approved by hand"
    assert cli.main(["sheet", "pack_shirt", "--out", str(out), "--force", *d]) == 0
    assert out.read_bytes()[:4] == b"%PDF"


def test_the_video_model_is_never_replaced_by_the_stand_in_silently(ffmpeg_video, tmp_path, capsys):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "a.mp4").write_bytes(ffmpeg_video("a.mp4").read_bytes())
    d = ["--data", str(tmp_path), "--weights", str(tmp_path / "none.pt")]
    cli.main(["add", "raw/a.mp4", "--consent", "x", "--camera", "fixed", "--factory", "f",
              "--worker", "w1", "--sure", "--who", "QA", *d])
    assert cli.main(["features", *d]) == 2
    assert "no weights" in capsys.readouterr().err


@pytest.mark.parametrize("name, ok", [("made up", True), ("IMPACT", False)])
def test_weights_from_non_commercial_data_are_not_released(name, ok):
    from stepclock.licences import check_release
    if ok:
        check_release([name])
    else:
        with pytest.raises(ValueError, match="IMPACT"):
            check_release([name])
