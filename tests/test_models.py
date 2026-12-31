"""How the program learns, keeps and shows what it learned."""
import json

import numpy as np
import pytest
import torch

from stepclock import HZ
from stepclock.app.work import LENGTH, Work
from stepclock.repeats import PAUSE, Repeat, row, to_path
from stepclock.sheet import parse
from stepclock.steps import dtw
from stepclock.steps.dtw import Warp
from stepclock.steps.model import LAYERS, SIZES, StepModel, layers_for, reach
from stepclock.steps.period import period
from stepclock.steps.skips import better_margin, doubtful

DONE = "it is done"
SHEET = {"job": "box", "version": 1, "repeat_starts": "a hand", "steps": [
    {"id": 1, "name": "take", "ends": DONE}, {"id": 2, "name": "fold", "ends": DONE},
    {"id": 3, "name": "close", "ends": DONE}]}


def film(plan, seed=0, noise=.3, width=8):
    """Features for [(what, seconds)]: each `what` looks different."""
    rng = np.random.default_rng(seed)
    looks = np.random.default_rng(99).normal(size=(12, width))
    rows, at, moments = [], 0., []
    for what, long in plan:
        moments.append((what, at, at + long))
        at += long
    y = np.zeros(row(at), int)
    for what, a, b in moments:
        y[row(a):row(b)] = what
    rows = looks[y] + noise * rng.normal(size=(len(y), width))
    return rows.astype(np.float32), moments


def repeats_of(plan):
    """0 is a rest, 9 a pause inside a repeat."""
    x, moments = film(plan)
    out = []
    for what, a, b in moments:
        if what == 1:
            out.append(Repeat(a, {}))
        if what == 9:
            out[-1].pauses += ((a, b),)
        elif what:
            out[-1].ends[what] = b
    return x, out


def study(tmp_path, x, repeats, sheet=SHEET, split="learn"):
    work = Work(tmp_path, encoder="tiny")
    work.store.save_job(parse(sheet))
    v = work.store.add_video(path="raw/a.mp4", sha256="1" * 64, fps=30, seconds=len(x) / HZ,
                             camera="fixed", factory="f", worker="w", consent="c", facts={})
    np.save(work.feature_file(v), x)
    ids = [work.store.add_repeat(v, sheet["job"], r, split=split, who="me") for r in repeats]
    return work, v, ids


USUAL = [(1, 2.), (2, 3.), (3, 2.)]


# ---- pauses inside a repeat ----
def test_a_pause_that_a_person_marked_is_learned_and_found_again():
    stop = [(1, 2.), (2, 1.5), (9, 3.), (2, 1.5), (3, 2.)]
    x, truth = repeats_of((USUAL + stop) * 6)
    learn = truth[:8]
    path = to_path(learn, len(x), PAUSE)
    assert (path == PAUSE).sum() == pytest.approx(4 * 3 * HZ, abs=6)
    model = StepModel.train([(x, path)], 3, rounds=60)
    assert model.pauses
    found = model.repeats(x)
    assert len(found) == 12
    for r, t in zip(found[8:], truth[8:]):
        assert len(r.pauses) == len(t.pauses)
        assert r.step_times() == pytest.approx(t.step_times(), abs=.5)      # 3 s wrong without it


def test_a_model_that_knows_pauses_is_the_same_after_loading(tmp_path):
    x, truth = repeats_of((USUAL + [(1, 2.), (2, 1.5), (9, 3.), (2, 1.5), (3, 2.)]) * 3)
    model = StepModel.train([(x, to_path(truth, len(x), PAUSE))], 3, rounds=20)
    model.save(tmp_path / "m.pt", ["c"])
    again = StepModel.load(tmp_path / "m.pt")
    assert again.pauses and [r.ends for r in again.repeats(x)] == [r.ends for r in model.repeats(x)]


def test_without_marked_pauses_there_is_no_class_for_them():
    x, truth = repeats_of(USUAL * 5)
    model = StepModel.train([(x, to_path(truth, len(x), PAUSE))], 3, rounds=2)
    assert not model.pauses and len(model.trans) == 4


def test_the_database_keeps_the_pause_that_the_program_found(tmp_path):
    work, v, _ = study(tmp_path, np.zeros((400, 4)), [])
    r = Repeat(1, {1: 3, 2: 9, 3: 11}, pauses=((4., 6.),))
    work.store.add_repeat(v, "box", r, source="model")
    assert work.store.repeats(v, "box")[0][1].pauses == ((4., 6.),)


