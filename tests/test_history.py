"""Who decided what and when, and studies that an older Stepclock made."""
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from stepclock.app import schema
from stepclock.app.api import make_app
from stepclock.app.db import Store
from stepclock.app.work import Work
from stepclock.line import lines
from stepclock.repeats import Repeat
from stepclock.sheet import parse
from stepclock.words import iso

OLD = sorted(Path("tests/studies").glob("*.sql"))
LAST = Path("tests/studies/0.2.0b.sql")       # with the second layout
SHEET = {"job": "a_job", "version": 1, "repeat_starts": "touch",
         "steps": [{"id": 1, "name": "A", "ends": "x"}, {"id": 2, "name": "B", "ends": "y"}]}
RATED = {"steps": {k: {"rating": 1.0, "allowance": .12} for k in "12"}}


def old_study(file, folder):
    path = folder / "stepclock.sqlite"
    db = sqlite3.connect(path)
    db.executescript(file.read_text(encoding="utf-8"))
    db.close()
    return path


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path, encoder="tiny")
    w.store.save_job(parse(SHEET))
    for n in (1, 2):
        (w.raw / f"{n}.mp4").write_bytes(b"video")
        w.store.add_video(path=f"raw/{n}.mp4", sha256=str(n) * 64, fps=30, seconds=90,
                          camera="fixed", factory="F1", worker=f"W{n}", consent="C-001")
    for start in (0, 10, 20):
        w.store.add_repeat(1, "a_job", Repeat(start, {1: start + 2, 2: start + 5}), who="AA")
    yield w
    w.store.close()


@pytest.fixture
def web(work):
    return TestClient(make_app(work), base_url="http://127.0.0.1")


# ---- studies of older versions ----
@pytest.mark.parametrize("file", OLD, ids=lambda f: f.stem)
def test_a_study_of_every_older_version_opens_with_all_that_is_in_it(file, tmp_path):
    s = Store(old_study(file, tmp_path))
    assert schema.layout(s.db) == schema.NEWEST
    assert len(s.videos()) == 2 and s.job("fold_box").names[2] == "Tape"
    normal = [r for _, r in s.repeats(1, "fold_box", approved=1) if r.kind == "normal"]
    assert len(normal) == 6 and normal[0].ends == {1: 4.25, 2: 6, 3: 9}
    assert [h["seconds"] for h in s.history(1, 1)] == [4, 4.25]
    [(guess, r)] = s.repeats(1, "fold_box", approved=0)
    row = s.repeat_row(guess)
    assert row["asks"] == 2 and row["reason"] is None and r.doubt == {1: .1, 2: .4}
    assert s.approved_by("fold_box") == "QA" and s.approval("fold_box")["made"] == ""
    assert [r["kind"] for r in s.runs("fold_box")] == ["model", "exam"]
    with pytest.raises(ValueError, match="once"):
        s.open_exam("fold_box")
    # A new repeat never gets a number that an exam or a model remembers.
    assert s.add_repeat(1, "fold_box", Repeat(110, {1: 111, 3: 113}), who="AA") == guess + 1
    s.close()


@pytest.mark.parametrize("file", OLD, ids=lambda f: f.stem)
def test_an_older_study_is_copied_before_it_is_changed(file, tmp_path):
    was = {"0.2.0b": 2, "0.2.0c": 3}.get(file.stem, 0)
    s = Store(old_study(file, tmp_path))
    [copy] = s.copies()
    db = sqlite3.connect(copy)
    assert schema.layout(db) == was and db.execute("SELECT count(*) FROM video").fetchone() == (2,)
    db.close()
    s.close()
    Store(tmp_path / "stepclock.sqlite").close()
    assert len(list(tmp_path.glob("backup/*"))) == 1, "the second start has nothing to upgrade"


def test_a_failed_upgrade_leaves_the_study_as_it_was(tmp_path, monkeypatch):
    path = old_study(LAST, tmp_path)
    before = sqlite3.connect(path)
    was = list(before.iterdump())
    before.close()
    monkeypatch.setitem(schema.STEPS, schema.NEWEST, [*schema.STEPS[schema.NEWEST], "NO SQL"])
    with pytest.raises(ValueError, match=r"nothing in it was changed.*copy is here"):
        Store(path)
    after = sqlite3.connect(path)
    assert list(after.iterdump()) == was and schema.layout(after) == 2
    after.close()


