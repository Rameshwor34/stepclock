"""A camera in the network. A small web server stands in for it, because it sends pictures too."""
import http.server
import shutil
import threading

import pytest

from stepclock import cli
from stepclock.app.work import Work
from stepclock.ingest import blur, camera
from stepclock.ingest.probe import probe


@pytest.fixture
def stream(ffmpeg_video, tmp_path):
    data = ffmpeg_video("cam.ts", seconds=4, extra=("-f", "mpegts")).read_bytes()

    class Camera(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/live" else 404)
            self.end_headers()
            if self.path == "/live":
                self.wfile.write(data)

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Camera)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://ram:secret@127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_a_camera_records_for_a_set_time_and_its_password_is_kept_nowhere(
        stream, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(blur, "detector", lambda model, limit=.6: lambda image: [])
    data = tmp_path / "study"
    assert cli.main(["record", f"{stream}/live", "--minutes", ".04", "--name", "line_3",
                     "--data", str(data), "--encoder", "tiny"]) == 0
    said = capsys.readouterr().out
    assert "Tell them" in said and "stepclock add raw/line_3.blurred.mp4" in said
    assert probe(data / "raw" / "line_3.blurred.mp4").seconds == pytest.approx(2.4, abs=.4)
    assert not list((data / "incoming").iterdir())
    written = b"".join(f.read_bytes() for f in data.rglob("*") if f.is_file())
    assert b"secret" not in written and "secret" not in said


def test_a_camera_that_does_not_answer_is_named_without_its_password(
        stream, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(blur, "detector", lambda model, limit=.6: lambda image: [])
    data = tmp_path / "study"
    assert cli.main(["record", f"{stream}/wrong", "--minutes", ".04", "--data", str(data),
                     "--encoder", "tiny"]) == 2
    said = capsys.readouterr().err
    assert "127.0.0.1 did not send a video" in said and "secret" not in said
    work = Work(data, encoder="tiny")
    assert not work.origins() and not list(work.incoming.iterdir())
    work.close()


@pytest.mark.parametrize("address", ["file:///etc/passwd", "camera", "rtsp://", "concat:a|b"])
def test_only_addresses_of_cameras_are_opened(address, tmp_path):
    with pytest.raises(ValueError, match="rtsp"):
        camera.record(address, tmp_path / "x", 1)


def test_the_commands_cut_blur_and_join_like_the_page(tmp_path, monkeypatch, capsys, ffmpeg_video):
    monkeypatch.setattr(blur, "detector", lambda model, limit=.6: lambda image: [])
    data, film = tmp_path / "study", ffmpeg_video("long.mp4", seconds=6, size="640x480")
    assert cli.main(["blur", str(film), "--data", str(data), "--from", "1", "--to", "3",
                     "--area", "0,0,50,50"]) == 0
    made = probe(data / "raw" / "long.blurred.mp4")
    assert (made.width, made.height) == (320, 240) and made.seconds == pytest.approx(2, abs=.1)
    shutil.copy(data / "raw" / "long.blurred.mp4", data / "raw" / "more.blurred.mp4")
    where = ["--data", str(data), "--encoder", "tiny"]
    assert cli.main(["join", "raw/long.blurred.mp4", "raw/more.blurred.mp4", *where]) == 0
    assert "raw/long-joined.blurred.mp4" in capsys.readouterr().out
    assert probe(data / "raw" / "long-joined.blurred.mp4").seconds == pytest.approx(4, abs=.1)
