"""What the face detector misses, a person covers by hand. No label and no time may move."""
import av
import numpy as np
import pytest

from stepclock import cli
from stepclock.app import again
from stepclock.app.work import Work
from stepclock.ingest import blur
from stepclock.ingest.probe import frame_times
from stepclock.repeats import Repeat
from stepclock.sheet import parse

ABOUT = {"camera": "fixed", "factory": "f", "worker": "w", "consent": "C-001"}
SHEET = parse({"job": "a_job", "version": 1, "repeat_starts": "touch",
               "steps": [{"id": 1, "name": "A", "ends": "x"}, {"id": 2, "name": "B", "ends": "y"}]})


@pytest.fixture
def study(tmp_path, changing_rate, monkeypatch):
    """One labelled video in which the detector never finds a face."""
    monkeypatch.setattr(blur, "detector", lambda model: lambda image: np.empty((0, 4)))
    work = Work(tmp_path, encoder="tiny")
    blur.blur_video(changing_rate, work.raw / "a.blurred.mp4", None)
    v = work.add("raw/a.blurred.mp4", **ABOUT)
    work.make_features(v)
    work.store.save_job(SHEET)
    work.store.add_repeat(v, "a_job", Repeat(.5, {1: 1.5, 2: 3}), split="learn", who="me")
    return work, v


def detail(path):
    """[(second, detail in the left half, detail in the right half)] of every picture."""
    out = []
    with av.open(str(path)) as f:
        for p in f.decode(video=0):
            x = p.to_ndarray(format="gray").astype(float)
            half = x.shape[1] // 2
            left, right = (np.abs(np.diff(s, axis=1)).mean() for s in (x[:, :half], x[:, half:]))
            out.append((float(p.pts * p.time_base), left, right))
    return out


def test_only_the_named_seconds_and_area_are_covered(study):
    work, _ = study
    file = work.raw / "a.blurred.mp4"
    before = detail(file)
    again.blur_again(work, file, [(1., 2., (0, 0, .5, 1))])
    after = detail(file)
    assert len(before) == len(after)
    covered = [i for i, (t, *_) in enumerate(after) if 1 <= t <= 2]
    assert covered and len(covered) < len(after)
    for i, (old, new) in enumerate(zip(before, after)):
        if i in covered:
            assert new[1] < .4 * old[1]
        else:
            assert new[1] == pytest.approx(old[1], rel=.25)
        assert new[2] == pytest.approx(old[2], rel=.25)


def test_labels_and_times_stay_and_everything_made_from_the_old_pictures_is_new(study):
    work, v = study
    file = work.raw / "a.blurred.mp4"
    times, labels = frame_times(file), work.store.repeats(v, "a_job")
    features = np.load(work.feature_file(v))
    again.blur_again(work, file, [(0, 3, (0, 0, 1, 1))])
    assert frame_times(file) == pytest.approx(times, abs=.002)
    assert work.store.repeats(v, "a_job") == labels
    assert max(left for t, left, _ in detail(work.proxy_file(v)) if t < 3) < 3
    assert not np.array_equal(features, np.load(work.feature_file(v)))


def test_a_newer_blur_keeps_what_a_person_covered(study, monkeypatch):
    work, _ = study
    file = work.raw / "a.blurred.mp4"
    again.blur_again(work, file, [(0, 3, (0, 0, 1, 1))])
    monkeypatch.setattr(blur, "VERSION", blur.VERSION + 1)
    again.blur_again(work, file)
    assert max(left for t, left, _ in detail(file) if t < 3) < 3


@pytest.mark.parametrize("area", [(2, 1, (0, 0, 1, 1)), (-1, 1, (0, 0, 1, 1)),
                                  (1, 999, (0, 0, 1, 1)), (1, 2, (.5, 0, .6, 1)),
                                  (1, 2, (0, 0, 0, 1)),
                                  (float("nan"), 2, (0, 0, 1, 1))])
def test_an_area_that_covers_nothing_or_lies_outside_is_refused(study, area):
    """A typing error must not look like a covered face."""
    work, _ = study
    file = work.raw / "a.blurred.mp4"
    before = file.read_bytes()
    with pytest.raises(ValueError, match="cover"):
        again.blur_again(work, file, [area])
    assert file.read_bytes() == before


def test_the_command(study, capsys):
    work, _ = study
    file, base = work.raw / "a.blurred.mp4", ["cover", "a.blurred.mp4", "--data", str(work.root),
                                              "--encoder", "tiny", "--from", "1", "--to", "2"]
    before = file.read_bytes()
    assert cli.main([*base, "--area", "0,0,50"]) == 2 and "four numbers" in capsys.readouterr().err
    assert cli.main([*base, "--area", "0,0,30,100"]) == 0
    said = capsys.readouterr().out
    assert "--go" in said and file.read_bytes() == before      # it says first what it would do
    assert cli.main([*base, "--area", "0,0,30,100", "--go"]) == 0
    assert "Watch" in capsys.readouterr().out and file.read_bytes() != before
    assert cli.main([*base[:1], "../x.mp4", *base[2:], "--go"]) == 2
