"""What happens to a recording before it is timed: a part, a place, the clock, odd video."""
import subprocess
from fractions import Fraction

import numpy as np
import pytest

from stepclock.ingest import blur, pictures, prepare
from stepclock.ingest.prepare import Plan
from stepclock.ingest.probe import frame_times, probe


def film(path, *more, size="320x180", rate=30, seconds=4, codec=("-c:v", "libx264"), what=None):
    what = what or f"testsrc2=size={size}:rate={rate}:duration={seconds}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", what, *codec, *more,
                    str(path)], check=True, stdin=subprocess.DEVNULL)
    return path


def copied(src, tmp_path, **plan):
    out = tmp_path / "out.mp4"
    out.unlink(missing_ok=True)
    blur.blur_video(src, out, None, plan=Plan(hide=False, **plan))
    return out


def shown(path):
    with pictures.reading(path) as frames:
        return list(frames)


# ---- a face between two pictures ----
def seen(boxes_at, **k):
    """{picture: boxes} through the search of a video of 60 pictures. Returns where faces hide."""
    image = np.zeros((180, 320, 3), np.uint8)
    numbered = []
    for n in range(60):
        one = image.copy()
        one[0, 0, 0] = n
        numbered.append((Fraction(n, 30), one, Fraction(1, 30)))
    found = blur.steady(iter(numbered), lambda im: boxes_at.get(int(im[0, 0, 0]), []))
    return [[tuple(map(float, b)) for b in boxes] for *_, boxes in found]


def test_a_face_that_the_search_loses_for_a_moment_stays_hidden():
    face = (100., 50, 40, 40)
    hidden = seen({n: [face] for n in range(60) if n not in (20, 21, 22)})
    assert all(hidden) and hidden[21] == [face]


def test_a_face_is_hidden_half_a_second_before_and_after_and_not_for_ever():
    face = (100., 50, 40, 40)
    hidden = seen({30: [face]})
    assert [n for n, h in enumerate(hidden) if h] == list(range(15, 46))


def test_a_face_that_moved_hides_the_whole_way_between():
    hidden = seen({20: [(100., 50, 40, 40)], 24: [(180., 50, 40, 40)]})
    x, _, w, _ = hidden[22][0]
    assert x == 100 and x + w == 220


def test_the_old_place_is_free_while_the_face_is_seen_elsewhere():
    """Otherwise the hands behind a moving head would vanish."""
    hidden = seen({n: [(4. * n, 50, 40, 40)] for n in range(60)})
    assert all(len(h) == 1 for h in hidden)


def test_two_faces_are_two(monkeypatch):
    a, b = (20., 50, 30, 30), (250., 50, 30, 30)
    hidden = seen({n: [a, b] if n != 30 else [a] for n in range(60)})
    assert sorted(hidden[30]) == [a, b]


def test_no_picture_is_lost_or_moved_when_memory_is_short(monkeypatch):
    monkeypatch.setattr(blur, "ROOM", 3 * 180 * 320 * 3)
    assert len(seen({5: [(1., 1, 9, 9)]})) == 60


# ---- the part, the place and the clock ----
def test_only_the_wanted_part_is_kept_and_its_clock_begins_at_nothing(tmp_path):
    src = film(tmp_path / "a.mp4")
    out = copied(src, tmp_path, start=1., end=3.)
    times = frame_times(out)
    assert len(times) == 60 and times[0] == 0 and probe(out).seconds == pytest.approx(2, abs=.04)
    first, whole = shown(out)[0][1], shown(src)
    at = min(range(len(whole)), key=lambda n: np.abs(whole[n][1].astype(int) - first).mean())
    assert at == 30


def test_only_the_workplace_is_kept(tmp_path):
    src = film(tmp_path / "a.mp4")
    out = copied(src, tmp_path, area=(.5, 0., .5, 1.))
    assert (probe(out).width, probe(out).height) == (160, 180)
    a, b = shown(out)[10][1].astype(int), shown(src)[10][1][:, 160:].astype(int)
    assert np.abs(a - b).mean() < 4


@pytest.mark.parametrize("clock", [.125, 1.01, 8])
def test_the_clock_is_set_right_for_every_picture(tmp_path, clock):
    src = film(tmp_path / "a.mp4")
    old, new = frame_times(src), frame_times(copied(src, tmp_path, clock=clock))
    assert len(old) == len(new)
    assert np.allclose(np.array(new), (np.array(old) - old[0]) * clock, atol=2e-4 * max(1, clock))


