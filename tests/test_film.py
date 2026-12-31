"""The film of the program: its words and times. Recording it needs a browser and two minutes."""
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("playwright")
ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("film", ROOT / "scripts" / "film.py")
film = importlib.util.module_from_spec(spec)
spec.loader.exec_module(film)


def test_each_line_stands_until_the_next_scene():
    starts = [10. * i for i in range(len(film.SCENES))]
    rows = film.subtitles(starts, starts[-1] + 9).split("\n")
    assert rows[0] == "WEBVTT" and rows[2] == "00:00.000 --> 00:09.800"
    assert rows[-3].startswith("01:20.000 --> 01:28.800")
    assert sum(" --> " in r for r in rows) == len(film.SCENES)


def test_a_person_can_read_each_line_in_its_time():
    for name, seconds, text in film.SCENES:
        assert len(text) / seconds <= 17, name          # characters in a second, a common limit


def test_a_picture_stays_until_the_next_one():
    text = film.timed([(99.9, "a.jpg"), (100.2, "b.jpg"), (101., "c.jpg")], 100., 103.)
    assert text.split("\n")[1:7] == ["file a.jpg", "duration 0.2000", "file b.jpg",
                                     "duration 0.8000", "file c.jpg", "duration 2.0000"]


def test_the_film_says_that_it_is_drawn_and_that_nothing_is_proven():
    words = " ".join(t for *_, t in film.SCENES)
    assert "drawn" in words and "No real factory job has been timed yet" in words
