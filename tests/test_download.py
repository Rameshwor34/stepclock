"""Large files over a bad connection. The stand-in server drops the line as often as we ask."""
import hashlib
from io import BytesIO

import httpx
import pytest

from stepclock.ingest import download
from stepclock.ingest.download import fetch

DATA = bytes(range(256)) * 4000             # about 1 MB
URL = "https://example.org/clip.mp4"


class Line(httpx.SyncByteStream):
    """Sends some bytes and then breaks, as the laptop's connection did."""
    def __init__(self, data, breaks):
        self.data, self.breaks = data, breaks

    def __iter__(self):
        yield self.data
        if self.breaks:
            raise httpx.ReadError("the connection was dropped")


def host(drops=0, each=100_000, ranges=True, data=DATA):
    """A server that gives `each` bytes and breaks, `drops` times. Returns it and what it saw."""
    asked = []

    def answer(request):
        wanted = request.headers.get("range")
        asked.append(wanted)
        start = int(wanted[6:-1]) if wanted and ranges else 0
        if start >= len(data):
            return httpx.Response(416, headers={"content-range": f"bytes */{len(data)}"})
        breaks = len(asked) <= drops
        part = data[start:start + each] if breaks else data[start:]
        head = {"content-length": str(len(data) - start)}
        if start:
            head["content-range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"
        return httpx.Response(206 if start else 200, headers=head, stream=Line(part, breaks))
    return httpx.Client(transport=httpx.MockTransport(answer)), asked


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []
    monkeypatch.setattr(download.time, "sleep", waits.append)
    return waits


def test_it_goes_on_where_the_line_broke():
    web, asked = host(drops=3)
    out = BytesIO()
    fetch(web, URL, out)
    assert out.getvalue() == DATA
    assert asked == [None, "bytes=100000-", "bytes=200000-", "bytes=300000-"]


def test_many_breaks_are_fine_as_long_as_something_arrives():
    web, asked = host(drops=9)
    out = BytesIO()
    fetch(web, URL, out, tries=2)
    assert out.getvalue() == DATA and len(asked) == 10


def test_it_gives_up_when_nothing_arrives_any_more(no_waiting):
    web, asked = host(drops=99, each=0)
    with pytest.raises(OSError, match="4 tries"):
        fetch(web, URL, BytesIO(), tries=4)
    assert len(asked) == 4 and no_waiting == [1, 2, 4]


def test_a_server_that_cannot_go_on_in_the_middle_starts_again():
    web, _ = host(drops=2, ranges=False)
    out = BytesIO()
    fetch(web, URL, out)
    assert out.getvalue() == DATA


def test_a_finished_file_is_recognised_and_a_half_one_from_yesterday_is_completed():
    web, asked = host()
    out = BytesIO(DATA)
    fetch(web, URL, out)
    assert out.getvalue() == DATA and asked == [f"bytes={len(DATA)}-"]
    out = BytesIO(DATA[:1234])
    fetch(web, URL, out)
    assert out.getvalue() == DATA


def test_a_missing_file_is_not_asked_for_again_and_again():
    seen = []

    def answer(request):
        seen.append(1)
        return httpx.Response(404)
    web = httpx.Client(transport=httpx.MockTransport(answer))
    with pytest.raises(OSError, match="404"):
        fetch(web, URL, BytesIO())
    assert len(seen) == 1


def test_a_busy_server_is_asked_again():
    first = [503, 429]

    def answer(request):
        return httpx.Response(first.pop()) if first else httpx.Response(200, content=DATA)
    out = BytesIO()
    fetch(httpx.Client(transport=httpx.MockTransport(answer)), URL, out)
    assert out.getvalue() == DATA


def test_a_file_on_disk_gets_its_name_only_with_the_right_checksum(tmp_path):
    good = hashlib.sha256(DATA).hexdigest()
    web, _ = host(drops=2)
    out = tmp_path / "w" / "model.pt"
    told = []
    download.to_file(web, URL, out, good, lambda done, total: told.append((done, total)))
    assert out.read_bytes() == DATA and told[-1] == (len(DATA), len(DATA))
    web, asked = host()
    download.to_file(web, URL, out, good)
    assert asked == []                          # it is there and right
    bad = tmp_path / "bad.pt"
    with pytest.raises(ValueError, match="checksum"):
        download.to_file(web, URL, bad, "0" * 64)
    assert not any(tmp_path.glob("bad*"))


def test_a_stopped_download_is_kept_for_the_next_start(tmp_path):
    out = tmp_path / "model.pt"
    web, _ = host(drops=99, each=0)
    (tmp_path / "model.pt.part").write_bytes(DATA[:5000])
    with pytest.raises(OSError):
        download.to_file(web, URL, out, None)
    assert (tmp_path / "model.pt.part").stat().st_size == 5000 and not out.exists()
