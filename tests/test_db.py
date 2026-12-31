import sqlite3

import pytest

from stepclock.app.db import Store
from stepclock.repeats import Repeat
from stepclock.sheet import parse

SHEET = {"job": "a_job", "version": 1, "repeat_starts": "touch",
         "steps": [{"id": 1, "name": "A", "ends": "x"}, {"id": 2, "name": "B", "ends": "y"}]}


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    s.save_job(parse(SHEET))
    s.video_id = s.add_video(path=str(tmp_path / "v.mp4"), sha256="f" * 64, fps=30, seconds=90,
                          camera="fixed", factory="f1", worker="w1", consent="C-001")
    return s


def test_a_video_without_a_consent_number_is_refused(store):
    with pytest.raises(ValueError, match="consent"):
        store.add_video(path="x", sha256="0" * 64, fps=30, seconds=1, camera="fixed",
                        factory="f1", worker="w1", consent=" ")


def test_the_same_file_is_not_added_twice(store):
    with pytest.raises(ValueError, match="already"):
        store.add_video(path="other name", sha256="f" * 64, fps=30, seconds=60, camera="fixed",
                        factory="f1", worker="w1", consent="C-001")


def test_labels_come_back_as_they_went_in(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5, 2: 6}), split="learn", who="me")
    [(id_, r)] = store.repeats(store.video_id, "a_job", split="learn")
    assert (r.start, r.ends, r.kind) == (1, {1: 3.5, 2: 6}, "normal")


def test_a_correction_is_a_new_row_and_the_old_value_stays(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5, 2: 6}), split="learn", who="me")
    edge = store.edges(1)[1]
    store.correct(edge["id"], seconds=3.9, who="me")
    assert store.repeats(store.video_id, "a_job")[0][1].ends[1] == 3.9
    assert [h["seconds"] for h in store.history(repeat=1, step=1)] == [3.5, 3.9]


def test_the_database_itself_refuses_to_change_an_edge(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5, 2: 6}), split="learn", who="me")
    with pytest.raises(sqlite3.IntegrityError, match="correction"), store.db:
        store.db.execute("UPDATE edge SET seconds = 9")


def test_a_correction_may_not_turn_time_around(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5, 2: 6}), split="learn", who="me")
    with pytest.raises(ValueError, match="between"):
        store.correct(store.edges(1)[1]["id"], seconds=7, who="me")


def test_a_changed_sheet_needs_a_new_version(store):
    changed = SHEET | {"repeat_starts": "something else"}
    with pytest.raises(ValueError, match="version"):
        store.save_job(parse(changed))
    store.save_job(parse(changed | {"version": 2}))
    assert store.job("a_job").version == 2


def test_labels_of_two_versions_never_mix(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5, 2: 6}), split="learn", who="me")
    store.save_job(parse(SHEET | {"version": 2}))
    assert store.repeats(store.video_id, "a_job") == []


def test_exam_labels_made_after_a_model_ran_are_marked(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 2, 2: 3}), split="exam", who="me")
    store.add_run("a_job", "model", scores={}, labels=[])
    store.add_repeat(store.video_id, "a_job", Repeat(3, {1: 4, 2: 5}), split="exam", who="me")
    assert store.exam_seen_by_a_model("a_job") == [2]


def test_the_exam_opens_once(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 2, 2: 3}), split="exam", who="me")
    store.finish_exam(store.open_exam("a_job"), {"found": 1})
    with pytest.raises(ValueError, match="once"):
        store.open_exam("a_job")
    store.add_repeat(store.video_id, "a_job", Repeat(3, {1: 4, 2: 5}), split="exam", who="me")
    with pytest.raises(ValueError, match="new"):
        store.open_exam("a_job")


def test_deleting_a_consent_removes_the_files_and_every_row(store, tmp_path):
    for name in ("v.mp4", "v.proxy.mp4"):
        (tmp_path / name).write_text("video")
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5, 2: 6}), split="learn", who="me")
    gone = store.forget("C-001", files=lambda v: [tmp_path / "v.mp4", tmp_path / "v.proxy.mp4"])
    assert gone == {"videos": 1, "files": 2}
    assert not list(tmp_path.glob("v*"))
    for table in ("video", "repeat", "edge"):
        assert store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_a_second_labelling_gives_the_noise_floor(store):
    a, b = Repeat(1, {1: 3.5, 2: 6}), Repeat(1.1, {1: 3.3, 2: 6})
    store.add_repeat(store.video_id, "a_job", a, split="exam", who="me")
    store.add_repeat(store.video_id, "a_job", b, split="exam", who="me", round=2)
    assert len(store.repeats(store.video_id, "a_job", split="exam")) == 1
    assert store.noise_floor("a_job") == pytest.approx(.1)