def test_the_approval_of_a_line_from_before_its_state_was_kept_has_to_be_given_again(tmp_path):
    old_study(LAST, tmp_path)
    w = Work(tmp_path.parent / "none", encoder="tiny")
    w.store.close()
    w.store = Store(tmp_path / "stepclock.sqlite")
    [r] = lines(w)
    assert r["name"] == "L" and r["approved_by"] is None
    w.store.close()


def test_a_question_from_before_its_number_was_kept_counts_for_nothing(tmp_path):
    """Layout 3 asked whether a step was skipped, and did not say how clear that was."""
    s = Store(old_study(Path("tests/studies/0.2.0c.sql"), tmp_path))
    guess = next(r for r in s.rows(1, "fold_box") if r["asks"] == 2)
    s.review(guess["id"], approved=1, who="AA")
    assert s.skip_answers() == []
    s.close()


def test_a_study_of_a_newer_version_is_refused_and_not_touched(tmp_path):
    path = tmp_path / "s.sqlite"
    Store(path).close()
    db = sqlite3.connect(path)
    db.execute(f"PRAGMA user_version = {schema.NEWEST + 1}")
    db.close()
    was = path.read_bytes()
    with pytest.raises(ValueError, match="newer Stepclock"):
        Store(path)
    assert path.read_bytes() == was
    path.unlink()                                   # Windows refuses this while a file is open


def test_a_new_study_has_the_same_layout_as_an_upgraded_one(tmp_path):
    def layout(s):
        rows = s.db.execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL")
        return {n: sorted("".join(q.split("--")[0] for q in sql.splitlines()).replace(" ", "")
                          ) for n, sql in rows}
    new, old = Store(tmp_path / "new.sqlite"), Store(old_study(LAST, tmp_path))
    assert layout(new) == layout(old)
    new.close()
    old.close()


# ---- approvals ----
def test_an_approval_has_a_date_and_stays_readable_after_a_change(work, web):
    work.rate("a_job", RATED, "QA")
    work.store.review(2, note="=new lamp", who="AA")
    assert web.post("/jobs/a_job/approve", json={"who": "RP"}).status_code == 200
    today = f"{date.today().day} {date.today():%B %Y}"
    book, before = work.workbook("a_job"), work.pdf("a_job")
    assert book.worksheets[1]["G3"].value == " =new lamp"
    assert f"RP on {today}" in book.worksheets[0]["A2"].value and before
    work.store.correct(work.store.edges(1)[1]["id"], 2.5, "BB")
    assert work.store.approved_by("a_job") is None
    ended, given = web.get("/jobs/a_job/approvals").json()
    assert (ended["who"], ended["why"]) == (None, "an edge was corrected")
    assert given["who"] == "RP" and given["day"].startswith(today)
    assert given["numbers"]["standard"] == pytest.approx(5 * 1.12)
    assert given["numbers"]["steps"][0]["mean"] == pytest.approx(2)
    # The sheet of that day is still there, with the times of that day.
    r = web.get(f"/jobs/a_job/approvals/{given['id']}.xlsx")
    assert r.status_code == 200 and given["kept"]
    file = work.approved_file(given, "xlsx")
    assert openpyxl.load_workbook(file).worksheets[1]["D2"].value == 2
    assert web.get(f"/jobs/a_job/approvals/{given['id']}.pdf").content[:4] == b"%PDF"
    assert web.get(f"/jobs/a_job/approvals/{ended['id']}.pdf").status_code == 404


def test_a_blank_approval_is_refused(work, web):
    work.rate("a_job", RATED, "QA")
    r = web.post("/jobs/a_job/approve", json={"who": " "})
    assert r.status_code == 400 and "initials" in r.json()["detail"]
    with pytest.raises(ValueError, match="initials"):
        work.store.approve_job("a_job", "")
    assert work.store.approvals("a_job") == []


def test_the_record_cannot_be_rewritten(work):
    s = work.store
    s.approve_job("a_job", "RP")
    s.review(1, kind="odd", who="AA")
    run = s.open_exam("a_job", [1])
    s.finish_exam(run, {"found": 1})
    for order in ("UPDATE approval SET who = 'XX'", "UPDATE log SET who = 'XX'",
                  "UPDATE run SET scores = '{\"found\": 9}'"):
        with pytest.raises(sqlite3.IntegrityError), s.db:
            s.db.execute(order)


