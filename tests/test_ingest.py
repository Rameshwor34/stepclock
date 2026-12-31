import shutil
import subprocess

import pytest

from stepclock.ingest.cut import PART, clip, contact_sheet, make_proxy, parts
from stepclock.ingest.probe import frame_times, probe


def test_probe_reads_length_rate_and_fingerprint(ffmpeg_video):
    v = probe(ffmpeg_video("a.mp4"))
    assert v.seconds == pytest.approx(4, abs=.05)
    assert v.fps == pytest.approx(30)
    assert len(v.sha256) == 64
    assert not v.variable_rate


def test_probe_notices_a_changing_frame_rate(changing_rate):
    assert probe(changing_rate).variable_rate


def test_probe_says_which_file_is_not_a_video(tmp_path):
    bad = tmp_path / "notes.mp4"
    bad.write_text("hello")
    with pytest.raises(ValueError, match="notes.mp4"):
        probe(bad)


def test_a_name_in_any_script_can_be_read(ffmpeg_video, tmp_path):
    """ffprobe answers in UTF-8 on every system. Windows reads another code when nobody says so."""
    video = shutil.copy(ffmpeg_video("one_second.mp4", 1), tmp_path / "বাক্স é.mp4")
    assert probe(video).seconds == pytest.approx(1, abs=.1)
    bad = tmp_path / "বাক্স.mp4"
    bad.write_bytes(b"no video")
    with pytest.raises(ValueError, match="cannot read বাক্স.mp4 as a video"):
        probe(bad)


def test_parts_cover_the_video_once_and_end_on_a_whole_window():
    p = parts(700)
    assert p == [(0, PART), (PART, PART), (2 * PART, None)]
    assert PART * 15 % 8 == 0
    assert parts(PART) == [(0, None)]


def test_a_tiny_rest_joins_the_part_before_it():
    assert parts(PART + .5) == [(0, None)]


def test_proxy_is_small_silent_h264_with_the_same_clock(changing_rate, tmp_path):
    out = tmp_path / "p.mp4"
    make_proxy(changing_rate, out)
    a, b = frame_times(changing_rate), frame_times(out)
    assert len(a) == len(b)
    assert max(abs((x - a[0]) - (y - b[0])) for x, y in zip(a, b)) < .002
    v = probe(out)
    assert (v.codec, v.height) == ("h264", 180), "never more lines than the video has"
    kinds = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                            "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout
    assert kinds.split() == ["video"]


def test_contact_sheet_and_clip_are_written(ffmpeg_video, tmp_path):
    src = ffmpeg_video("a.mp4")
    contact_sheet(src, tmp_path / "s.jpg", every=1, columns=2)
    assert probe(tmp_path / "s.jpg").width == 2 * 192
    clip(src, tmp_path / "c.mp4", at=2, around=1)
    assert probe(tmp_path / "c.mp4").seconds == pytest.approx(2, abs=.1)


def test_a_clip_near_the_start_does_not_ask_for_negative_time(ffmpeg_video, tmp_path):
    clip(ffmpeg_video("a.mp4"), tmp_path / "c.mp4", at=.3, around=1)
    assert probe(tmp_path / "c.mp4").seconds == pytest.approx(1.3, abs=.1)
