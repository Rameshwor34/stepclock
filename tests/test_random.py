"""Input that nobody thought of. Hypothesis makes it up and keeps the shortest example that fails.

The rules here are about every input: a wrong one gets a sentence, never a crash, and what is
accepted can be read again without a change.
"""
import json
import sqlite3
import string

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from stepclock.app.db import Store
from stepclock.app.export import _safe
from stepclock.app.phone import Phone
from stepclock.app.work import Work
from stepclock.repeats import PAUSE, Repeat
from stepclock.sheet import SheetError, new, parse

QUICK = settings(max_examples=150, deadline=None,
                 suppress_health_check=[HealthCheck.function_scoped_fixture])
WORDS = st.text(st.characters(codec="utf-8"), max_size=90)
ANY = st.recursive(st.none() | st.booleans() | st.integers() | st.floats() | WORDS,
                   lambda x: st.lists(x, max_size=4) | st.dictionaries(WORDS, x, max_size=4),
                   max_leaves=12)
STEP = st.fixed_dictionaries(
    {"id": st.integers(-1, 6) | ANY, "name": WORDS | ANY, "ends": WORDS | ANY},
    optional={"may_skip": st.booleans() | ANY, "hint": WORDS, "machine": ANY})
SHEETS = st.fixed_dictionaries(
    {"job": st.text(string.ascii_lowercase + "_ -.é/\\", max_size=70) | ANY,
     "version": st.integers(-1, 5) | ANY, "repeat_starts": WORDS | ANY,
     "steps": st.lists(STEP, max_size=5) | ANY},
    optional={"odd_when": st.lists(WORDS, max_size=3) | ANY, "colour": ANY})


@QUICK
@given(SHEETS | ANY)
def test_a_step_sheet_is_read_or_refused_with_a_sentence(sheet):
    for read in (parse, new):
        try:
            s = read(sheet)
        except SheetError as e:
            assert len(str(e)) > 10
            continue
        again = json.loads(json.dumps(s.as_dict()))
        assert parse(again) == s and yaml.safe_load(yaml.safe_dump(again)) == again


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    s = Store(tmp_path_factory.mktemp("random") / "s.sqlite")
    s.save_job(parse({"job": "box", "version": 1, "repeat_starts": "a hand", "steps": [
        {"id": 1, "name": "A", "ends": "a"}, {"id": 2, "name": "B", "ends": "b", "may_skip": True},
        {"id": 3, "name": "C", "ends": "c"}]}))
    s.film = s.add_video(path="raw/a.mp4", sha256="1" * 64, fps=30, seconds=100, camera="fixed",
                          factory="f", worker="w", consent="C")
    yield s
    s.close()


SECONDS = st.floats(-5, 110) | st.sampled_from([float("nan"), float("inf"), 0., 100.])


@QUICK
@given(SECONDS, st.dictionaries(st.integers(0, 4), SECONDS, max_size=4),
       st.sampled_from(["normal", "odd", "unfinished", "strange"]))
def test_only_repeats_that_can_be_true_reach_the_study(store, start, ends, kind):
    before = len(store.rows(store.film, "box"))
    try:
        id_ = store.add_repeat(store.film, "box", Repeat(start, ends, kind), who="AA")
    except (ValueError, KeyError, sqlite3.IntegrityError) as e:
        assert str(e) and len(store.rows(store.film, "box")) == before     # nothing half saved
        return
    row = next(r for r in store.rows(store.film, "box") if r["id"] == id_)
    seconds = [e["seconds"] for e in row["edges"]]
    assert all(0 <= s <= 101 for s in seconds) and seconds == sorted(seconds)
    assert {e["step"] for e in row["edges"]} <= {0, 1, 2, 3} - {PAUSE}
    if kind == "normal":
        assert {1, 3} <= {e["step"] for e in row["edges"]}
    store.remove_repeat(id_, "AA")


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.binary(min_size=1, max_size=4000), st.data())
def test_a_file_from_a_phone_arrives_whole_whatever_the_order_of_the_pieces(tmp_path_factory,
                                                                            content, data):
    """Pieces come twice, too late or out of order when the Wi-Fi is weak."""
    work = Work(tmp_path_factory.mktemp("phone") / "study", encoder="tiny")
    work.expect = lambda name, blur, size: name         # the detector is not what is tested here
    phone = Phone(work)
    try:
        id_, here = phone.begin("a.mp4", len(content)), 0
        while here < len(content):
            at = data.draw(st.integers(0, len(content)) | st.just(here), label="from")
            long = data.draw(st.integers(1, 1500), label="long")
            taken, now = phone.add(id_, at, content[at:min(at + long, len(content))])
            assert taken == (at == here) and now >= here
            here = now
            if here < len(content):
                with pytest.raises(ValueError):
                    phone.finish(id_)
            if not taken:                       # the phone asks where to go on
                here = phone.add(id_, here, content[here:here + long])[1]
        with pytest.raises(ValueError):
            phone.add(id_, here, b"more")
        assert phone.finish(id_)["copy"].read_bytes() == content
    finally:
        work.close()


@QUICK
@given(WORDS)
def test_no_typed_text_starts_a_formula(text):
    safe = _safe(text)
    assert safe[:1] not in tuple("=+-@\t\r") or not safe
    assert safe.endswith(text)
