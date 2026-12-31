"""Get a large file over a connection that drops. It goes on where it stopped."""
import os
import ssl
import time
from pathlib import Path

import httpx
import truststore

from ..words import say
from .probe import fingerprint

AGAIN = {408, 425, 429, 500, 502, 503, 504}     # the server says: try later


def client() -> httpx.Client:
    """With the certificates of the computer. A firm that looks into its traffic puts its own
    certificate there, and the list that comes with Python packages does not know it."""
    return httpx.Client(timeout=60, follow_redirects=True,
                        verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))


def fetch(web, url, out, tell=lambda done, total: None, tries=8) -> list:
    """Write the file at url into `out`, a binary file or a BytesIO that may hold its start.

    `tries` counts only attempts that brought nothing, so a line that drops every minute still
    gets the file. Returns the answers that led to the last part, for their headers.
    """
    done, failed = out.seek(0, 2), 0
    while True:
        before, why = done, ""
        ask = {"accept-encoding": "identity"} | ({"range": f"bytes={done}-"} if done else {})
        try:
            with web.stream("GET", url, headers=ask) as r:
                if r.status_code == 416 and r.headers.get("content-range") == f"bytes */{done}":
                    return [*r.history, r]                  # nothing is missing
                if r.is_success:
                    if r.status_code != 206 and done:       # it only sends the whole file
                        out.seek(0)
                        out.truncate()
                        done = 0
                    size = r.headers.get("content-length")
                    total = done + int(size) if size else None
                    for part in r.iter_bytes():
                        out.write(part)
                        done += len(part)
                        tell(done, total)
                    if total is None or done == total:
                        return [*r.history, r]
                    why = "the answer ended too early"
                elif r.status_code in AGAIN:
                    why = f"the server answered {r.status_code}"
                else:
                    raise OSError(say("the server answered {code} for {url}",
                                      code=r.status_code, url=url))
        except httpx.TransportError as e:
            why = str(e) or type(e).__name__
        failed = 0 if done > before else failed + 1
        if failed == tries:
            raise OSError(say("{n} tries brought nothing new from {url}: {why}",
                              n=failed, url=url, why=why))
        time.sleep(min(2 ** max(0, failed - 1), 30))


def to_file(web, url, path, sha256=None, tell=lambda done, total: None) -> Path:
    """The same for a file on disk. What a stop leaves behind is used by the next start."""
    path = Path(path)
    if path.is_file() and sha256 in (None, fingerprint(path)):
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with part.open("ab") as f:
        fetch(web, url, f, tell)
    if sha256 and fingerprint(part) != sha256:
        part.unlink()
        raise ValueError(say("the checksum of {name} differs from the known one, so it was thrown "
                             "away. Try again", name=path.name))
    os.replace(part, path)
    return path