# ---- several networks, and how long a repeat is ----
def test_the_networks_disagree_and_the_doubt_says_so():
    x, truth = repeats_of(USUAL * 8)
    path = to_path(truth[:4], len(x))
    one, three = (StepModel.train([(x + 0, path)], 3, rounds=15, tries=n) for n in (1, 3))
    assert len(three.nets) == 3 and len(one.nets) == 1
    # The same mean of the chances, but the second one also knows how far its networks are apart.
    alone = three._decode(three.logp(x))
    both = three.repeats(x)
    assert all(b.doubt[k] >= a.doubt[k] for a, b in zip(alone, both) for k in a.doubt)
    assert any(b.doubt[k] > a.doubt[k] for a, b in zip(alone, both) for k in a.doubt)


def test_a_long_repeat_gets_a_model_that_can_see_all_of_it():
    assert layers_for(12) == LAYERS
    for seconds in (100, 300, 900):
        assert reach(layers_for(seconds)) / HZ >= seconds
    x, truth = repeats_of([(1, 40.), (2, 60.), (3, 40.)] * 4)
    model = StepModel.train([(x, to_path(truth, len(x)))], 3, rounds=1)
    assert model.nets[0].layers == layers_for(140) > LAYERS


def test_the_repeats_for_tuning_choose_the_size():
    x, truth = repeats_of(USUAL * 8)
    learn, tune = to_path(truth[:5], len(x)), to_path(truth[5:], len(x))
    model = StepModel.train([(x, learn)], 3, tune=[(x, tune)], rounds=20, sizes=SIZES)
    assert model.nets[0].width in {w for w, _ in SIZES}


def test_an_edge_lies_between_two_rows():
    """Rows are 0.13 s apart. The found moments are not tied to them."""
    x, truth = repeats_of([(1, 2.03), (2, 3.07), (3, 1.96)] * 8)
    model = StepModel.train([(x, to_path(truth, len(x)))], 3, rounds=40)
    at = np.array([t * HZ for r in model.repeats(x) for t in r.ends.values()])
    assert np.mean(np.abs(at - at.round()) > .02) > .3


# ---- matching ----
def test_matching_gives_a_doubt_for_each_edge():
    x, truth = repeats_of(USUAL * 8)
    found = Warp.train([(x, truth[:4])]).repeats(x)
    assert found and all(set(r.doubt) == {0, 1, 2, 3} for r in found)
    assert all(d >= 0 for r in found for d in r.doubt.values())


def test_matching_leaves_out_an_optional_step_that_was_not_done():
    short = [(1, 2.), (3, 2.)]
    x, truth = repeats_of((USUAL + short) * 6)
    model = Warp.train([(x, truth[:4])], required={1, 3})
    found = model.repeats(x)
    assert [2 in r.ends for r in found] == [2 in r.ends for r in truth]
    # When every example has the step, nobody told the program that it can be missing.
    always = Warp.train([(x, truth[:1])], required={1, 3})
    assert always.repeats(x)


def test_matching_names_what_is_much_longer_than_usual():
    slow = [(1, 5.), (2, 9.), (3, 5.)]
    x, truth = repeats_of(USUAL * 5 + slow + USUAL * 3)
    model = Warp.train([(x, truth[:4])])
    lost = truth[5]
    assert any(r.start < lost.end and r.end > lost.start for r in model.possible(x))


def test_matching_asks_only_some_examples_when_there_are_many(monkeypatch):
    x, truth = repeats_of(USUAL * 40)
    calls, real = [], dtw._distances
    monkeypatch.setattr(dtw, "_distances", lambda *a, **k: calls.append(1) or real(*a, **k))
    Warp.train([(x, truth)])
    assert len(calls) <= 20 * 20


def test_a_model_of_matching_is_the_same_after_loading(tmp_path):
    x, truth = repeats_of(USUAL * 6)
    model = Warp.train([(x, truth[:4])])
    model.save(tmp_path / "m.npz", ["c"])
    again = Warp.load(tmp_path / "m.npz")
    assert again.trained_on == ["c"]
    assert [r.ends for r in again.repeats(x)] == [r.ends for r in model.repeats(x)]


# ---- a skipped step ----
def scores(order, long=12):
    return np.eye(4)[np.repeat(order, long)] * 9.


