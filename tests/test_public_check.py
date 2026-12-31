"""One command gives the same numbers again, and says so when they differ."""
import importlib.util
import json
import shutil
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

SPEC = importlib.util.spec_from_file_location("public_check", Path("scripts/public_check.py"))
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


@pytest.fixture
def clips(ffmpeg_video, tmp_path, monkeypatch):
    film = ffmpeg_video("public.mp4", seconds=8)

    def fetch(worker, clip, folder, web):
        to = folder / "raw" / f"factory051_worker{worker:03d}_{clip:05d}.blurred.mp4"
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(film, to)
    monkeypatch.setattr(check, "_scout", lambda: SimpleNamespace(
        client=lambda: nullcontext(), fetch=fetch))
    monkeypatch.setattr(check, "SAVED", tmp_path / "saved.json")
    return ["--data", str(tmp_path / "data"), "--encoder", "tiny"]


def test_the_same_clips_give_the_same_numbers(clips, capsys):
    assert check.main(clips) == 2, "nothing saved yet"
    assert check.main([*clips, "--save"]) == 0
    assert check.main(clips) == 0
    assert "Every number is the one that was saved" in capsys.readouterr().out
    saved = json.loads(check.SAVED.read_text())
    one = next(iter(saved["tiny"]["clips"].values()))
    one["rows"] += 1
    one["size_of_a_row"] *= 1.0005
    check.SAVED.write_text(json.dumps(saved))
    assert check.main(clips) == 1
    out = capsys.readouterr().out
    assert "rows:" in out and "size_of_a_row:" not in out.split("saved", 1)[-1]
