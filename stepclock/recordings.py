"""What is known about the recordings behind a study, and what a careful reader would ask."""
from datetime import date

import numpy as np

from .metrics.timing import trend, unusual
from .times import Case, Study
from .words import Listed, Said, say

ENOUGH = 5          # people, before the times say something about workers who were not filmed
EXPERIENCE = {"month": say("less than a month"), "year": say("up to a year"),
              "more": say("longer than a year")}
CONDITIONS = {"day": say("Filmed on"), "shift": say("Shift"), "tool": say("Tool"),
              "light": say("Light"), "batch": say("Batch or material"),
              "experience": say("How long the person has done this job")}


def described(given: dict) -> dict:
    """Check what somebody wrote about a video. Empty fields are left out."""
    out = {k: str(v).strip()[:80] for k, v in given.items() if str(v or "").strip()}
    if extra := set(out) - set(CONDITIONS):
        raise ValueError(say("{name} is not known here", name=sorted(extra)[0]))
    if "experience" in out and out["experience"] not in EXPERIENCE:
        raise ValueError(say("experience is one of: {these}", these=", ".join(EXPERIENCE)))
    if "day" in out:
        try:
            date.fromisoformat(out["day"])
        except ValueError as e:
            raise ValueError(say("write the day as 2026-12-31")) from e
    return out


def said_of(videos: list[dict]) -> list[tuple[Said, object]]:
    """The conditions of these videos, one line for each field that somebody filled in."""
    out: list[tuple[Said, object]] = []
    for key, name in CONDITIONS.items():
        values = sorted({v["facts"].get(key) for v in videos} - {None, ""})
        if values:
            out.append((name, Listed([EXPERIENCE.get(v, v) for v in values])))
    return out


def recorded(st: Study, all_: list[Case], videos: list[dict]) -> list[tuple[Said, object]]:
    """Lines for the method sheet about where the times come from."""
    if not st.normal:
        return []
    used = [v for v in videos if v["id"] in set(st.videos)]
    out: list[tuple[Said, object]] = [(say("The repeats come from"), say(
        "videos: {videos}, people: {people}, minutes of work: {minutes:.0f}",
        videos=len(set(st.videos)), people=len(set(st.people)),
        minutes=sum(r.end - r.start for r in st.normal) / 60)), *said_of(used)]
    if gaps := pauses(all_):
        busy = sum(c.repeat.end - c.repeat.start for c in all_)
        out.append((say("Between the repeats"), say(
            "pauses: {n}, {x:.1f} s on average, together {share:.0f}% of the time. They are not "
            "in the standard time", n=len(gaps), x=float(np.mean(gaps)),
            share=100 * sum(gaps) / (busy + sum(gaps)))))
    return out


def few_people(n: int) -> Said:
    if n == 1:
        return say("One person was filmed, so do not use as a target.")
    return say("Only {n} people were filmed. The times hold for them. For any other worker they "
               "are uncertain, so do not use them as a target.", n=n)


def pauses(all_: list[Case]) -> list[float]:
    """Seconds between repeats that follow each other. A long stretch between two of them says
    nothing, because nobody may have labelled what happened there."""
    out = []
    usual = [c.repeat.end - c.repeat.start for c in all_ if c.repeat.kind == "normal"]
    limit = float(np.median(usual)) if usual else 0.
    for v in {c.video for c in all_}:
        mine = sorted((c.repeat for c in all_ if c.video == v), key=lambda r: r.start)
        out += [b.start - a.end for a, b in zip(mine, mine[1:]) if .2 < b.start - a.end < limit]
    return out


def hints(st: Study, all_: list[Case], filmed: dict[int, dict]) -> list[Said]:
    """What a careful reader would ask about these recordings.

    filmed: {video: its facts}, with day, hour and experience where somebody entered them.
    """
    out: list[Said] = []
    if not st.normal:
        return out
    used = sorted(set(st.videos))
    days = {filmed.get(v, {}).get("day") for v in used} - {None, ""}
    long = sum(max(r.end for r, w in zip(st.normal, st.videos) if w == v)
               - min(r.start for r, w in zip(st.normal, st.videos) if w == v) for v in used) / 60
    if len(days) < 2 and (len(used) == 1 or days):
        out.append(say("All repeats come from one day, from {minutes:.0f} min of video. Tiredness "
                       "and the time of day are not in them. Film at other hours and on other days",
                       minutes=max(1., long)))
    new = [v for v in used if filmed.get(v, {}).get("experience") == "month"]
    if new:
        out.append(say("Video {videos} shows somebody who has done this job for less than a "
                       "month. A rating assumes a trained worker",
                       videos=", ".join(map(str, new))))
    totals = [r.end - r.start for r in st.normal]
    change = trend([r.start for r in st.normal], totals, st.videos or [0] * len(totals),
                   st.practice.confidence)
    if change and change["certain"] and abs(change["change"]) > .02 * float(np.mean(totals)):
        words = (say("The work got slower during a recording: {x:.1f} s for one repeat, give or "
                     "take {off:.1f}", x=change["change"], off=change["range"])
                 if change["change"] > 0 else
                 say("The work got faster during a recording: {x:.1f} s for one repeat, give or "
                     "take {off:.1f}", x=-change["change"], off=change["range"]))
        out.append(words)
    odd = sum(len(unusual(st.seen(s.id))) for s in st.sheet.steps)
    if odd:
        out.append(say("Times that lie far from the usual time of their step: {n}. They are in the "
                       "means. Look at them once more", n=odd))
    return out
