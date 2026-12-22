import subprocess

import pytest


@pytest.fixture(scope="session")
def ffmpeg_video(tmp_path_factory):
    """Makes small test pictures with ffmpeg: video(name, seconds, *extra_args)."""
    folder = tmp_path_factory.mktemp("video")

    def make(name, seconds=4, rate=30, size="320x180", extra=()):
        out = folder / name
        if not out.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            f"testsrc=size={size}:rate={rate}:duration={seconds}", *extra,
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
        return out
    return make


@pytest.fixture(scope="session")
def changing_rate(ffmpeg_video):
    """Two seconds at 30 frames a second, then two seconds at 10, like a phone in bad light."""
    return ffmpeg_video("vfr.mp4", extra=("-vf", "select='lt(t,2)+not(mod(n,3))'",
                                          "-fps_mode", "vfr"))
