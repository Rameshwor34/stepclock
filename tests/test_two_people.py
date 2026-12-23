"""Two people label the exam. The truth is between them, once they have looked again."""
import pytest

from stepclock.app.db import Store
from stepclock.repeats import Repeat
from stepclock.sheet import parse
from stepclock.two_people import compare_people, look_again

JOB = parse({"job": "box", "version": 1, "repeat_starts": "x",
             "steps": [{"id": k, "name": f"S{k}", "ends": "x"} for k in (1, 2)]})


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "l.sqlite")
    s.save_job(JOB)
    s.add_video(path="a.mp4", sha256="a", fps=30, seconds=300, camera="head", factory="f",
                worker="w", consent="c")
    return s


def label(store, who, round, shift=0.0, n=4, **change):
    for i in range(n):
        t = 10.0 * i
        store.add_repeat(1, "box", Repeat(t + shift, {1: t + 4 + shift + change.get("inner", 0),
                                                      2: t + 9 + shift}), split="exam", who=who,
                         round=round)


def test_the_truth_is_the_mean_of_both(store):
    label(store, "AA", 1)
    label(store, "BB", 2, shift=.2)
    r = compare_people(store, "box", 1)
    assert r["people"] == ["AA", "BB"] and r["open"] == [] and r["median"] == pytest.approx(.2)
    ids, truth = zip(*r["truth"])
    assert ids == (1, 2, 3, 4) and truth[1].start == pytest.approx(10.1)
    assert truth[1].ends == {1: pytest.approx(14.1), 2: pytest.approx(19.1)}
    assert r["alone"]["AA"][1].start == 10 and r["alone"]["BB"][1].start == pytest.approx(10.2)


def test_a_large_gap_has_to_be_looked_at_again_and_the_first_answer_stays(store):
    label(store, "AA", 1)
    label(store, "BB", 2, shift=.6)
    r = compare_people(store, "box", 1)
    assert {o["why"] for o in r["open"]} == {"more than 0.5 s apart"} and len(r["open"]) == 12
    for o in r["open"]:
        store.correct(o["edges"][2], store.edge(o["edges"][2])["seconds"] - .4, "BB")
    again = compare_people(store, "box", 1)
    assert again["open"] == [] and again["truth"][0][1].ends[1] == pytest.approx(4.1)
    [first, second] = store.history(store.edge(r["open"][1]["edges"][2])["repeat"], 1)
    assert [first["seconds"], second["seconds"]] == [pytest.approx(4.6), pytest.approx(4.2)]
    # How far apart two people really are is the gap before they looked again.
    assert again["median"] == pytest.approx(.6) and again["alone"]["BB"][0].start == .6


def test_when_both_looked_again_and_still_differ_the_mean_counts(store):
    label(store, "AA", 1)
    label(store, "BB", 2, inner=.8)
    for o in (first := compare_people(store, "box", 1)["open"]):
        store.correct(o["edges"][2], store.edge(o["edges"][2])["seconds"], "BB")
    assert len(first) == 4 == len(compare_people(store, "box", 1)["open"])     # only one looked
    for o in first:
        store.correct(o["edges"][1], store.edge(o["edges"][1])["seconds"], "AA")
    r = compare_people(store, "box", 1)
    assert r["open"] == [] and r["truth"][0][1].ends[1] == pytest.approx(4.4)


def test_what_only_one_person_saw_is_open(store):
    label(store, "AA", 1, n=4)
    label(store, "BB", 2, n=3)
    [gap] = compare_people(store, "box", 1)["open"]
    assert gap["why"] == "only one person has this repeat" and gap["at"] == 30


def test_one_calls_it_odd(store):
    label(store, "AA", 1, n=1)
    store.add_repeat(1, "box", Repeat(0, {1: 4, 2: 9}, "odd"), split="exam", who="BB", round=2)
    assert [o["why"] for o in compare_people(store, "box", 1)["open"]] == ["one says odd"]


def test_the_same_person_twice_is_not_two_people(store):
    label(store, "AA", 1)
    label(store, "aa ", 2)
    with pytest.raises(ValueError, match="two different people"):
        compare_people(store, "box", 1)


def test_one_labelling_is_not_enough(store):
    label(store, "AA", 1)
    with pytest.raises(ValueError, match="second person"):
        compare_people(store, "box", 1)


def test_only_the_own_answer_of_a_person_counts(store):
    label(store, "AA", 1)
    label(store, "BB", 2, inner=.8)
    first = compare_people(store, "box", 1)["open"][0]
    store.correct(first["edges"][2], 4.1, "AA")         # A moves an edge of B
    assert len(compare_people(store, "box", 1)["open"]) == 4


def test_the_page_tells_each_person_only_where_to_look(store):
    label(store, "AA", 1)
    label(store, "BB", 2, inner=.8)
    mine = look_again(store, "box", 1, 2)
    assert mine["median"] == 0 and len(mine["places"]) == 4
    place = mine["places"][0]
    assert place.keys() == {"at", "step", "why", "edge"}
    assert place["at"] == 4                             # to the second: no answer is given away
    store.correct(place["edge"], 4.8, "BB")
    assert len(look_again(store, "box", 1, 2)["places"]) == 3
    assert len(look_again(store, "box", 1, 1)["places"]) == 4
    assert look_again(store, "box", 99, 1) == {"places": [], "median": None}


def test_the_page_asks_for_the_places_of_one_labelling(tmp_path):
    from fastapi.testclient import TestClient

    from stepclock.app.api import make_app
    from stepclock.app.work import Work
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(JOB)
    work.store.add_video(path="a.mp4", sha256="a", fps=30, seconds=300, camera="head",
                         factory="f", worker="w", consent="c")
    label(work.store, "AA", 1)
    label(work.store, "BB", 2, inner=.8)
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    r = web.get("/videos/1/look-again?job=box&round=2")
    assert r.status_code == 200 and len(r.json()["places"]) == 4
    assert "0.8" not in r.text and "AA" not in r.text
    assert web.get("/videos/1/look-again?job=box&round=3").status_code == 422
