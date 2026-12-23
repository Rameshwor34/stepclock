import numpy as np
import pytest

from stepclock.scout import inspect_features, scan, viewer


def test_scan_uses_the_video_clock_and_reuses_the_cache(ffmpeg_video, tmp_path):
    clip = ffmpeg_video("short.mp4")
    [result] = scan([clip], tmp_path, "tiny", None, "cpu", 4)
    assert (result["rows"], result["width"]) == (30, 256)
    assert result["windows"] == 0 and result["period_s"] is None
    [again] = scan([clip], tmp_path, "tiny", None, "cpu", 1)
    assert again == result


def test_viewer_escapes_filenames_and_only_references_local_media(tmp_path):
    page = tmp_path / "review.html"
    viewer({"file": "</script><script>alert(1)</script>"}, tmp_path / "a #1.mp4", page)
    html = page.read_text(encoding="utf-8")
    assert html.count("</script>") == 1
    assert "a%20%231.mp4" in html and "https://" not in html


def test_bad_values_shape_and_time_base_are_rejected():
    with pytest.raises(ValueError, match="non-finite"):
        inspect_features(np.full((30, 1024), np.nan), 4, "vitl")
    with pytest.raises(ValueError, match="clock"):
        inspect_features(np.ones((30, 1024)), 40, "vitl")
    with pytest.raises(ValueError, match="width"):
        inspect_features(np.ones((30, 768)), 4, "vitl")
