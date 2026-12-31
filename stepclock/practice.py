"""What an engineer adds to the observed times, step by step: rating, allowance, how often.

The rules are those of work study. A rating compares the pace seen with the normal pace, which is
1.00. A machine sets its own pace, so its steps get no rating. A step that does not happen in every
repeat counts for its share only. The allowance is added to the rated time. Nothing here is ever
computed from the video: a person enters it, and the sheet says who. The same person also chooses
how the study counts: how sure the ranges are, which middle of the times is used, and which unit.
"""
import math
from dataclasses import dataclass, field, replace
from typing import Any

from .sheet import JobSheet
from .words import day, say

NOBODY = say("Nobody has entered a rating or an allowance yet. {rating:.2f} and 12% are "
             "placeholders", rating=1.)
VALUES = {"adds value": say("Adds value"), "needed": say("Needed, adds no value"),
          "waste": say("Waste")}
BY = {"hand": say("hand"), "walking": say("walking"), "waiting": say("waiting"),
      "machine": say("machine")}
PACED = ("hand", "walking")         # a person sets the pace, so only these are rated
PARTS = {"personal": say("personal needs"), "fatigue": say("fatigue"), "delay": say("delays"),
         "other": say("anything else")}
MIDDLES = {"mean": say("the mean"), "median": say("the median"),
           "trimmed": say("the mean without the slowest and the fastest tenth")}
SURE = (.9, .95, .99)
UNITS = {"s": 1., "min": 60., "min/100": .6, "TMU": .036}       # seconds in one of them
FACTS = {"number": say("Study number"), "department": say("Department"),
         "part": say("Part number"), "operation": say("Operation or part"),
         "workplace": say("Workplace and machine"),
         "conditions": say("Conditions and tools"), "filmed": say("Filmed on"),
         "allowance_from": say("Where the allowance comes from"),
         "between": say("What happens between the repeats")}


@dataclass(frozen=True)
class Rule:
    rating: float = 1.0
    allowance: float = .12
    by: str = "hand"                # or one of the others in BY
    every: float | None = None      # once in so many repeats. None: as often as in the video
    value: str = ""

    @property
    def weight(self) -> float:
        return self.rating * (1 + self.allowance)


@dataclass(frozen=True)
class Extra:
    """Work of another job that comes once in many pieces, such as a new box. The numbers are the
    ones of the day it was entered, so a later change there does not move this standard time."""
    job: str
    pieces: float
    seconds: float
    range: float | None = None
    version: int = 1
    approved: str | None = None


