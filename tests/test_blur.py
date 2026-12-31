import subprocess
import sys
import threading
from fractions import Fraction

import numpy as np
import pytest

from stepclock import cli
from stepclock.ingest import blur, pictures
from stepclock.ingest.probe import frame_times, probe


def test_blur_keeps_the_clock_and_hides_the_marked_region(changing_rate, tmp_path, monkeypatch):
    monkeypatch.setattr(blur, "detector", lambda _: lambda image: [(0, 0, 320, 180)])
    dst = tmp_path / "copy.mp4"
    times = frame_times(changing_rate)
    assert blur.blur_video(changing_rate, dst, None) == (len(times), len(times))
    assert frame_times(dst) == pytest.approx(times, abs=.002)
    assert probed(dst, "stream=codec_type") == ["video"]
    with pictures.reading(dst) as frames:
        assert next(frames)[1].std() < 40
    with pytest.raises(FileExistsError):
        blur.blur_video(changing_rate, dst, None)
    assert frame_times(dst) == pytest.approx(times, abs=.002)


def probed(file, what):
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", what, "-of", "csv=p=0",
                           str(file)], capture_output=True, text=True, check=True).stdout.split()


def test_no_video_library_runs_inside_the_program():
    """The library that did this brought x264 along, which is under the GPL."""
    code = "import sys, stepclock.ingest.blur; print('av' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_a_picture_goes_through_the_pipe_unchanged(tmp_path):
    """Times that no fixed rate can hold, and a colour in one corner."""
    stamps, image = [0, .0337, .5, 3.25], np.full((180, 320, 3), 128, np.uint8)
    image[:60, :80] = (0, 0, 255)                           # blue, green, red
    file = tmp_path / "a.mp4"
    with pictures.writing(file, 320, 180, "a note") as write:
        for t in stamps:
            write(t, image, .1)
    assert frame_times(file) == pytest.approx(stamps, abs=1e-4)
    assert pictures.comment(file) == "a note"
    assert probe(file).seconds == pytest.approx(3.35, abs=.002)     # the last one stays too
    with pictures.reading(file) as frames:
        back = list(frames)
    assert [float(t) for t, _, _ in back] == pytest.approx(stamps, abs=1e-4)
    for _, seen, _ in back:
        assert np.allclose(seen[10:50, 10:70].mean((0, 1)), (0, 0, 255), atol=6)
        assert np.allclose(seen[100:170, 100:300].mean((0, 1)), 128, atol=3)


@pytest.fixture
def through_a_starter(monkeypatch):
    """Chocolatey puts a small program in front of ffmpeg. Stopping that one leaves ffmpeg."""
    real = subprocess.Popen
    middle = "import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:]))"
    monkeypatch.setattr(pictures.subprocess, "Popen", lambda command, **more: real(
        [sys.executable, "-c", middle, *command] if command[0] == "ffmpeg" else command, **more))


def in_time(work, seconds=40):
    """Fails instead of waiting for ever."""
    done = []
    thread = threading.Thread(target=lambda: done.append(work()), daemon=True)
    thread.start()
    thread.join(seconds)
    assert done, "it still waits"


def test_reading_can_stop_early_when_another_program_starts_ffmpeg(ffmpeg_video,
                                                                   through_a_starter):
    long = ffmpeg_video("long_large.mp4", 20, size="640x360")

    def first():
        with pictures.reading(long) as frames:
            return next(frames)
    in_time(first)


def test_a_broken_off_copy_can_be_removed_when_another_program_starts_ffmpeg(
        tmp_path, through_a_starter):
    file = tmp_path / "a.mp4"

    def broken():
        try:
            with pictures.writing(file, 320, 180, "") as write:
                write(0, np.zeros((180, 320, 3), np.uint8), .1)
                raise KeyError
        except KeyError:
            file.unlink()
            return True
    in_time(broken)


def test_a_phone_that_was_turned_gives_an_upright_copy(changing_rate, tmp_path, monkeypatch):
    monkeypatch.setattr(blur, "detector", lambda _: lambda image: [])
    turned = tmp_path / "turned.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", str(changing_rate),
                    "-c", "copy", str(turned)], check=True)
    blur.blur_video(turned, tmp_path / "copy.mp4", None)
    assert probed(tmp_path / "copy.mp4", "stream=width,height") == ["180,320"]


def test_a_damaged_video_gives_no_copy(changing_rate, tmp_path, monkeypatch):
    """Missing pictures would make the one before them stand still, and that gets timed."""
    monkeypatch.setattr(blur, "detector", lambda _: lambda image: [])
    data = bytearray(changing_rate.read_bytes())
    start = data.index(b"mdat") + 4000
    data[start:start + 6000] = bytes(6000)
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(data)
    with pytest.raises(ValueError):
        blur.blur_video(broken, tmp_path / "copy.mp4", None)
    assert not (tmp_path / "copy.mp4").exists()