@pytest.mark.parametrize(("seen", "lost"), [((0, 2, 3), 1), ((1, 3), 2), ((1, 2, 0), 3)])
def test_a_step_that_was_skipped_is_noticed_also_at_the_ends(seen, lost):
    from stepclock.steps.decode import transitions
    trans = transitions([np.repeat([1, 2, 3, 0], 12)], 4)
    logp = scores(seen)
    long = len(logp) / HZ
    r = Repeat(0, {1: long / 4, 2: long / 2, 3: long})
    assert doubtful(logp, trans, r, {1, 2, 3})[0] == lost
    assert doubtful(scores((1, 2, 3)), trans, r, {1, 2, 3}) is None


def test_answers_move_the_number_only_when_they_save_questions():
    skipped, wrong = [(9., True)] * 6, [(4., False)] * 20
    margin, left, now = better_margin(skipped + wrong)
    assert 4 <= margin < 9 and left == 0 and now == 20
    assert better_margin((skipped + wrong)[:19]) is None                # too few answers
    assert better_margin([(4., True)] * 20 + [(9., False)] * 2) is None  # it would lose skips


def test_the_answers_of_people_are_collected(tmp_path):
    work, v, _ = study(tmp_path, np.zeros((900, 4)), [])
    ids = [work.store.add_repeat(v, "box", Repeat(t, {1: t + 2, 2: t + 5, 3: t + 7}),
                                 source="model", asks=2, gain=g)
           for t, g in ((0, 4.), (10, 6.), (20, 8.))]
    work.store.review(ids[0], approved=1, who="me")                     # the step was there
    work.store.review(ids[1], approved=1, kind="odd", who="me")         # it was skipped
    assert work.store.skip_answers() == [(4., False), (6., True)]       # nobody answered the third


# ---- the length of a repeat without labels ----
@pytest.mark.parametrize("seconds", [4., 12., 40.])
def test_the_length_of_a_repeat_is_found_from_two_seconds_on(seconds):
    x, _ = film([(1, seconds * .3), (2, seconds * .3), (3, seconds * .4)] * 12, noise=.2)
    assert period(x) == pytest.approx(seconds, rel=.08)


def test_no_length_is_better_than_a_wrong_one():
    rng = np.random.default_rng(1)
    assert period(rng.normal(size=(900, 6))) is None
    drift = np.linspace(0, 5, 900)[:, None] * np.ones(6) + rng.normal(size=(900, 6))
    assert period(drift) is None                    # the light changes, and nothing repeats


# ---- the study ----
def test_the_same_labels_use_the_same_model_again(tmp_path):
    x, truth = repeats_of(USUAL * 8)
    work, v, ids = study(tmp_path, x, truth[:4])
    one = work.learn("box", "step model", 5)
    two = work.learn("box", "step model", 5)
    assert not one["known_model"] and two["known_model"]
    runs = work.store.runs("box")
    assert runs[0]["file"] == runs[1]["file"] and (work.runs / runs[0]["file"]).exists()
    work.store.add_repeat(v, "box", truth[5], split="learn", who="me")
    assert not work.learn("box", "step model", 5)["known_model"]


def test_matching_keeps_its_file_and_a_run_names_it(tmp_path):
    x, truth = repeats_of(USUAL * 8)
    work, *_ = study(tmp_path, x, truth[:4])
    r = work.learn("box", "matching")
    name = work.store.runs("box")[-1]["file"]
    assert name.endswith(".npz") and (work.runs / name).exists() and r["repeats_found"]


def test_a_much_slower_repeat_waits_for_a_person(tmp_path):
    x, truth = repeats_of(USUAL * 5 + [(1, 5.), (2, 9.), (3, 5.)] + USUAL * 3)
    work, v, _ = study(tmp_path, x, truth[:4])
    work.learn("box", "matching")
    assert LENGTH in {row["reason"] for row in work.store.rows(v, "box")}


def test_one_step_is_timed_by_matching_and_the_answer_says_so(tmp_path):
    x, truth = repeats_of([(1, 3.), (0, 1.)] * 8)
    work, *_ = study(tmp_path, x, truth[:4], SHEET | {"steps": SHEET["steps"][:1]})
    r = work.learn("box")
    assert r["one_step"] and r["method"] == "matching"


