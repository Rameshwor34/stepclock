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
from .words import say

NOBODY = say("Nobody has entered a rating or an allowance yet. {rating:.2f} and 12% are "
             "placeholders", rating=1.)
VALUES = {"adds value": say("Adds value"), "needed": say("Needed, adds no value"),
          "waste": say("Waste")}
BY = {"hand": say("hand"), "machine": say("machine")}
FACTS = {"operation": say("Operation or part"), "workplace": say("Workplace and machine"),
         "conditions": say("Conditions and tools"), "filmed": say("Filmed on"),
         "allowance_from": say("Where the allowance comes from")}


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

    def to_fill_in(self, sheet: JobSheet) -> dict:
        """As as_dict, with an empty place wherever a person still has to decide."""
        steps = {str(s.id): vars(self.rule(s.id)) for s in sheet.steps}
        if not self.who:
            steps = {k: r | {"rating": None, "allowance": None} for k, r in steps.items()}
        return self.as_dict() | {"steps": steps}

    @property
    def said(self) -> str:
        return say("{who} on {day}", who=self.who, day=(self.made or "")[:10]
                   ) if self.who else NOBODY


def _number(value, low, high, words) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) \
            or not low <= value <= high:
        raise ValueError(words)
    return float(value)


def _rule(step, given) -> Rule:
    what = say("step {id}, {name}: ", id=step.id, name=step.name)
    if not isinstance(given, dict):
        raise ValueError(say("steps needs a rating and an allowance for each step number"))
    if extra := set(given) - set(vars(Rule())):
        raise ValueError(say("{what}{name} is not known here",
                             what=what, name=sorted(map(str, extra))[0]))
    rule = Rule(**{k: v for k, v in given.items() if v is not None})
    if rule.by not in ("hand", "machine"):
        raise ValueError(say("{what}it is done by hand or machine", what=what))
    rating = _number(rule.rating, .3, 2, say("{what}write the rating as 1.10 for 110%. It must lie "
                                             "between 0.30 and 2.00", what=what))
    if rule.by == "machine" and rating != 1:
        raise ValueError(say("{what}a machine sets the pace here, so the rating stays 1.00",
                             what=what))
    allowance = _number(rule.allowance, 0, 1, say("{what}write the allowance as 0.12 for 12%. It "
                                                  "must lie between 0 and 1", what=what))
    every = rule.every
    if every is not None:
        if not step.may_skip:
            raise ValueError(say("{what}it is part of every repeat. Only an optional step can "
                                 "happen now and then", what=what))
        every = _number(every, 1, 1e6, say("{what}once in how many repeats? Write 1 or more",
                                           what=what))
    if rule.value and rule.value not in VALUES:
        raise ValueError(say("{what}the value is one of: {values}",
                             what=what, values=", ".join(VALUES)))
    return Rule(rating, allowance, rule.by, every, rule.value)


def _not_judged(d, sheet: JobSheet) -> list[str]:
    """Steps where nobody wrote a rating or an allowance. Silence is no judgement."""
    given = {str(k): v for k, v in (d.get("steps") or {}).items()}
    out = []
    for s in sheet.steps:
        rule = given.get(str(s.id)) or {}
        if isinstance(rule, dict) and (rule.get("allowance") is None or (
                rule.get("rating") is None and rule.get("by") != "machine")):
            out.append(s.name)
    return out


def parse(d: Any, sheet: JobSheet, everything=False) -> Practice:
    """Check what a person entered. Everything that is left out keeps its placeholder.

    everything: a person is saving this now, so nothing may be left out.
    """
    if not isinstance(d, dict) or not isinstance(d.get("steps") or {}, dict):
        raise ValueError(say("write it as steps, pieces and facts, with the steps by their number"))
    known = {str(s.id): s for s in sheet.steps}
    given = {str(k): v for k, v in (d.get("steps") or {}).items()}
    for k in given:
        if k not in known:
            raise ValueError(say("{job} has no step {k}", job=sheet.job, k=k))
    if everything and (open_ := _not_judged(d, sheet)):
        raise ValueError(say("enter a rating and an allowance for each step, also if it is the "
                             "normal pace. Still open: {steps}", steps=", ".join(open_)))
    pieces = d.get("pieces", 1)
    if type(pieces) is not int or not 1 <= pieces <= 10_000:
        raise ValueError(say("pieces must be a whole number: how many one repeat finishes"))
    facts = d.get("facts") or {}
    if not isinstance(facts, dict) or set(facts) - set(FACTS):
        raise ValueError(say("facts can be: {these}, and not {those}", these=", ".join(FACTS),
                             those=", ".join(sorted(set(facts) - set(FACTS))))
                         if isinstance(facts, dict) else say("facts needs a name for each line"))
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