def test_blur_requires_known_weights(tmp_path, changing_rate, capsys):
    assert cli.main(["blur", str(changing_rate), "--data", str(tmp_path),
                     "--detector", str(changing_rate)]) == 2
    assert "YuNet" in capsys.readouterr().err
    assert not (tmp_path / "raw").exists()


def test_detector_failure_removes_partial_output(changing_rate, tmp_path, monkeypatch):
    asked = []

    def look(image):
        asked.append(image)
        if len(asked) > 2:
            raise RuntimeError("the detector stopped")
        return []
    monkeypatch.setattr(blur, "detector", lambda _: look)
    dst = tmp_path / "copy.mp4"
    with pytest.raises(RuntimeError, match="the detector stopped"):
        blur.blur_video(changing_rate, dst, None)
    assert not dst.exists()


def test_the_face_detector_is_fetched_once_and_checked(tmp_path, monkeypatch, capsys):
    import hashlib

    import httpx

    from stepclock.ingest import download
    good, sent = b"a small network", []

    def answer(data):
        def reply(request):
            sent.append(str(request.url))
            return httpx.Response(200, content=data)
        monkeypatch.setattr(download, "client",
                            lambda: httpx.Client(transport=httpx.MockTransport(reply)))
    monkeypatch.setattr(blur, "YUNET", hashlib.sha256(good).hexdigest())
    file = tmp_path / "weights" / "yunet.onnx"
    answer(b"something else")
    assert cli.main(["detector", "--out", str(file)]) == 2
    assert "checksum" in capsys.readouterr().err and not file.exists()
    answer(good)
    assert cli.main(["detector", "--out", str(file)]) == 0 and file.read_bytes() == good
    assert cli.main(["detector", "--out", str(file)]) == 0
    assert len(sent) == 2 and all(u.startswith("https://") for u in sent)


def test_a_face_that_fills_a_large_picture_is_found_too(tmp_path, monkeypatch):
    class Net:
        """Like the real one, it misses faces of more than about 700 pixels."""
        def setInputSize(self, size): self.size = size

        def detect(self, image):
            assert image.shape[:2] == self.size[::-1]
            on = np.argwhere(image[:, :, 0] > 128)
            (top, left), (bottom, right) = on.min(0), on.max(0) + 1
            if bottom - top > 700:
                return 1, None
            return 1, np.array([[left, top, right - left, bottom - top, *[0] * 11]], np.float32)

    monkeypatch.setattr(blur, "fingerprint", lambda _: blur.YUNET)
    monkeypatch.setattr(blur.cv2.FaceDetectorYN, "create", lambda *_: Net())
    file = tmp_path / "net.onnx"
    file.touch()
    find = blur.detector(file)
    for width, height in ((3840, 2160), (2160, 3840)):
        image = np.zeros((height, width, 3), np.uint8)
        image[400:1800, 600:1700] = 255
        assert np.allclose(find(image), [[600, 400, 1100, 1400]], atol=12)
    small = np.zeros((360, 640, 3), np.uint8)
    small[100:200, 100:180] = 255
    assert np.allclose(find(small), [[100, 100, 80, 100]])      # one look is enough here


@pytest.mark.parametrize("start, size", [(4000, 300), (8000, 2000)])
def test_no_version_of_ffmpeg_hides_missing_pictures(changing_rate, tmp_path, start, size):
    """ffmpeg 6.1 gives 3 of 80 pictures here and ends as if all were well."""
    data = bytearray(changing_rate.read_bytes())
    start += data.index(b"mdat")
    data[start:start + size] = bytes(size)
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(data)
    with pytest.raises(ValueError, match="to its end"), pictures.reading(broken) as frames:
        list(frames)


def times_through(stamps, tmp_path):
    image = np.full((180, 320, 3), 90, np.uint8)
    seen = []
    out = blur._copy(iter([(Fraction(t).limit_denominator(1000), image.copy(), Fraction(1, 30))
                           for t in stamps]), tmp_path / "out.mp4", lambda _: [], (), seen.append)
    assert seen == list(range(1, out[0] + 1)), "the page shows how far it is"
    return out[0], frame_times(tmp_path / "out.mp4")


def test_a_time_that_was_written_twice_costs_one_picture_and_not_the_video(tmp_path):
    stamps = [n / 30 for n in range(40)]
    count, times = times_through([*stamps[:9], stamps[8], *stamps[9:]], tmp_path)
    assert count == 40 and times == pytest.approx(stamps, abs=.002)


def test_a_video_full_of_repeated_times_is_refused(tmp_path):
    with pytest.raises(ValueError, match="too many pictures"):
        times_through([n // 2 / 30 for n in range(40)], tmp_path)


@pytest.mark.parametrize("note", ["Stepclock blur ", "Stepclock blur two", "Stepclock blur -1",
                                  "somebody else"])
def test_a_changed_mark_counts_as_an_old_copy(tmp_path, note):
    file = tmp_path / "a.mp4"
    with pictures.writing(file, 320, 180, note) as write:
        write(Fraction(0), np.zeros((180, 320, 3), np.uint8), Fraction(1, 30))
    assert blur.made_by(file) == 0