def test_the_program_counts_the_edges_that_were_moved_since_it_learned(tmp_path):
    x, truth = repeats_of(USUAL * 8)
    work, v, _ = study(tmp_path, x, truth[:4])
    assert work.store.corrected_since("box") == 0
    work.learn("box", "matching")
    edge = next(r for r in work.store.rows(v, "box") if r["source"] == "model")["edges"][1]
    work.store.correct(edge["id"], edge["seconds"] + .3, "me")
    assert work.store.corrected_since("box") == 1


# ---- features ----
def test_features_of_other_weights_never_mix(tmp_path):
    x, truth = repeats_of(USUAL * 8)
    work, one, _ = study(tmp_path, x, truth[:4])
    two = work.store.add_video(path="raw/b.mp4", sha256="2" * 64, fps=30, seconds=len(x) / HZ,
                               camera="fixed", factory="f", worker="w", consent="d", facts={})
    np.save(work.feature_file(two), x)
    def says(video, weights):
        work.feature_file(video).with_suffix(".json").write_text(
            json.dumps({"model": "tiny", "weights": weights, "version": 1}))
    says(one, "a")
    work.learn("box", "matching")                   # a file from before says nothing about itself
    says(two, "b")
    with pytest.raises(ValueError, match="--again"):
        work.learn("box", "matching")
    says(two, "a")
    work.learn("box", "matching")


def test_the_first_repeat_is_found_without_reading_the_whole_shift(tmp_path, monkeypatch):
    x, truth = repeats_of(USUAL * 60)
    work, v, _ = study(tmp_path, x, truth[:3])
    monkeypatch.setattr(work, "x", lambda video: pytest.fail("the whole file was read"))
    assert work.likely(v, "box", truth[2].end - 1) == pytest.approx(truth[3].start, abs=.6)


class Small(torch.nn.Module):
    """A card on which three windows at a time do not fit."""
    def __init__(self, room=2):
        super().__init__()
        self.w, self.room, self.seen = torch.nn.Parameter(torch.zeros(1)), room, []

    def forward(self, x):
        self.seen.append(len(x))
        if len(x) > self.room:
            raise torch.OutOfMemoryError("out of memory")
        b, c, t, h, w = x.shape
        z = torch.nn.functional.adaptive_avg_pool3d(x.float(), (t // 2, 4, 4))
        return z.flatten(2).transpose(1, 2)


@pytest.fixture(scope="module")
def video(ffmpeg_video):
    return ffmpeg_video("wide.mp4", seconds=8)


def test_too_little_memory_halves_the_batch_and_goes_on(video):
    from stepclock.features.extract import features
    few, enough = Small(2), Small(99)
    a, b = (features(net, video, 0, 6., batch=8) for net in (few, enough))
    assert np.array_equal(a, b)
    assert few.fits == 2 and few.seen.count(8) == 1         # it learns the number once
    with pytest.raises(torch.OutOfMemoryError):
        features(Small(0), video, 0, 2., batch=4)


def test_other_views_keep_the_shape_and_the_place(video):
    from stepclock.features.extract import View, features, frames, view_of, width
    assert view_of("vitl") == View() and view_of("vitl+384").size == 384
    assert width("vitl+fit+areas") == 4 * width("vitl") == 4096
    for wrong in ("vitx", "vitl+big", "vitl+fit+fit"):
        with pytest.raises(ValueError, match="no video model"):
            view_of(wrong)
    wide = next(frames(video, view=View(fit=True)))
    assert wide.shape == (256, 256, 3)
    assert np.ptp(wide[2].astype(int)) < 12 < np.ptp(next(frames(video))[2].astype(int))
    rows = features(Small(99), video, 0, 2., view=View(areas=2))
    assert rows.shape[1] == 12 and rows[:, :3].mean() != rows[:, -3:].mean()


def test_the_page_can_say_how_long_the_features_take(tmp_path):
    work, v, _ = study(tmp_path, np.zeros((100, 4)), [])
    work.feature_file(v).unlink()
    work.proxy_file(v).touch()
    assert work.still(v) is None
    work._pace(v, done=60, total=3660, spent=120)
    assert "2.0 hours" in work.still(v)
    work.encoder = "vitl"
    assert "vitb" in work.still(v)


def test_a_chip_from_apple_or_intel_is_used_when_there_is_one(monkeypatch):
    from stepclock.features.bench import device
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: True)
    assert device() == "mps" and device("cpu") == "cpu"
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: False)
    monkeypatch.setattr(torch.xpu, "is_available", lambda: True)
    assert device() == "xpu"
