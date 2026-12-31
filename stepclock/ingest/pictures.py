"""Pictures out of a video and into one, through the separate ffmpeg program.

A video library inside this program would bring the encoder x264 along, which is under the GPL.
The ffmpeg program is the user's own, and only pictures and times go through the pipes.

Raw pictures carry no time. On the way in, ffmpeg writes each time next to its picture. On the way
out, the pictures go into a Matroska stream, a simple container in which each one has its time.
"""
import re
import subprocess
import tempfile
import threading
from contextlib import contextmanager, suppress
from fractions import Fraction
from pathlib import Path
from queue import Empty, Queue
from typing import IO, cast

import numpy as np

from ..words import say
from . import program as programs

EXACT = "bicubic+accurate_rnd+full_chroma_int"      # otherwise grey becomes a little yellow
CLOCK = 90000           # steps in a second, as in phone videos
SHOWN = re.compile(r"Parsed_showinfo.*\bpts: *(\S+) .*\bduration: *(\d+) .*\bs:(\d+)x(\d+)")


# ffmpeg 6 ends without an error code after these, although pictures are missing.
DAMAGE = re.compile(r"Error (submitting|processing) packet|Decoder thread returned error"
                    r"|error while decoding", re.I)


def comment(path) -> str:
    """The note that a video carries."""
    return subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=comment",
                           "-of", "default=nw=1:nk=1", str(path)], capture_output=True,
                          stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                          errors="replace").stdout.strip()


def _listen(stream, rows: Queue, said: list[str], damage: list[str]):
    """One line for each picture. ffmpeg writes it before the picture itself."""
    for raw in stream:
        line = raw.decode("utf-8", "replace").strip()
        if found := SHOWN.search(line):
            rows.put(found.groups())
        elif "showinfo" not in line and line:
            if DAMAGE.search(line):
                damage.append(line)
            said[:] = [*said[-4:], line]
    rows.put(None)


@contextmanager
def reading(path, filters=()):
    """Gives (second, picture, how long it stays) one by one: upright, height x width x 3, blue
    first. filters: see prepare.py."""
    rows: Queue = Queue()
    said: list[str] = []
    damage: list[str] = []
    # -xerror: stop at damage. Going on would leave pictures out without a word.
    program = subprocess.Popen(
        ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-xerror", "-err_detect", "explode",
         "-i", str(path), "-map", "0:v:0", "-vf",
         ",".join([f"settb=1/{CLOCK}", *(["setpts=PTS-STARTPTS"] if filters else []), *filters,
                   f"showinfo=checksum=0,scale=flags={EXACT},format=bgr24"]),
         "-fps_mode", "passthrough", "-noautoscale", "-pix_fmt", "bgr24", "-f", "rawvideo",
         "pipe:1"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    pipe, tells = cast(IO[bytes], program.stdout), cast(IO[bytes], program.stderr)
    listener = threading.Thread(target=_listen, args=(tells, rows, said, damage), daemon=True)
    listener.start()

    def next_row():
        try:
            return rows.get(timeout=programs.QUIET)
        except Empty:
            raise ValueError(say("{program} did not finish with {name}, so it was stopped. The "
                                 "file may be damaged. Copy it again", program="ffmpeg",
                                 name=Path(path).name)) from None

    def frames():
        while row := next_row():
            stamp, lasts, width, height = row
            if stamp == "NOPTS":
                raise ValueError(say("video frame lacks a timestamp"))
            size = int(width) * int(height) * 3
            data = pipe.read(size)
            if len(data) < size:
                break
            yield (Fraction(int(stamp), CLOCK),
                   np.frombuffer(bytearray(data), np.uint8).reshape(int(height), int(width), 3),
                   Fraction(int(lasts), CLOCK))
        if program.wait() or damage:        # all lines are here: rows ends after the last one
            why = damage or said or [say("no reason given")]
            raise ValueError(say("ffmpeg could not read this video to its end: {why}",
                                 why=why[-1]))
    try:
        yield frames()
    finally:
        # What we started can be a small program in front of ffmpeg, as with Chocolatey. Then only
        # a closed pipe ends ffmpeg itself.
        program.kill()
        pipe.close()
        program.wait()
        listener.join()
        tells.close()


def _part(name: str, *inside) -> bytes:
    """One element of a Matroska file: its number, its length, what is in it."""
    data = b"".join(i if isinstance(i, bytes) else i.encode() if isinstance(i, str)
                    else i.to_bytes(8, "big") for i in inside)
    return bytes.fromhex(name) + (len(data) | 1 << 56).to_bytes(8, "big") + data


def _head(width: int, height: int) -> bytes:
    picture = _part("E0", _part("B0", width), _part("BA", height), _part("2EB524", b"BGR\x18"))
    return (_part("1A45DFA3", _part("4282", "matroska"), _part("4287", 4), _part("4285", 2))
            + bytes.fromhex("18538067") + b"\x01" + b"\xff" * 7         # length not known yet
            + _part("1549A966", _part("2AD7B1", 1000), _part("4D80", "stepclock"),
                    _part("5741", "stepclock"))                         # times in microseconds
            + _part("1654AE6B", _part("AE", _part("D7", 1), _part("73C5", 1), _part("83", 1),
                                      _part("86", "V_UNCOMPRESSED"), picture)))


@contextmanager
def writing(path, width: int, height: int, note: str):
    """Gives write(second, picture, how long it stays). No sound, no phone data."""
    # -bf 0: pictures lie in the file in order. Otherwise ffmpeg can state a wrong length.
    with tempfile.TemporaryFile() as said:
        program = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "matroska", "-i", "pipe:0", "-map", "0:v:0",
             "-map_metadata", "-1", "-metadata", f"comment={note}", "-fps_mode", "passthrough",
             "-enc_time_base", f"1:{CLOCK}", "-video_track_timescale", str(CLOCK),
             "-vf", f"scale=out_color_matrix=bt709:out_range=tv:flags={EXACT},format=yuv420p",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
             # 18 and not the usual 23: the video model and later copies start from this one.
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-bf", "0", "-f", "mp4",
             str(path)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=said)
        pipe = cast(IO[bytes], program.stdin)

        def failed():
            program.wait()
            said.seek(0)
            why = said.read().decode("utf-8", "replace").strip().splitlines()
            return ValueError(f"ffmpeg could not write the copy: {why[-1] if why else 'no reason'}")

        def write(second, image, lasts):
            try:
                pipe.write(_part("1F43B675", _part("E7", round(second * 1_000_000)),
                                          _part(
                    "A0", _part("A1", b"\x81\0\0\0", image.tobytes()),
                    _part("9B", round(lasts * 1_000_000)))))
            except OSError:
                raise failed() from None
        try:
            try:
                pipe.write(_head(width, height))
                yield write
                pipe.close()
            except OSError:
                raise failed() from None
            if program.wait():
                raise failed()
        finally:
            with suppress(OSError):
                pipe.close()            # ends ffmpeg, also behind another program
            try:
                program.wait(60)
            except subprocess.TimeoutExpired:
                program.kill()
                program.wait()