@dataclass(frozen=True)
class Practice:
    steps: dict[int, Rule] = field(default_factory=dict)
    pieces: float = 1               # finished in one repeat
    unit: str = ""                  # what is counted, if it is not pieces: metres, kilograms
    facts: dict[str, str] = field(default_factory=dict)
    who: str | None = None
    made: str | None = None
    parts: dict[str, float] = field(default_factory=dict)       # what the allowance is made of
    videos: dict[int, dict[int, float]] = field(default_factory=dict)   # {video: {step: rating}}
    extra: tuple[Extra, ...] = ()
    unsure: float = 0.              # the rating may be off by this share
    confidence: float = .95
    within: float = .05
    middle: str = "mean"
    time_unit: str = "s"
    takt: float | None = None       # seconds between two pieces, if the customer sets it

    def rule(self, step: int) -> Rule:
        return self.steps.get(step, Rule())

    def rating(self, step: int, video: int | None) -> float:
        """The rating of one step in one video. Without its own, the one of the step holds."""
        return self.videos.get(video or 0, {}).get(step, self.rule(step).rating)

    @property
    def added(self) -> float:
        """Seconds for one repeat from the work that comes once in many pieces."""
        return sum(e.seconds * self.pieces / e.pieces for e in self.extra)

    def by(self, who, made) -> "Practice":
        return replace(self, who=who, made=made)

    def as_dict(self) -> dict:
        out = {"steps": {str(k): vars(r) for k, r in sorted(self.steps.items())},
               "pieces": self.pieces, "facts": self.facts}
        usual = Practice()
        more = {k: getattr(self, k) for k in ("unit", "parts", "unsure", "confidence", "within",
                                              "middle", "time_unit", "takt")
                if getattr(self, k) != getattr(usual, k)}
        if self.videos:
            more["videos"] = {str(v): {str(k): x for k, x in one.items()}
                              for v, one in sorted(self.videos.items())}
        if self.extra:
            more["extra"] = [vars(e) for e in self.extra]
        return out | more

    def to_fill_in(self, sheet: JobSheet) -> dict:
        """As as_dict, with an empty place wherever a person still has to decide."""
        steps = {str(s.id): vars(self.rule(s.id)) for s in sheet.steps}
        if not self.who:
            steps = {k: r | {"rating": None, "allowance": None} for k, r in steps.items()}
        return self.as_dict() | {"steps": steps}

    @property
    def said(self) -> str:
        return say("{who} on {day}", who=self.who, day=day(self.made)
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
    if rule.by not in BY:
        raise ValueError(say("{what}it is done by one of: {these}", what=what,
                             these=", ".join(BY)))
    rating = _number(rule.rating, .3, 2, say("{what}write the rating as 1.10 for 110%. It must lie "
                                             "between 0.30 and 2.00", what=what))
    if rule.by not in PACED and rating != 1:
        raise ValueError(say("{what}nobody sets the pace here, so the rating stays 1.00",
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
                rule.get("rating") is None and rule.get("by", "hand") in PACED)):
            out.append(s.name)
    return out


def _parts(d) -> dict[str, float]:
    """The allowance in its parts, so that somebody can check later how it was made up."""
    given = d.get("parts") or {}
    if not isinstance(given, dict) or set(given) - set(PARTS):
        raise ValueError(say("the allowance is made of: {these}", these=", ".join(PARTS)))
    return {k: _number(v, 0, 1, say("write each part of the allowance as 0.05 for 5%"))
            for k, v in given.items() if v}


def _by_video(d, sheet: JobSheet, rules) -> dict[int, dict[int, float]]:
    """{video: {step: rating}}: a fast and a slow worker are not rated alike."""
    out: dict[int, dict[int, float]] = {}
    given = d.get("videos") or {}
    if not isinstance(given, dict) or not all(isinstance(one, dict) for one in given.values()):
        raise ValueError(say("write the ratings of a video by the number of the step"))
    for video, one in given.items():
        for k, rating in one.items():
            if rating is None:
                continue
            step = next((s for s in sheet.steps if str(s.id) == str(k)), None)
            if step is None:
                raise ValueError(say("{job} has no step {k}", job=sheet.job, k=k))
            if rules[step.id].by not in PACED:
                continue
            out.setdefault(int(video), {})[step.id] = _number(rating, .3, 2, say(
                "video {video}, {name}: write the rating as 1.10 for 110%. It must lie between "
                "0.30 and 2.00", video=video, name=step.name))
    return out


def _extra(d) -> tuple[Extra, ...]:
    words = say("write added work as the job, and once in how many pieces")
    given = d.get("extra") or ()
    if not isinstance(given, list | tuple) or not all(
            isinstance(e, dict) and set(e) <= set(vars(Extra("", 1, 1))) and e.get("job")
            for e in given):
        raise ValueError(words)
    return tuple(Extra(str(e["job"]), _number(e.get("pieces"), 1e-6, 1e9, words),
                       _number(e.get("seconds"), 0, 1e6, words), e.get("range"),
                       e.get("version", 1), e.get("approved")) for e in given)


def _one_of(d, name, these, usual):
    value = d.get(name) or usual
    if value not in these:
        raise ValueError(say("{name} is one of: {values}", name=name,
                             values=", ".join(map(str, these))))
    return value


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
    if parts := _parts(d):          # the sum stands wherever nobody wrote another allowance
        given = {k: r | {"allowance": round(sum(parts.values()), 6)}
                 if isinstance(r, dict) and r.get("allowance") is None else r
                 for k, r in given.items()}
    if everything and (open_ := _not_judged({"steps": given}, sheet)):
        raise ValueError(say("enter a rating and an allowance for each step, also if it is the "
                             "normal pace. Still open: {steps}", steps=", ".join(open_)))
    pieces = _number(d.get("pieces", 1), 1e-6, 1e6, say(
        "pieces must be a number above 0: how many one repeat finishes"))
    facts = d.get("facts") or {}
    if not isinstance(facts, dict) or set(facts) - set(FACTS):
        raise ValueError(say("facts can be: {these}, and not {those}", these=", ".join(FACTS),
                             those=", ".join(sorted(set(facts) - set(FACTS))))
                         if isinstance(facts, dict) else say("facts needs a name for each line"))
    rules = {s.id: _rule(s, given.get(k) or {}) for k, s in known.items()}
    videos = _by_video(d, sheet, rules)
    middle = _one_of(d, "middle", MIDDLES, "mean")
    if videos and middle != "mean":
        raise ValueError(say("ratings for single videos go together with the mean only"))
    return Practice(
        rules, int(pieces) if pieces == int(pieces) else pieces,
        facts={k: str(v).strip()[:300] for k, v in facts.items() if str(v or "").strip()},
        unit=str(d.get("unit") or "").strip()[:40], parts=parts, videos=videos, extra=_extra(d),
        unsure=_number(d.get("unsure") or 0, 0, .5, say(
            "write how far the rating may be off as 0.05 for 5%, at most 0.50")),
        confidence=_one_of(d, "confidence", SURE, .95),
        within=_number(d.get("within") or .05, .005, .5, say(
            "write how exact the mean has to be as 0.05 for 5%")),
        middle=middle, time_unit=_one_of(d, "time_unit", UNITS, "s"),
        takt=_number(d["takt"], .01, 1e6, say("the takt is a number of seconds above 0"))
        if d.get("takt") else None)


def outputs(standard: float | None, practice: Practice, steps) -> dict:
    """What a planner asks for: minutes for a piece, pieces in an hour, and where the time goes."""
    if not standard:
        return {"minutes_per_piece": None, "pieces_per_hour": None, "value": {}}
    all_ = standard + practice.added
    split: dict[str, float] = {}
    for s in steps:
        name = practice.rule(s["id"]).value or "not said"
        split[name] = split.get(name, 0) + (s["standard"] or 0) / all_
    if practice.extra:
        split["needed"] = split.get("needed", 0) + practice.added / all_
    return {"minutes_per_piece": all_ / 60 / practice.pieces,
            "pieces_per_hour": 3600 * practice.pieces / all_,
            "value": split if set(split) - {"not said"} and any(
                r.value for r in practice.steps.values()) else {}}