def test_a_new_model_does_not_wipe_out_what_a_person_corrected(store):
    for start in (1, 11):
        store.add_repeat(store.video_id, "a_job", Repeat(start, {1: start + 2, 2: start + 4}),
                         source="model")
    store.correct(store.edges(1)[1]["id"], seconds=3.2, who="me")
    store.clear_guesses(store.video_id, "a_job")
    assert [i for i, _ in store.repeats(store.video_id, "a_job")] == [1]


def test_an_approval_ends_when_the_labels_change_afterwards(store):
    store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5, 2: 6}), split="learn", who="me")
    changes = [lambda: store.correct(store.edges(1)[1]["id"], seconds=3.9, who="me"),
               lambda: store.review(1, kind="odd"),
               lambda: store.add_repeat(store.video_id, "a_job", Repeat(8, {1: 9, 2: 10})),
               lambda: store.remove_repeat(1)]
    for change in changes:
        store.approve_job("a_job", "A. Engineer")
        assert store.approved_by("a_job") == "A. Engineer"
        change()
        assert store.approved_by("a_job") is None


def test_label_package_leaves_out_private_files_and_signatures(store):
    from stepclock.labels import package
    store.add_repeat(store.video_id, "a_job", Repeat(0, {1: 1, 2: 3}), who="private")
    name = "factory051_worker001_00010"
    v = store.add_video(path=f"raw/private/{name}.blurred.mp4", sha256="abc", fps=30, seconds=10,
                        camera="head", factory="f", worker="private", consent="Egocentric-10K")
    for n in (1, 2):
        store.add_repeat(v, "a_job", Repeat(1, {1: 2, 2: 4}), who="private", round=n)
    result = package(store, "a_job", "Egocentric-10K")
    assert list(result["clips"]) == [name + ".mp4"]
    assert [r["round"] for r in result["clips"][name + ".mp4"]] == [1, 2]
    assert "private" not in str(result)
    with pytest.raises(ValueError, match="public"):
        package(store, "a_job", "C-001")


def test_retention_uses_earlier_deadline_and_forgetting_reopens_sheet(store):
    from datetime import date, timedelta
    store.add_repeat(store.video_id, "a_job", Repeat(0, {1: 2, 2: 4}))
    store.approve_job("a_job", "QA")
    store.add_video(path="x", sha256="other", fps=30, seconds=1, camera="fixed",
                    factory="f", worker="w", consent="C-002",
                    delete_after=(date.today() + timedelta(days=2)).isoformat())
    assert store.retention()[0]["status"] == "scheduled"
    assert store.retention(today=date.today() + timedelta(days=2))[0]["status"] == "due"
    store.forget("C-001")
    assert store.approved_by("a_job") is None
    with pytest.raises(ValueError, match="date"):
        store.add_video(path="y", sha256="test", fps=30, seconds=1, camera="fixed",
                        factory="f", worker="w", consent="C-003", delete_after="2020-02-31")


def test_pilot_compares_matching_start_to_start_cycles(store, tmp_path):
    from stepclock.pilot import compare_watch
    for n in range(41):
        store.add_repeat(store.video_id, "a_job", Repeat(2 * n, {1: 2 * n + .8, 2: 2 * n + 1.8}))
    path = tmp_path / "watch.csv"
    path.write_text("repeat,seconds\n" + "".join(f"{n},2.04\n" for n in range(1, 41)))
    with pytest.raises(ValueError, match="approve"):
        compare_watch(store, "a_job", store.video_id, path)
    store.approve_job("a_job", "QA")
    results = compare_watch(store, "a_job", store.video_id, path)
    assert results["bias_s"] == pytest.approx(-.04)
    assert results["pilot_target_met"]
    path.write_text("repeat,seconds\n" + "".join(f"{n},2.04\n" for n in range(1, 21)))
    few = compare_watch(store, "a_job", store.video_id, path)
    assert few["proven_within_5_pct"] and not few["pilot_target_met"]       # 20 pairs are too few
    path.write_text("repeat,seconds\n1,2\n1,2\n")
    with pytest.raises(ValueError, match="duplicated"):
        compare_watch(store, "a_job", store.video_id, path)
    path.write_text("repeat,seconds\n41,2\n")
    with pytest.raises(ValueError, match="following"):
        compare_watch(store, "a_job", store.video_id, path)


