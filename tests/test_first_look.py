"""Trying the program before the large model is there, and learning to label."""
import pytest
from fastapi.testclient import TestClient

from stepclock.app.api import make_app
from stepclock.app.db import Store
from stepclock.app.work import Work
from stepclock.repeats import Repeat

JOB = "made_up_box"


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path, encoder="vitl", weights=tmp_path / "not_there.pt")
    yield w
    w.close()


def test_somebody_without_the_model_can_try_everything_and_is_told(work):
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    v = web.post("/tour").json()["video"]
    assert web.get(f"/videos/{v}").json()["state"] == "ready", "made with the small model"
    assert web.get("/study").json()["looking"] == "vitl"
    with pytest.raises(ValueError, match="opens only once"):
        work.exam(JOB)
    assert web.post("/look-first", params={"on": False}).json() == {"encoder": "vitl",
                                                                    "looking": False}
    row = web.get(f"/videos/{v}").json()
    assert row["state"] == "failed", "the real model makes its own features, and it is missing"
    assert web.get("/study").json()["looking"] is None


def test_the_download_gets_the_real_model_while_somebody_looks_around(work, monkeypatch):
    got = []
    monkeypatch.setattr("stepclock.app.work.model_files.get",
                        lambda name, tell: got.append(name) or "weights")
    work.look_first()
    work.order("weights")
    work.get("weights")
    assert got == ["vitl"]


def test_a_person_learns_how_close_the_labels_are(work):
    v = work.tour()
    truth = work.store.video(v)["facts"]["truth"]
    with pytest.raises(ValueError, match="label one repeat"):
        work.score(v, JOB)
    a, b = truth[0], truth[2]
    work.store.add_repeat(v, JOB, Repeat(a[0], dict(enumerate(a[1:], 1))), who="AA")
    off = Repeat(b[0], {k: t + (.4 if k == 3 else 0) for k, t in enumerate(b[1:], 1)})
    work.store.add_repeat(v, JOB, off, who="AA")
    s = work.score(v, JOB)
    assert (s["found"], s["of"], s["wrong"]) == (2, 9, 0)
    assert s["off"] == pytest.approx(.4 / 12, abs=.002)
    assert s["worst"][0]["step"] == 3 and s["worst"][0]["off"] == pytest.approx(.4, abs=.002)


def test_no_name_from_outside_gets_into_a_statement(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    with pytest.raises(KeyError, match="no column"):
        s._add("log", **{"what) VALUES (1); DROP TABLE log; --": 1})
    with pytest.raises(KeyError):
        s._add("sqlite_master", name="x")
    s.close()


def test_the_real_model_can_be_fetched_while_somebody_looks_around(work):
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    work.look_first()
    row = next(r for r in web.get("/computer").json() if r["id"] == "weights")
    assert not row["ok"] and "no terms" in row["terms"] and "MIT" in row["terms"]


def test_minutes_of_work_are_counted_beside_what_a_stopwatch_needs(work):
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    v = work.tour()
    work.store.add_repeat(v, JOB, Repeat(1, {1: 4, 2: 6, 3: 8, 4: 11, 5: 13}), who="AA")
    for _ in range(4):
        web.post(f"/videos/{v}/spent", params={"job": JOB, "seconds": 15})
    assert web.get(f"/jobs/{JOB}/spent").json() == {"minutes": 1.0, "repeats": 1, "watched": .2}
    for wrong in ({"seconds": 900}, {"seconds": -1}, {"seconds": 15, "job": "none"}):
        assert web.post(f"/videos/{v}/spent", params={"job": JOB} | wrong).status_code >= 400
    work.store.forget(work.store.video(v)["consent"], who="AA")
    assert web.get(f"/jobs/{JOB}/spent").json()["minutes"] == 0
