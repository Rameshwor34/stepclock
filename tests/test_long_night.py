"""The long run writes a line for each video, and a leak does not pass."""
import csv
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("long_night", Path("scripts/long_night.py"))
night = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(night)


def test_it_goes_round_until_the_hours_are_full(ffmpeg_video, tmp_path):
    video = ffmpeg_video("night.mp4", seconds=6)
    out = tmp_path / "night.csv"
    rows = night.night([video], 3.5 * night.probe(video).seconds / 3600, out, encoder="tiny",
                       tell=lambda _: None)
    lines = list(csv.DictReader(out.open(encoding="utf-8")))
    assert len(rows) == len(lines) == 4 and float(lines[0]["memory_mb"]) > 20
    study = tmp_path / "night.study"
    assert not [*study.glob("raw/*"), *study.glob("feat/*"), *study.glob("proxy/*")], "all gone"


def test_it_stops_before_the_disk_is_full(ffmpeg_video, tmp_path, monkeypatch):
    video = ffmpeg_video("night.mp4", seconds=6)
    monkeypatch.setattr(night, "SPARE", 1e30)
    assert night.night([video], 1, tmp_path / "n.csv", encoder="tiny", tell=lambda _: None) == []


@pytest.mark.parametrize(("last", "word"), [(1050, "fine"), (1400, "it grows")])
def test_memory_that_grows_is_named(last, word):
    rows = [{"hours_so_far": h, "memory_mb": m} for h, m in ((.5, 900), (1, 1000), (3, last))]
    assert word in night.verdict(rows)
