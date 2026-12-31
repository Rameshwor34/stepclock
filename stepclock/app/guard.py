"""What both servers refuse, and what they tell the browser to refuse."""
import json
from urllib.parse import urlsplit

from ..words import SPOKEN, tell, why

HEADERS = {
    "content-security-policy": "default-src 'self'; img-src 'self' data:; form-action 'self'; "
                               "base-uri 'none'; frame-ancestors 'none'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}


def from_elsewhere(request) -> bool:
    """Did another web page send this? A browser always names the page that sends a change."""
    origin = request.headers.get("origin")
    if origin is not None:
        return urlsplit(origin)[:2] != (request.url.scheme, request.headers.get("host"))
    return request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none")


def detail(e) -> str:
    """What went wrong, in the language of the page that asked."""
    text = why(e) if isinstance(e, BaseException) else e
    return json.dumps({"detail": tell(text, SPOKEN.get())})
