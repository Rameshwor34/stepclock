import av
import pytest

from stepclock import cli
from stepclock.ingest import blur
from stepclock.ingest.probe import frame_times


def test_blur_keeps_the_clock_and_hides_the_marked_region(changing_rate, tmp_path, monkeypatch):
    monkeypatch.setattr(blur, "detector", lambda _: lambda image: [(0, 0, 320, 180)])
    dst = tmp_path / "copy.mp4"
    times = frame_times(changing_rate)
    assert blur.blur_video(changing_rate, dst, None) == (len(times), len(times))
    assert frame_times(dst) == pytest.approx(times, abs=.002)
    with av.open(str(dst)) as video:
        assert len(video.streams) == 1
        image = next(video.decode(video=0)).to_ndarray(format="gray")
        assert image.std() < 40
    with pytest.raises(FileExistsError):
        blur.blur_video(changing_rate, dst, None)
    assert frame_times(dst) == pytest.approx(times, abs=.002)


def test_blur_requires_known_weights(tmp_path, changing_rate, capsys):
    assert cli.main(["blur", str(changing_rate), "--data", str(tmp_path),
                     "--detector", str(changing_rate)]) == 2
    assert "YuNet" in capsys.readouterr().err
    assert not (tmp_path / "raw").exists()


def test_detector_failure_removes_partial_output(changing_rate, tmp_path, monkeypatch):
    answers = iter([[], []])
    monkeypatch.setattr(blur, "detector", lambda _: lambda image: next(answers))
    dst = tmp_path / "copy.mp4"
    with pytest.raises(StopIteration):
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
