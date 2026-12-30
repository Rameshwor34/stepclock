import numpy as np
import pytest

from stepclock.app.work import Work
from stepclock.demo import by_hand
from stepclock.repeats import Repeat
from stepclock.sheet import load
from stepclock.synthetic import made_up_features

JOB = "made_up_box"


@pytest.fixture
def study(tmp_path):
    """Two videos with features, 40 true repeats each and no labels yet."""
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(load("configs/jobs/made_up_box.yaml"))
    x, truth = made_up_features(repeats=40, seed=3, noise=.6)
    for i in (1, 2):
        v = work.store.add_video(path=f"{i}.mp4", sha256=str(i), fps=30, seconds=len(x) / 7.5,
                                 camera="fixed", factory="f1", worker="w1", consent="synthetic")
        noise = np.random.default_rng(i).normal(size=x.shape).astype(np.float32)
        np.save(work.feature_file(v), x + .6 * noise)       # not the same footage twice
    return work, truth


def label(work, video, repeats, split, wobble=.02, round=1):
    rng = np.random.default_rng(round)
    for r in repeats:
        work.store.add_repeat(video, JOB, by_hand(r, rng, wobble), split=split, who="me",
                              round=round)


def full(work, truth, wobble=.02, round_two=.02):
    label(work, 1, truth[:10], "learn", wobble)
    label(work, 1, truth[10:15], "tune", wobble)
    label(work, 2, truth[5:25], "exam", wobble)
    # Every other one, so that a large wobble does not push one repeat into the next.
    label(work, 2, truth[5:25:2], "exam", round_two, round=2)


def row(work, name):
    return next(r for r in work.ready(JOB)["rows"] if r["name"] == name)


def test_an_empty_study_says_what_to_do_first(study):
    work, _ = study
    r = work.ready(JOB)
    assert r["ready"] is False
    assert [(x["name"], x["have"], x["need"]) for x in r["rows"][:4]] == [
        ("Learning", 0, 10), ("Tuning", 0, 5), ("Exam", 0, 20), ("Exam, second labelling", 0, 10)]
    assert "learning" in r["next"]


def test_a_full_study_is_ready_and_the_exam_opens(study):
    work, truth = study
    full(work, truth)
    r = work.ready(JOB)
    assert r["ready"] is True, r
    assert work.exam(JOB, rounds=40).startswith("# Exam of")
    assert work.ready(JOB)["opened"] is True and work.ready(JOB)["ready"] is False


def test_an_unready_exam_stays_closed_and_is_not_used_up(study):
    work, truth = study
    label(work, 1, truth[:10], "learn")
    label(work, 1, truth[10:15], "tune")
    label(work, 2, truth[:19], "exam")
    with pytest.raises(ValueError, match="19 of 20"):
        work.exam(JOB, rounds=5)
    assert not work.store.runs(JOB)


def test_odd_repeats_do_not_count(study):
    work, truth = study
    label(work, 1, truth[:9], "learn")
    work.store.add_repeat(1, JOB, Repeat(truth[9].start, truth[9].ends, "odd"), split="learn")
    assert row(work, "Learning")["have"] == 9


def test_labels_that_wobble_too_much_close_the_exam(study):
    work, truth = study
    full(work, truth, wobble=.02, round_two=.6)
    r = row(work, "Your two labellings agree")
    assert not r["ok"] and "end cues" in r["tell"]
    assert not work.ready(JOB)["ready"]


def test_it_says_where_to_label_again_without_giving_the_edges_away(study):
    work, truth = study
    label(work, 2, truth[5:25], "exam")
    [(video, start, end)] = work.ready(JOB)["again"]
    assert video == 2 and start % 5 == end % 5 == 0
    assert start <= truth[5].start and truth[14].end <= end


def test_exam_repeats_between_the_learning_ones_are_refused(study):
    work, truth = study
    full(work, truth)
    label(work, 1, truth[16:17], "exam")
    label(work, 1, truth[18:19], "learn")
    assert not row(work, "Exam comes later in its video")["ok"]


def test_labels_made_after_a_model_ran_are_named(study):
    work, truth = study
    label(work, 1, truth[:10], "learn")
    work.learn(JOB, method="matching")
    label(work, 2, truth[:20], "exam")
    assert not row(work, "Exam labelled before a model timed the clip")["ok"]


def test_missing_features_are_named(study):
    work, truth = study
    full(work, truth)
    work.feature_file(2).unlink()
    assert "video 2" in row(work, "Features are ready")["tell"]


def test_the_command_prints_the_list(study, capsys):
    from stepclock import cli
    work, _ = study
    code = cli.main(["ready", JOB, "--data", str(work.root), "--encoder", "tiny"])
    out = capsys.readouterr().out
    assert code == 1 and "0 of 10" in out and "Next:" in out


def test_a_changed_sheet_starts_a_new_version_with_no_labels(study):
    work, truth = study
    label(work, 1, truth[:3], "learn")
    sheet = work.store.job(JOB).as_dict() | {"version": 2, "repeat_starts": "block moves"}
    from stepclock.sheet import parse
    work.store.save_job(parse(sheet))
    assert work.ready(JOB)["version"] == 2 and row(work, "Learning")["have"] == 0


def test_the_clip_helper_checks_what_it_downloads(tmp_path, monkeypatch):
    import hashlib
    import runpy

    import httpx
    helper = runpy.run_path("scripts/scout_public.py")
    body = b"a video"
    good = hashlib.sha256(body).hexdigest()

    def serve(etag):
        def answer(request):
            if "huggingface" in str(request.url):
                return httpx.Response(302, headers={"location": "https://cdn.example/x",
                                                    "x-linked-etag": f'"{etag}"'})
            return httpx.Response(200, content=body)
        return httpx.Client(transport=httpx.MockTransport(answer), follow_redirects=True)
    assert helper["download"](2, 11, serve(good)) == body
    with pytest.raises(ValueError, match="differs"):
        helper["download"](2, 11, serve("0" * 64))
    with pytest.raises(ValueError, match="differs"):    # clip 10 is pinned in the script itself
        helper["download"](2, 10, serve(good))


def test_one_clip_that_fails_does_not_stop_the_others(tmp_path, monkeypatch, capsys):
    import runpy
    helper = runpy.run_path("scripts/scout_public.py")
    tried = []

    def fetch(worker, clip, folder, web):
        tried.append(clip)
        if clip == 11:
            raise OSError("8 tries brought nothing new")
    monkeypatch.setitem(helper["main"].__globals__, "fetch", fetch)
    assert helper["main"](["2", "--clips", "10", "11", "12", "--data", str(tmp_path)]) == 1
    assert tried == [10, 11, 12]
    said = capsys.readouterr().out
    assert "worker 2, clip 11" in said and "again" in said


def test_a_clip_that_no_model_timed_gives_new_blind_labels(study):
    """One more weekend: new exam repeats must be possible after a first exam or a first Learn."""
    work, truth = study
    label(work, 1, truth[:10], "learn")
    work.learn(JOB, method="matching")
    x = np.load(work.feature_file(1))
    x += np.random.default_rng(3).normal(size=x.shape).astype(np.float32)
    v = work.store.add_video(path="new.mp4", sha256="new", fps=30, seconds=len(x) / 7.5,
                             camera="fixed", factory="f1", worker="w1", consent="synthetic")
    np.save(work.feature_file(v), x)
    label(work, v, truth[:20], "exam")
    assert row(work, "Exam labelled before a model timed the clip")["ok"]
    work.learn(JOB, method="matching")
    label(work, v, truth[20:21], "exam")
    assert not row(work, "Exam labelled before a model timed the clip")["ok"]
