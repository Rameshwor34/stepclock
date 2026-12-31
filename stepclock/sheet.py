"""The step sheet: what the steps of a job are and where each one ends."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .words import say


class SheetError(ValueError):
    pass


@dataclass(frozen=True)
class Step:
    id: int
    name: str
    ends: str
    may_skip: bool = False


@dataclass(frozen=True)
class JobSheet:
    job: str
    version: int
    repeat_starts: str
    steps: tuple[Step, ...]
    odd_when: tuple[str, ...] = field(default=())

    @property
    def required(self) -> set[int]:
        return {s.id for s in self.steps if not s.may_skip}

    @property
    def names(self) -> dict[int, str]:
        return {s.id: s.name for s in self.steps}

    def as_dict(self) -> dict:
        return {"job": self.job, "version": self.version, "repeat_starts": self.repeat_starts,
                "steps": [vars(s) for s in self.steps], "odd_when": list(self.odd_when)}


def _step(s) -> Step:
    if not isinstance(s, dict) or not isinstance(s.get("may_skip", False), bool):
        raise SheetError(say("write each step with id, name and ends. may_skip is true or false"))
    return Step(s.get("id", 0), str(s.get("name") or "").strip(), str(s.get("ends") or "").strip(),
                s.get("may_skip", False))


def parse(d: dict) -> JobSheet:
    if not isinstance(d, dict):
        raise SheetError(say("a step sheet has the lines job, version, repeat_starts and steps"))
    if not re.fullmatch(r"[a-z0-9_]+", str(d.get("job", ""))):
        raise SheetError(say("job must be a short name in small letters, digits and _"))
    if type(d.get("version")) is not int or d["version"] < 1:
        raise SheetError(say("version must be a whole number from 1 up"))
    if not d.get("steps") or not isinstance(d["steps"], list | tuple):
        raise SheetError(say("the sheet needs a list with at least one step"))
    steps = tuple(map(_step, d["steps"]))
    if [s.id for s in steps] != list(range(1, len(steps) + 1)):
        raise SheetError(say("number the steps 1, 2, 3 and so on, in the order they happen"))
    for s in steps:
        if not s.name or not s.ends:
            raise SheetError(say("step {id} needs a name, and 'ends' with something you can see",
                                 id=s.id))
    if all(s.may_skip for s in steps):
        raise SheetError(say("at least one step has to be there in every repeat"))
    if not str(d.get("repeat_starts") or "").strip():
        raise SheetError(say("repeat_starts must say what you see when a repeat begins"))
    odd = d.get("odd_when") or ()
    return JobSheet(str(d["job"]), d["version"], d["repeat_starts"], steps,
                    (odd,) if isinstance(odd, str) else tuple(odd))


def load(path) -> JobSheet:
    try:
        return parse(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
    except yaml.YAMLError as e:
        raise SheetError(say("{name} is not written as a step sheet: {e}",
                             name=Path(path).name, e=e)) from e
