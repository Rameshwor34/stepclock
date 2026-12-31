"""The step sheet: what the steps of a job are and where each one ends.

One sheet is one row of steps after each other. Work that runs at the same time gets a sheet of its
own, a lane: a machine, the other hand or a second person. It names the job that it runs beside. A
usual other order of the same steps is a variant, and it names the job whose steps it shares.
"""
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
    times: int = 1                  # done so many times in a row, such as four screws
    after: tuple[int, ...] = ()     # steps that have to be done before, for the line
    short: str = ""                 # for narrow tables

    @property
    def label(self) -> str:
        return self.short or self.name


@dataclass(frozen=True)
class JobSheet:
    job: str
    version: int
    repeat_starts: str
    steps: tuple[Step, ...]
    odd_when: tuple[str, ...] = field(default=())
    beside: str = ""                # the job that this lane runs beside
    lane: str = ""                  # who or what does this lane
    variant_of: str = ""            # the job that has the same steps in another order

    @property
    def required(self) -> set[int]:
        return {s.id for s in self.steps if not s.may_skip}

    @property
    def names(self) -> dict[int, str]:
        return {s.id: s.name for s in self.steps}

    def as_dict(self) -> dict:
        """Without what was left out, so that a sheet of an older version stays the same text."""
        usual = Step(0, "", "")
        steps = [{k: list(v) if isinstance(v, tuple) else v for k, v in vars(s).items()
                  if k in ("id", "name", "ends", "may_skip") or v != getattr(usual, k)}
                 for s in self.steps]
        return {"job": self.job, "version": self.version, "repeat_starts": self.repeat_starts,
                "steps": steps, "odd_when": list(self.odd_when),
                **{k: getattr(self, k) for k in ("beside", "lane", "variant_of")
                   if getattr(self, k)}}


def _step(s) -> Step:
    if not isinstance(s, dict) or not isinstance(s.get("may_skip", False), bool):
        raise SheetError(say("write each step with id, name and ends. may_skip is true or false"))
    times, after = s.get("times", 1), s.get("after") or ()
    if type(times) is not int or not 1 <= times <= 1000:
        raise SheetError(say("times is a whole number: how often this is done in a row"))
    if not isinstance(after, list | tuple) or not all(type(k) is int for k in after):
        raise SheetError(say("after is a list with the numbers of steps that come before"))
    return Step(s.get("id", 0), str(s.get("name") or "").strip(), str(s.get("ends") or "").strip(),
                s.get("may_skip", False), times, tuple(sorted(set(after))),
                str(s.get("short") or "").strip())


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
        if any(not 1 <= k < s.id for k in s.after):
            raise SheetError(say("step {id} can only come after steps with a lower number",
                                 id=s.id))
    if all(s.may_skip for s in steps):
        raise SheetError(say("at least one step has to be there in every repeat"))
    if not str(d.get("repeat_starts") or "").strip():
        raise SheetError(say("repeat_starts must say what you see when a repeat begins"))
    beside, variant = str(d.get("beside") or ""), str(d.get("variant_of") or "")
    if d["job"] in (beside, variant) or beside and variant:
        raise SheetError(say("a job is a lane or a variant of one other job"))
    if beside and not str(d.get("lane") or "").strip():
        raise SheetError(say("a lane needs a name, such as machine, left hand or second person"))
    odd = d.get("odd_when") or ()
    return JobSheet(str(d["job"]), d["version"], d["repeat_starts"], steps,
                    (odd,) if isinstance(odd, str) else tuple(odd),
                    beside, str(d.get("lane") or "").strip(), variant)


def load(path) -> JobSheet:
    try:
        return parse(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
    except yaml.YAMLError as e:
        raise SheetError(say("{name} is not written as a step sheet: {e}",
                             name=Path(path).name, e=e)) from e