def test_split_is_atomic_and_retains_the_original_model_edges(store):
    original = store.add_repeat(store.video_id, "a_job", Repeat(0, {1: 4, 2: 10}), source="model")
    with pytest.raises(ValueError, match="inside"):
        store.revise_guess(original, "QA", 12)
    assert len(store.repeats(None, "a_job")) == 1
    first, second = store.revise_guess(original, "QA", 6)
    store.clear_guesses(store.video_id, "a_job")
    assert store.repeats(None, "a_job", approved=1) == []
    assert store.repeats(None, "a_job", source="person") == []
    [(i, left), (j, right)] = store.repeats(None, "a_job")
    assert (i, j) == (first, second)
    assert left.end == right.start == 6 and right.end == 10
    assert left.ends[1] == pytest.approx(2.4)
    assert store.edges(original)[1]["seconds"] == 4
    assert store.edges(second)[0]["who"] == "QA"
    with pytest.raises(ValueError, match="pending"):
        store.revise_guess(original, "QA", 2)
    store.review(first, approved=1)
    with pytest.raises(ValueError, match="pending"):
        store.revise_guess(first, "QA")
    store.revise_guess(second, "QA")
    assert [i for i, _ in store.repeats(None, "a_job")] == [first]


def test_labels_of_an_opened_exam_cannot_be_deleted(store):
    """Otherwise a bad result could be made to look like one without its evidence."""
    ids = [store.add_repeat(store.video_id, "a_job", Repeat(t, {1: t + 3, 2: t + 6}), split="exam",
                            who="me") for t in (1, 10)]
    store.remove_repeat(ids.pop())                  # before the exam a slip may go
    store.open_exam("a_job")
    with pytest.raises(ValueError, match="opened exam"):
        store.remove_repeat(ids[0])
    assert store.repeats(store.video_id, "a_job", split="exam")


def test_the_second_labelling_of_an_opened_exam_stays_too(store):
    first, second = (store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3, 2: 6}), who="me",
                                      split="exam", round=n) for n in (1, 2))
    store.open_exam("a_job")
    with store.lock, store.db:      # the exam came a moment later
        store.db.execute("UPDATE run SET made = '9999'")
    with pytest.raises(ValueError, match="opened exam"):
        store.remove_repeat(second)


def test_an_odd_repeat_with_missing_steps_never_becomes_a_normal_one(store):
    odd = store.add_repeat(store.video_id, "a_job", Repeat(1, {1: 3.5}, "odd"), who="me")
    with pytest.raises(ValueError, match="every step"):
        store.review(odd, kind="normal")
    whole = store.add_repeat(store.video_id, "a_job", Repeat(5, {1: 6, 2: 7}, "odd"), who="me")
    store.review(whole, kind="normal")
    assert {r.kind for _, r in store.repeats(None, "a_job")} == {"odd", "normal"}


def test_a_shift_of_repeats_is_read_with_few_questions(store):
    """2,000 repeats took 44 seconds to add up, because each one asked the database again."""
    long = store.add_video(path="b", sha256="e" * 64, fps=30, seconds=40000, camera="fixed",
                           factory="f1", worker="w1", consent="C-001")
    with store.db:
        for n in range(2000):
            store.db.execute("INSERT INTO repeat (id, video, job, version, kind, split, round, "
                             "source, approved, made) VALUES (?, ?, 'a_job', 1, 'normal', 'work', "
                             "1, 'person', 1, '2026')", (n + 1, long))
            store.db.executemany(
                "INSERT INTO edge (repeat, step, seconds, source, made) VALUES (?, ?, ?, 'person', "
                "'2026')", [(n + 1, k, 15. * n + 5 * k) for k in range(3)])
    asked = []
    store.db.set_trace_callback(asked.append)
    found = store.repeats(None, "a_job")
    assert len(found) == 2000 and found[-1][1].ends == {1: 29990., 2: 29995.}
    assert len(asked) < 10
    store.db.set_trace_callback(None)
    plan = " ".join(r["detail"] for r in store._all(
        "EXPLAIN QUERY PLAN SELECT * FROM edge WHERE repeat = 5"))
    assert "edge_of_repeat" in plan
