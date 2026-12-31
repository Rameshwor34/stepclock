"""What both servers refuse, and what they tell the browser to refuse."""
import json
import secrets
from urllib.parse import urlsplit

from ..words import SPOKEN, tell, why

HEADERS = {
    "content-security-policy": "default-src 'self'; img-src 'self' data:; "
                               # blob: a video that the person chose or recorded a moment ago
                               "media-src 'self' blob:; form-action 'self'; "
                               "base-uri 'none'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    # No other site may show or measure what this server sends, not even as a picture or a video.
    "cross-origin-resource-policy": "same-origin",
    "cross-origin-opener-policy": "same-origin",
}


def from_elsewhere(request) -> bool:
    """Did another web page send this? A browser always names the page that sends a change."""
    origin = request.headers.get("origin")
    if origin is not None:
        return urlsplit(origin)[:2] != (request.url.scheme, request.headers.get("host"))
    return request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none")


def is_key(given: str | None, key: str) -> bool:
    """Compared so that the time it takes tells nothing."""
    return secrets.compare_digest((given or "").encode(), key.encode())


def detail(e) -> str:
    """What went wrong, in the language of the page that asked."""
    text = why(e) if isinstance(e, BaseException) else e
    return json.dumps({"detail": tell(text, SPOKEN.get())})
