"""What an engineer adds to the observed times, step by step: rating, allowance, how often.

The rules are those of work study. A rating compares the pace seen with the normal pace, which is
1.00. A machine sets its own pace, so its steps get no rating. A step that does not happen in every
repeat counts for its share only. The allowance is added to the rated time. Nothing here is ever
computed from the video: a person enters it, and the sheet says who.
"""
import math
from dataclasses import dataclass, field, replace
from typing import Any

from .sheet import JobSheet

NOBODY = "Nobody has entered a rating or an allowance yet. 1.00 and 12% are placeholders"
VALUES = {"adds value": "Adds value", "needed": "Needed, adds no value", "waste": "Waste"}
FACTS = {"operation": "Operation or part", "workplace": "Workplace and machine",
         "conditions": "Conditions and tools", "filmed": "Filmed on",
         "allowance_from": "Where the allowance comes from"}


@dataclass(frozen=True)
class Rule:
    rating: float = 1.0
    allowance: float = .12
    by: str = "hand"                # or machine
    every: float | None = None      # once in so many repeats. None: as often as in the video
    value: str = ""

    @property
    def weight(self) -> float:
        return self.rating * (1 + self.allowance)


@dataclass(frozen=True)
class Practice:
    steps: dict[int, Rule] = field(default_factory=dict)
    pieces: int = 1                 # finished in one repeat
    facts: dict[str, str] = field(default_factory=dict)
    who: str | None = None
    made: str | None = None

    def rule(self, step: int) -> Rule:
        return self.steps.get(step, Rule())

    def by(self, who, made) -> "Practice":
        return replace(self, who=who, made=made)

    def as_dict(self) -> dict:
        return {"steps": {str(k): vars(r) for k, r in sorted(self.steps.items())},
                "pieces": self.pieces, "facts": self.facts}

    @property
    def said(self) -> str:
        return f"{self.who} on {(self.made or '')[:10]}" if self.who else NOBODY


def _number(value, low, high, words) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) \
            or not low <= value <= high:
        raise ValueError(words)
    return float(value)


def _rule(step, given) -> Rule:
    what = f"step {step.id}, {step.name}: "
    if not isinstance(given, dict):
        raise ValueError("steps needs a rating and an allowance for each step number")
    if extra := set(given) - set(vars(Rule())):
        raise ValueError(f"{what}{sorted(map(str, extra))[0]} is not known here")
    rule = Rule(**given)
    if rule.by not in ("hand", "machine"):
        raise ValueError(f"{what}it is done by hand or machine")
    rating = _number(rule.rating, .3, 2, f"{what}write the rating as 1.10 for 110%. It must lie "
                                         "between 0.30 and 2.00")
    if rule.by == "machine" and rating != 1:
        raise ValueError(f"{what}a machine sets the pace here, so the rating stays 1.00")
    allowance = _number(rule.allowance, 0, 1, f"{what}write the allowance as 0.12 for 12%. It must "
                                              "lie between 0 and 1")
    every = rule.every
    if every is not None:
        if not step.may_skip:
            raise ValueError(f"{what}it is part of every repeat. Only an optional step can happen "
                             "now and then")
        every = _number(every, 1, 1e6, f"{what}once in how many repeats? Write 1 or more")
    if rule.value and rule.value not in VALUES:
        raise ValueError(f"{what}the value is one of: {', '.join(VALUES)}")
    return Rule(rating, allowance, rule.by, every, rule.value)


def parse(d: Any, sheet: JobSheet) -> Practice:
    """Check what a person entered. Everything that is left out keeps its placeholder."""
    if not isinstance(d, dict) or not isinstance(d.get("steps") or {}, dict):
        raise ValueError("write it as steps, pieces and facts, with the steps by their number")
    known = {str(s.id): s for s in sheet.steps}
    given = {str(k): v for k, v in (d.get("steps") or {}).items()}
    for k in given:
        if k not in known:
            raise ValueError(f"{sheet.job} has no step {k}")
    pieces = d.get("pieces", 1)
    if type(pieces) is not int or not 1 <= pieces <= 10_000:
        raise ValueError("pieces must be a whole number: how many one repeat finishes")
    facts = d.get("facts") or {}
    if not isinstance(facts, dict) or set(facts) - set(FACTS):
        raise ValueError(f"facts can be: {', '.join(FACTS)}, and not "
                         f"{', '.join(sorted(set(facts) - set(FACTS)))}"
                         if isinstance(facts, dict) else "facts needs a name for each line")
    return Practice({s.id: _rule(s, given.get(k) or {}) for k, s in known.items()}, pieces,
                    {k: str(v).strip()[:300] for k, v in facts.items() if str(v or "").strip()})


def outputs(standard: float | None, practice: Practice, steps) -> dict:
    """What a planner asks for: minutes for a piece, pieces in an hour, and where the time goes."""
    if not standard:
        return {"minutes_per_piece": None, "pieces_per_hour": None, "value": {}}
    split: dict[str, float] = {}
    for s in steps:
        name = practice.rule(s["id"]).value or "not said"
        split[name] = split.get(name, 0) + (s["standard"] or 0) / standard
    return {"minutes_per_piece": standard / 60 / practice.pieces,
            "pieces_per_hour": 3600 * practice.pieces / standard,
            "value": split if set(split) != {"not said"} else {}}
