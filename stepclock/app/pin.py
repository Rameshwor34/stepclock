"""An optional PIN for the two steps that count: approving times, and opening the exam.

Many quality systems want the person who approves to be another one than the person who labels.
The PIN is for that. It is no lock against somebody who can open the files of the study with
another program, and the page says so.
"""
import base64
import hashlib
import secrets
import time
from threading import Lock

from ..words import Said, say

WAIT = 1.0          # seconds after a wrong one, so that nobody tries them all
_turn = Lock()


class PinNeeded(ValueError):
    pass


def _hash(pin: str, salt: bytes) -> str:
    return base64.b64encode(hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1)).decode()


def is_set(store) -> bool:
    return bool(store.setting("pin"))


def _right(store, pin: str | None) -> bool:
    kept = store.setting("pin")
    return secrets.compare_digest(_hash(pin or "", base64.b64decode(kept["salt"])), kept["hash"])


def ask(store, pin: str | None):
    """Goes on without a word if no PIN is set or this one is right."""
    if not is_set(store):
        return
    if pin is None:
        raise PinNeeded(say("This step needs the PIN of the study."))
    with _turn:
        if not _right(store, pin):
            time.sleep(WAIT)
            raise PinNeeded(say("This PIN is wrong."))


def change(store, old: str | None, new: str, who: str) -> Said:
    """new: empty to work without a PIN again."""
    ask(store, old if is_set(store) else None)
    if new and not (4 <= len(new) <= 64):
        raise ValueError(say("a PIN has 4 to 64 signs"))
    salt = secrets.token_bytes(16)
    kept = {"salt": base64.b64encode(salt).decode(), "hash": _hash(new, salt)} if new else None
    store.change_secret("pin", kept, who)
    return say("Approving and opening the exam need the PIN now.") if new else say(
        "No PIN is needed any more.")