def test_waiting_guesses_are_named_before_an_approval_and_on_the_sheet(work, web):
    work.rate("a_job", RATED, "QA")
    work.store.add_repeat(1, "a_job", Repeat(40, {1: 42, 2: 45}), source="model")
    r = web.post("/jobs/a_job/approve", json={"who": "RP"})
    assert r.status_code == 409 and [q["id"] for q in r.json()["ask"]] == ["waiting"]
    assert work.store.approved_by("a_job") is None
    assert web.post("/jobs/a_job/approve", json={"who": "RP", "sure": ["waiting"]}
                    ).status_code == 200
    facts = {r[0].value: r[1].value for r in work.workbook("a_job")["Method"].iter_rows()}
    assert facts["Found by the program and not checked"].startswith("1 repeat.")


# ---- decisions about repeats ----
def test_the_record_says_who_accepted_a_repeat_and_when(work, web):
    n = work.store.add_repeat(1, "a_job", Repeat(40, {1: 42, 2: 45}), source="model")
    assert web.patch(f"/repeats/{n}", json={"approved": True}).status_code == 422
    assert web.patch(f"/repeats/{n}", json={"approved": True, "who": "BB"}).status_code == 200
    [row] = work.store.notes("repeat", n)
    assert (row["who"], row["old"], row["new"]) == ("BB", {"approved": 0}, {"approved": 1})
    assert iso(row["made"]) == str(date.today()) and row["account"] is not None


def test_a_review_is_written_whole_or_not_at_all(work, monkeypatch):
    s, was = work.store, work.store.repeat_row(1)

    def breaks(*_, **__):
        raise RuntimeError("the power is gone")
    monkeypatch.setattr(s, "note", breaks)
    with pytest.raises(RuntimeError):
        s.review(1, kind="odd", reason="slow", who="AA")
    assert s.repeat_row(1) == was


def test_a_removed_repeat_leaves_every_count_and_can_come_back(work, web):
    s = work.store
    assert web.delete("/repeats/2", params={"who": "BB"}).status_code == 200
    assert [i for i, _ in s.repeats(1, "a_job")] == [1, 3]
    assert work.summary("a_job")["normal"] == 2 and len(s.edges(2)) == 3
    assert s.notes("repeat", 2)[0]["who"] == "BB"
    s.add_repeat(1, "a_job", Repeat(10, {1: 11, 2: 14}), who="AA")
    r = web.post("/repeats/2/restore", json={"who": "BB"})
    assert r.status_code == 400 and "labelled already" in r.json()["detail"]
    s.remove_repeat(4, "BB")
    assert web.post("/repeats/2/restore", json={"who": "BB"}).status_code == 200
    assert [i for i, _ in s.repeats(1, "a_job")] == [1, 2, 3]


def test_labels_of_an_opened_exam_stay_as_the_exam_saw_them(work):
    s = work.store
    n = s.add_repeat(2, "a_job", Repeat(5, {1: 7, 2: 9}), split="exam", who="AA")
    s.finish_exam(s.open_exam("a_job"), {"found": 1})
    for change in (lambda: s.correct(s.edges(n)[1]["id"], 7.5, "AA"),
                   lambda: s.review(n, kind="odd", who="AA"), lambda: s.remove_repeat(n)):
        with pytest.raises(ValueError, match="opened exam"):
            change()
    s.review(n, note="the lamp was off", who="AA")          # a remark changes no time
    s.retire_exam("a_job")
    s.correct(s.edges(n)[1]["id"], 7.5, "AA")


def test_a_missing_step_is_added_without_a_new_repeat(work, web):
    s = work.store
    s.save_job(parse(SHEET | {"job": "b_job"}))
    n = s.add_repeat(2, "b_job", Repeat(5, {2: 9}, "unfinished"), source="model")
    url = f"/repeats/{n}/edges"
    assert web.post(url, json={"step": 1, "seconds": 9.5, "who": "AA"}).status_code == 400
    assert web.post(url, json={"step": 2, "seconds": 8, "who": "AA"}).status_code == 400
    assert web.post(url, json={"step": 1, "seconds": 7, "who": "AA"}).status_code == 200
    assert s.repeats(2, "b_job")[0][1].ends == {1: 7, 2: 9}
    s.review(n, kind="normal", approved=1, who="AA")


