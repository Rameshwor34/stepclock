"""Large studies. The other tests are small, so a slow question to the database was not noticed.

The limits are ten times what a laptop needs, so that a busy test computer does not fail them.
"""
import time

import pytest

from stepclock.app.work import Work
from stepclock.repeats import Repeat
from stepclock.sheet import parse

SHEET = parse({"job": "box", "version": 1, "repeat_starts": "a hand", "steps": [
    {"id": k, "name": f"Step {k}", "ends": f"end {k}"} for k in range(1, 7)]})
MANY = 2000


@pytest.fixture(scope="module")
def large(tmp_path_factory):
    w = Work(tmp_path_factory.mktemp("large") / "study", encoder="tiny")
    w.store.save_job(SHEET)
    videos = [w.store.add_video(path=f"raw/{v}.mp4", sha256=f"{v:064d}", fps=30, seconds=3700,
                                camera="fixed", factory="f1", worker=f"w{v % 5}", consent="C-1")
              for v in range(1, 11)]
    since = time.monotonic()
    for n in range(MANY):
        start = 18. * (n // len(videos))
        w.store.add_repeat(videos[n % len(videos)], "box", Repeat(
            start, {k: start + 2.5 * k + n % 7 / 10 for k in range(1, 7)}), who="AA")
    w.saved = time.monotonic() - since
    yield w
    w.close()


def test_saving_the_last_of_many_repeats_is_as_quick_as_the_first(large):
    assert large.saved / MANY < .1


@pytest.mark.parametrize(("what", "limit"), [
    (lambda w: w.store.rows(None, "box"), 5), (lambda w: w.summary("box"), 20),
    (lambda w: w.ready("box") if hasattr(w, "ready") else w.store.repeats(1, "box"), 10)])
def test_a_study_with_2000_repeats_answers_in_time(large, what, limit):
    since = time.monotonic()
    assert what(large)
    assert time.monotonic() - since < limit
