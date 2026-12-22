"""The step sheet: what the steps of a job are and where each one ends."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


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


def parse(d: dict) -> JobSheet:
    if not re.fullmatch(r"[a-z0-9_]+", str(d.get("job", ""))):
        raise SheetError("job must be a short name in small letters, digits and _")
    if not isinstance(d.get("version"), int) or d["version"] < 1:
        raise SheetError("version must be a whole number from 1 up")
    if not d.get("steps"):
        raise SheetError("the sheet needs at least one step")
    steps = tuple(Step(s["id"], str(s.get("name", "")).strip(), str(s.get("ends", "")).strip(),
                       bool(s.get("may_skip", False))) for s in d["steps"])
    if [s.id for s in steps] != list(range(1, len(steps) + 1)):
        raise SheetError("number the steps 1, 2, 3 and so on, in the order they happen")
    for s in steps:
        if not s.name or not s.ends:
            raise SheetError(f"step {s.id} needs a name, and 'ends' with something you can see")
    if not str(d.get("repeat_starts", "")).strip():
        raise SheetError("repeat_starts must say what you see when a repeat begins")
    return JobSheet(d["job"], d["version"], d["repeat_starts"], steps,
                    tuple(d.get("odd_when", ())))


def load(path) -> JobSheet:
    return parse(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
