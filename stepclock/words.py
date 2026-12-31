"""Every text that a user of the page or a sheet can see, in the language of that user.

English is the key. say() marks a text for translation and still is that English text, so logs,
the command line and the tests go on as before. tell() gives it in another language, at the last
moment. What people typed themselves is never translated.

A language is one file in languages/. Its texts lie in one of two places: "machine" holds what no
native speaker has looked at, "checked" holds the rest. As long as one text is left in "machine",
the page and every sheet say so.
"""
import functools
import json
import locale
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from string import Formatter
from typing import Any

FOLDER = Path(__file__).parent / "languages"
SPOKEN: ContextVar[str] = ContextVar("language", default="en")      # of the request at work


class Said(str):
    """A text for people: English when it is used as it is, and tell() can translate it."""
    key: str
    values: dict[str, Any] | None

    def __new__(cls, key: str, values: dict[str, Any] | None = None):
        new = super().__new__(cls, _fill(key, values, "en"))
        new.key, new.values = key, values
        return new

    def told(self, language: str) -> str:
        return _fill(texts(language).get(self.key, self.key), self.values, language)


class Listed(Said):
    """Several texts in a row, with the same thing between them."""
    items: list[Any]

    def __new__(cls, items, between: str = ", "):
        new = str.__new__(cls, between.join(map(str, items)))
        new.key, new.values, new.items = between, None, list(items)
        return new

    def told(self, language: str) -> str:
        return tell(Said(self.key), language).join(str(tell(i, language)) for i in self.items)


def say(text: str, **values) -> Said:
    """text: a plain sentence with names in braces, never put together from parts before."""
    return Said(text, values)


class _Numbers(Formatter):
    def __init__(self, language: str):
        self.language = language

    def get_value(self, key, args, kwargs):
        return tell(kwargs[key], self.language)

    def format_field(self, value, spec):
        text = super().format_field(value, spec)
        return number(text, self.language) if isinstance(value, float) else text


def _fill(text: str, values, language: str) -> str:
    return text if values is None else _Numbers(language).vformat(text, (), values)


def number(text: str, language: str) -> str:
    """A number that was written with a point, the way this language writes it."""
    return text.replace(".", ",") if _file(language).get("comma") else text


@functools.lru_cache
def _file(language: str) -> dict[str, Any]:
    if language == "en" or language not in languages():
        return {}
    return json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))


@functools.lru_cache
def languages() -> tuple[str, ...]:
    return ("en", *sorted(f.stem for f in FOLDER.glob("*.json")))


def texts(language: str) -> dict[str, str]:
    f = _file(language)
    return {**f.get("machine", {}), **f.get("checked", {})}


def about(language: str) -> dict[str, Any]:
    """What the page needs to show this language."""
    f = _file(language)
    return {"code": language, "name": f.get("name", "English"), "comma": bool(f.get("comma")),
            "unchecked": len(f.get("machine", ())), "note": note(language)}


UNCHECKED = say("Machine translation, not yet checked by a native speaker")


def note(language: str) -> str:
    """For every page and sheet. In English too, in case the translation of this is wrong."""
    if not _file(language).get("machine"):
        return ""
    return f"{tell(UNCHECKED, language)} ({UNCHECKED})"


def known(language: str | None) -> str:
    """This language, or English if there is no file for it. Also takes de-AT, and
    German_Germany, which is how Windows says it."""
    short = (language or "").replace("_", "-").split("-")[0].lower()
    return next((k for k in languages() if short in (k, _file(k).get("in_english", "").lower())),
                "en")


def of_computer() -> str:
    """The language of this computer, for the moment before the page is there."""
    try:
        return known(locale.getlocale()[0])
    except ValueError:                  # some settings that Python cannot read
        return "en"


def day(made: str | None, minutes=False) -> str:
    """The day of a stored time by the clock of this computer. Stored times are world time, and
    in Nepal the first hours of a day would otherwise carry the day before."""
    if not made:
        return ""
    here = datetime.fromisoformat(made).astimezone()
    return f"{here:%Y-%m-%d %H:%M}" if minutes else f"{here:%Y-%m-%d}"


def tell(thing, language: str):
    """The same thing with every text in this language. What people typed stays as it is."""
    if isinstance(thing, Said):
        return thing.told(language)
    if isinstance(thing, dict):
        return {k: tell(v, language) for k, v in thing.items()}
    if isinstance(thing, list | tuple):
        return [tell(v, language) for v in thing]
    return thing


def why(e: BaseException) -> str:
    """What an error says to people. A text without gaps is translated even if it is unmarked."""
    first = e.args[0] if len(e.args) == 1 else None
    if isinstance(first, Said):
        return first
    text = first if isinstance(first, str) else str(e)
    return Said(text or type(e).__name__)
