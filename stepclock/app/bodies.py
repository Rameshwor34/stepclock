"""What the page may send, and how a wrong field is said in words."""
from typing import Literal

from pydantic import BaseModel, Field

from ..words import Said, say


class Answered(BaseModel):
    """sure: the questions to which the person said yes. See ask.py."""
    sure: list[str] = []


class NewVideo(Answered):
    path: str
    consent: str
    camera: Literal["head", "fixed"]
    factory: str
    worker: str
    delete_after: str | None = None
    facts: dict[str, str] = {}
    who: str = ""


class ChangedVideo(BaseModel):
    who: str = Field(min_length=1)
    consent: str | None = None
    camera: Literal["head", "fixed"] | None = None
    factory: str | None = None
    worker: str | None = None
    delete_after: str | None = None
    facts: dict[str, str] | None = None


class Checked(BaseModel):
    who: str = Field(min_length=1)
    looked_for: list[str]


class Parts(BaseModel):
    names: list[str]


class Beside(BaseModel):
    """A second camera at the same workplace. later: seconds after which this recording shows what
    the other one shows at its beginning. other None: there is no second view any more."""
    who: str = Field(min_length=1)
    other: int | None = None
    later: float = 0.


class NewRepeat(Answered):
    job: str
    start: float
    ends: dict[int, float]
    who: str = Field(min_length=1)
    split: Literal["learn", "tune", "exam", "work"] = "work"
    kind: Literal["normal", "odd", "unfinished"] = "normal"
    reason: str | None = None
    round: Literal[1, 2] = 1


class Learn(BaseModel):
    method: Literal["step model", "matching", "long repeats"] | None = None  # None: as in the exam
    rounds: int = Field(300, ge=1, le=5000)
    videos: list[int] | None = None         # the ones that show this job


class Correction(BaseModel):
    seconds: float
    who: str = Field(min_length=1)


class Review(BaseModel):
    approved: bool | None = None
    kind: Literal["normal", "odd", "unfinished"] | None = None
    reason: str | None = None
    note: str | None = Field(None, max_length=300)
    setup: bool | None = None               # one of the first pieces after a change
    who: str = Field(min_length=1)


class Approval(Answered):
    who: str = Field(min_length=1)


class Setting(Approval):
    value: int | float | str | None


class Rated(Approval):
    entered: dict


class Watched(Approval):
    name: str = Field(max_length=80)
    text: str = Field(max_length=2_000_000)     # the CSV with the times


class NewLine(Approval):
    content: dict


class Paused(Approval):
    pauses: list[tuple[float, float]]


class Needs(Approval):
    learn: int
    tune: int
    exam: int
    second: int


class Settings(Approval):
    company: str | None = Field(None, max_length=80)
    lines: Literal[0, 360, 720, 1080] | None = None
    paper: Literal["", "a4", "letter"] | None = None


class NewPin(Approval):
    new: str = Field(max_length=64)          # empty: no PIN any more


class Revision(Approval):
    at: float | None = None


class NewEdge(Approval):
    step: int
    seconds: float


class Rest(Approval):
    job: str


# What the fields of a request are called on the page.
FIELDS = {"consent": say("Number of the consent"), "camera": say("Camera"),
          "factory": say("Factory code"), "worker": say("Worker code"),
          "delete_after": say("Agreed deletion date"), "path": say("Copy"),
          "who": say("Your initials"), "seconds": say("Time"), "rounds": say("Training rounds"),
          "note": say("Remark"), "round": say("Labelling"), "value": say("Value")}


def _misfit(e) -> Said:
    """One wrong field in words. pydantic says it for programmers, and only in English."""
    name = next((str(part) for part in reversed(e["loc"]) if isinstance(part, str)), "")
    field, kind, limits = FIELDS.get(name, name), e["type"], e.get("ctx", {})
    if kind == "missing" or kind == "string_too_short" or (kind.endswith("_type")
                                                           and e.get("input") is None):
        return say("{field}: this is empty", field=field)
    if kind == "string_too_long":
        return say("{field}: at most {n} letters fit here", field=field, n=limits["max_length"])
    if kind.startswith(("float", "int")):
        return say("{field}: write a number", field=field)
    return say("{field}: this does not fit here", field=field)