def test_two_halves_become_one_guess(work, web):
    s = work.store
    a = s.add_repeat(2, "a_job", Repeat(5, {1: 7}, "unfinished"), source="model")
    s.add_repeat(2, "a_job", Repeat(7, {2: 9}, "unfinished"), source="model")
    [new] = web.post(f"/repeats/{a}/join", json={"who": "AA"}).json()["proposals"]
    [(id_, r)] = s.repeats(2, "a_job")
    assert id_ == new and (r.start, r.ends, r.kind) == (5, {1: 7, 2: 9}, "normal")
    assert web.post(f"/repeats/{new}/join", json={"who": "AA"}).status_code == 400


# ---- jobs ----
def test_better_words_keep_the_labels(work, web):
    s = work.store
    s.approve_job("a_job", "RP")
    better = SHEET | {"steps": [SHEET["steps"][0] | {"name": "Take the part"}, SHEET["steps"][1]]}
    assert web.patch("/jobs/a_job", params={"who": "BB"}, json=better).status_code == 200
    assert s.job("a_job").names[1] == "Take the part" and len(s.repeats(1, "a_job")) == 3
    assert s.approved_by("a_job") is None
    assert s.notes("words", "a_job")[0]["old"]["steps"][0]["name"] == "A"
    fewer = SHEET | {"steps": SHEET["steps"][:1]}
    assert web.patch("/jobs/a_job", params={"who": "BB"}, json=fewer).status_code == 400


def test_only_the_next_version_is_accepted(work):
    s = work.store
    s.save_job(parse(SHEET))                                    # the same again does no harm
    for n in (3, 99):
        with pytest.raises(ValueError, match="next one is 2"):
            s.save_job(parse(SHEET | {"version": n}))
    s.save_job(parse(SHEET | {"version": 2}))
    with pytest.raises(ValueError, match="next one is 3"):
        s.save_job(parse(SHEET))


def test_a_job_leaves_the_list_and_keeps_its_labels(work, web):
    assert web.delete("/jobs/a_job", params={"who": "BB"}).status_code == 200
    assert web.get("/jobs").json() == [] and work.store.jobs(hidden=True) == ["a_job"]
    assert len(work.store.repeats(1, "a_job")) == 3
    work.store.hide_job("a_job", "BB", hidden=False)
    assert len(web.get("/jobs").json()) == 1


# ---- videos and people ----
def test_what_was_typed_about_a_video_can_be_corrected(work, web):
    r = web.patch("/videos/1", json={"who": "BB", "consent": "C-002", "worker": "W09"})
    assert r.status_code == 200 and (r.json()["consent"], r.json()["worker"]) == ("C-002", "W09")
    assert [(n["old"], n["new"]) for n in work.store.notes("video", 1)] == [
        ({"consent": "C-001"}, {"consent": "C-002"}), ({"worker": "W1"}, {"worker": "W09"})]
    assert web.patch("/videos/1", json={"who": "BB", "consent": " "}).status_code == 400


@pytest.mark.parametrize("change", [{"worker": " "}, {"factory": ""}, {"consent": ""}])
def test_an_empty_code_is_refused(work, change):
    given = {"path": "x", "sha256": "9", "fps": 30, "seconds": 5, "camera": "fixed",
             "factory": "F1", "worker": "W1", "consent": "C-1"}
    with pytest.raises(ValueError, match="needs a co"):
        work.store.add_video(**given | change)


def test_one_worker_written_in_three_ways_is_one_worker(work):
    for n, name in enumerate(("w1", " W1 ", "W1"), 3):
        work.store.add_video(path=f"{n}", sha256=str(n), fps=30, seconds=50, camera="fixed",
                             factory="f1", worker=name, consent="C-001")
        work.store.add_repeat(n, "a_job", Repeat(1, {1: 3, 2: 6}), who="AA")
    assert {v["worker"] for v in work.store.videos()} == {"W1", "W2"}
    assert work.summary("a_job")["people"] == 1


def test_a_deletion_date_has_to_lie_ahead(work):
    with pytest.raises(ValueError, match="passed already"):
        work.store.change_video(1, "BB", delete_after="1999-01-01")
    later = (date.today() + timedelta(days=9)).isoformat()
    assert work.store.change_video(1, "BB", delete_after=later)["delete_after"] == later


def test_the_page_names_the_videos_that_have_to_go_soon(work, web):
    assert web.get("/study").json()["delete"] == []
    soon = (date.today() + timedelta(days=3)).isoformat()
    work.store.change_video(2, "BB", delete_after=soon)
    assert [(r["video"], r["days"]) for r in web.get("/study").json()["delete"]] == [(2, 3)]
    assert web.put("/study/keep_days", json={"value": 5, "who": "BB"}).status_code == 200
    assert [r["days"] for r in web.get("/study").json()["delete"]] == [3, 5]
    assert web.put("/study/keep_days", json={"value": 0, "who": "BB"}).status_code == 400
    assert work.store.notes("setting", "keep_days")[0]["who"] == "BB"