def test_slow_motion_is_seen_in_the_file_and_put_right(tmp_path):
    src = film(tmp_path / "a.mp4", "-movflags", "use_metadata_tags", "-metadata",
               "com.android.capture.fps=240")
    v = probe(src)
    assert v.captured == 240 and dict(prepare.hints(v))["slow"].startswith("The camera took 240")
    plan = prepare.plan_of(v, Plan(hide=False))
    assert plan.clock == pytest.approx(1 / 8)
    assert prepare.plan_of(v, Plan(clock=.5)).clock == .5           # a person knows better
    assert probe(copied(src, tmp_path, clock=plan.clock)).seconds == pytest.approx(.5, abs=.02)


@pytest.mark.parametrize("plan", [
    {"start": -1}, {"start": 5, "end": 5.5}, {"area": (0, 0, 2, 1)}, {"area": (.9, 0, .5, 1)},
    {"area": (0, 0, .01, 1)}, {"clock": 0}, {"clock": 1000}])
def test_a_plan_that_makes_no_sense_is_refused(plan):
    with pytest.raises(ValueError):
        Plan(**plan).check(60)


def test_the_study_keeps_only_what_is_unusual():
    assert Plan().facts() == {}
    assert Plan(start=3, more=True).facts() == {"start": 3, "more": True}


# ---- odd kinds of video ----
def test_an_odd_width_or_height_loses_one_row_of_points(tmp_path):
    src = film(tmp_path / "a.mkv", size="321x181", codec=("-c:v", "ffv1"))
    out = probe(copied(src, tmp_path))
    assert (out.width, out.height) == (320, 180)


def test_half_pictures_are_put_together(tmp_path):
    """Comb lines: neighbouring rows of a moving edge differ, rows of the same half do not."""
    src = film(tmp_path / "a.mp4", "-vf", "tinterlace=mode=interleave_top,fieldorder=tff",
               "-flags", "+ilme+ildct", "-x264opts", "tff=1", rate=60)
    assert probe(src).interlaced

    def comb(path):
        p = shown(path)[20][1].astype(int)
        return np.abs(p[1:-1] * 2 - p[:-2] - p[2:]).mean()
    assert comb(copied(src, tmp_path)) < .7 * comb(src)


def test_an_hdr_video_gets_normal_colours(tmp_path):
    if not prepare._can("zscale"):
        pytest.skip("this ffmpeg has no zscale")
    src = film(tmp_path / "a.mp4", "-pix_fmt", "yuv420p10le", "-color_trc", "smpte2084",
               "-color_primaries", "bt2020", "-colorspace", "bt2020nc",
               "-x264-params", "colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc")
    v = probe(src)
    assert v.hdr and prepare.filters(v, Plan())
    assert not probe(copied(src, tmp_path)).hdr


def test_an_ffmpeg_that_cannot_change_hdr_says_so(tmp_path, monkeypatch):
    v = probe(film(tmp_path / "a.mp4"))
    monkeypatch.setattr(prepare, "_can", lambda name: False)
    from dataclasses import replace
    assert dict(prepare.hints(replace(v, hdr=True)))["hdr"] and not prepare.hints(v)


# ---- parts of one recording ----
def test_files_that_a_camera_cut_are_joined_on_one_clock(tmp_path):
    a, b = film(tmp_path / "it's 1.mp4"), film(tmp_path / "2.mp4", seconds=2)
    prepare.joined([a, b], tmp_path / "whole.mp4")
    times = frame_times(tmp_path / "whole.mp4")
    assert len(times) == 180 and np.allclose(np.diff(times), 1 / 30, atol=2e-3)


def test_files_that_do_not_belong_together_are_not_joined(tmp_path):
    a, b = film(tmp_path / "1.mp4"), film(tmp_path / "2.mp4", size="640x360")
    with pytest.raises(ValueError, match="2.mp4 has another size"):
        prepare.joined([a, b], tmp_path / "whole.mp4")
    with pytest.raises(ValueError, match="two files"):
        prepare.joined([a], tmp_path / "whole.mp4")


def test_the_copy_says_how_often_it_was_compressed(tmp_path, monkeypatch):
    monkeypatch.setattr(blur, "detector", lambda *_: lambda image: [])
    src = film(tmp_path / "a.mp4", seconds=1)
    one, two = tmp_path / "1.mp4", tmp_path / "2.mp4"
    blur.blur_video(src, one, None)
    blur.blur_video(one, two, None, plan=Plan(more=True))
    assert [blur.compressed(f) for f in (src, one, two)] == [0, 1, 2]
    assert blur.made_by(two) == blur.VERSION
