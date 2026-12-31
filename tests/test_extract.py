import threading

import numpy as np
import pytest
import torch

from stepclock.features import extract
from stepclock.features.extract import SIZE, Tiny, extract_video, features, frames
from stepclock.ingest import cut


class Clock(torch.nn.Module):
    """Answers with the mean brightness of the two pictures behind each token."""
    def __init__(self):
        super().__init__()
        self.w = torch.nn.Parameter(torch.zeros(1))

    def forward(self, x):                                   # [B, 3, 16, S, S]
        z = x.mean((1, 3, 4)).unflatten(1, (8, 2)).mean(2)  # [B, 8]
        return z.repeat_interleave(4, 1).unsqueeze(-1).repeat(1, 1, 5)


def test_frames_come_at_15_a_second_whatever_the_source_does(ffmpeg_video, changing_rate):
    assert len(list(frames(ffmpeg_video("a.mp4")))) == 60
    assert abs(len(list(frames(changing_rate))) - 60) <= 1


def test_frames_can_start_in_the_middle(ffmpeg_video):
    v = ffmpeg_video("a.mp4")
    whole, some = list(frames(v)), list(frames(v, start=2, seconds=1))
    assert len(some) == 15
    assert np.abs(np.stack(some).astype(int) - np.stack(whole[30:45])).max() <= 1


def test_a_broken_file_is_an_error_and_not_an_empty_answer(tmp_path):
    bad = tmp_path / "x.mp4"
    bad.write_bytes(b"no video")
    with pytest.raises(ValueError, match="x.mp4"):
        list(frames(bad))


def test_a_talkative_ffmpeg_does_not_block_the_reading(tmp_path, monkeypatch):
    # Damaged video makes ffmpeg write thousands of warnings while it sends pictures.
    import sys
    script = tmp_path / "fake.py"
    script.write_text("import sys\nsys.stderr.write('warning ' * 50000)\nsys.stderr.flush()\n"
                      f"sys.stdout.buffer.write(bytes({SIZE * SIZE * 3}))\n")
    real = extract.subprocess.Popen
    monkeypatch.setattr(extract.subprocess, "Popen",
                        lambda cmd, **k: real([sys.executable, str(script)], **k))
    monkeypatch.setattr(extract, "begins", lambda path: 0)
    got = []
    t = threading.Thread(target=lambda: got.extend(frames("x")), daemon=True)
    t.start()
    t.join(20)
    assert len(got) == 1


def test_each_row_describes_its_own_two_frames(monkeypatch):
    # frame number k has brightness k, so row r must say 2r + 0.5
    pics = [np.full((SIZE, SIZE, 3), k, np.uint8) for k in range(101)]
    monkeypatch.setattr(extract, "frames", lambda *a, **k: iter(pics))
    f = features(Clock(), "any", batch=3)
    assert f.shape == (50, 5) and f.dtype == np.float16
    k = (2 * np.arange(50) + .5)[:, None] / 255
    want = ((k - [.485, .456, .406]) / [.229, .224, .225]).mean(1)
    assert np.abs(f[:, 0] - want).max() < .003


def test_parts_side_by_side_equal_the_uncut_video(ffmpeg_video, tmp_path, monkeypatch):
    v = ffmpeg_video("long.mp4", seconds=20)
    whole = features(Tiny(), v)
    monkeypatch.setattr(cut, "PART", 8.0)
    out = extract_video(Tiny(), "tiny", v, tmp_path)
    assert out.name == "long.tiny.npy"
    joined = np.load(out)
    assert joined.shape == whole.shape == (150, Tiny.WIDTH)
    assert np.abs(joined - whole).max() < .02
    assert not list(tmp_path.glob("*.part*"))


def test_a_stopped_run_keeps_its_finished_parts(ffmpeg_video, tmp_path, monkeypatch):
    v = ffmpeg_video("long.mp4", seconds=20)
    monkeypatch.setattr(cut, "PART", 8.0)
    real, calls = extract.features, []

    def fails_on_second(net, path, start=0, seconds=None, batch=8, *more):
        calls.append(start)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(net, path, start, seconds, batch, *more)
    monkeypatch.setattr(extract, "features", fails_on_second)
    with pytest.raises(KeyboardInterrupt):
        extract_video(Tiny(), "tiny", v, tmp_path)
    extract_video(Tiny(), "tiny", v, tmp_path)
    assert calls == [0, 8.0, 8.0, 16.0]


def test_weights_are_checked_before_they_are_used(tmp_path):
    with pytest.raises(FileNotFoundError, match="weights"):
        extract.encoder("vitl", tmp_path / "missing.pt", dev="cpu")


def test_a_length_that_is_no_whole_window_gives_the_right_number_of_rows(ffmpeg_video):
    assert len(features(Tiny(), ffmpeg_video("a.mp4"), seconds=2)) == 15