def test_one_video_goes_and_the_other_of_the_same_person_stays(work, web):
    s = work.store
    work.rate("a_job", RATED, "QA")
    work.approve("a_job", "RP")
    s.review(1, note="a remark", who="AA")
    assert web.delete("/videos/1", params={"who": "BB", "number": 2}).status_code == 400
    r = web.delete("/videos/1", params={"who": "BB", "number": 1})
    assert r.status_code == 200 and r.json()["videos"] == 1
    assert [v["id"] for v in s.videos()] == [2] and not (work.raw / "1.mp4").exists()
    assert (work.raw / "2.mp4").exists() and not list(work.approved.glob("*"))
    assert s.db.execute("SELECT count(*) FROM edge").fetchone()[0] == 0
    # One line stays: when, how much, by whom. Nothing about what the video showed.
    [gone] = s.notes("deleted")
    assert (gone["item"], gone["who"], gone["new"]["videos"]) == ("C-001", "BB", 1)
    assert s.notes("repeat") == [] and s.notes("video") == []
    assert s.add_video(path="n", sha256="n", fps=30, seconds=9, camera="fixed", factory="F",
                       worker="W3", consent="C-9") == 3, "a number is never used twice"


def test_what_the_window_kept_of_a_video_goes_too(work):
    kept = work.root / "window" / "EBWebView" / "Default" / "Cache" / "f_000001"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"part of a video")
    work.store.forget("C-001", work.files_of, "BB")
    assert not kept.exists()


def test_a_worker_can_read_everything_that_is_stored(work):
    text = work.held("C-001")
    assert "Video 1" in text and "Video 2" in text and "3 repeats of the job a_job" in text
    assert "raw/1.mp4" in text and "holds nothing" in work.held("C-999")


# ---- which videos show a job ----
def test_learning_leaves_videos_of_other_jobs_alone(work):
    s = work.store
    s.save_job(parse(SHEET | {"job": "b_job"}))
    s.add_repeat(2, "b_job", Repeat(5, {1: 7, 2: 9}), who="AA")
    assert {v["id"]: v["yes"] for v in work.shown_in("a_job")} == {1: True, 2: False}
    s.set_shows("a_job", [2])
    assert {v["id"]: v["yes"] for v in work.shown_in("a_job")} == {1: False, 2: True}


# ---- a shift of guesses ----
def test_the_rest_passes_only_after_a_sample_and_the_sheet_says_so(work, web):
    s = work.store
    ids = [s.add_repeat(2, "a_job", Repeat(3 * n, {1: 3 * n + 1, 2: 3 * n + 2}), source="model",
                        asks=1 if n == 28 else None) for n in range(29)]
    url, order = "/videos/2/accept-rest", {"job": "a_job", "who": "BB"}
    r = web.post(url, json=order)
    assert r.status_code == 400 and "check 20 repeats first" in r.json()["detail"]
    s.correct(s.edges(ids[0])[1]["id"], 1.2, "BB")
    for i in ids[:20]:
        s.review(i, approved=1, who="BB")
    r = web.post(url, json=order)
    assert r.status_code == 409 and "20, and 1 of them" in r.json()["detail"]
    assert web.post(url, json=order | {"sure": ["unseen"]}).json() == {"accepted": 8, "left": 1}
    facts = {r[0].value: r[1].value for r in work.workbook("a_job")["Method"].iter_rows()}
    assert "8 repeats of video 2 that nobody looked at" in facts["Accepted after a sample"]
    r = web.post(url, json=order)
    assert r.status_code == 400 and "nothing is left" in r.json()["detail"]


def test_downloads_are_listed_and_the_study_file_is_checked(work, web):
    assert web.get("/jobs/a_job/sheet.pdf").status_code == 200
    assert web.get("/jobs/a_job/sheet.xlsx").status_code == 200
    assert [n["new"]["file"] for n in work.store.notes("export", "a_job")] == [
        f"a_job_v1_draft_{date.today()}.pdf", f"a_job_v1_draft_{date.today()}.xlsx"]
    row = next(r for r in work.computer() if r[0] == "study file")
    assert row[1:] == (True, "whole")
