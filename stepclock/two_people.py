"""Two people label the exam, each without seeing the other. The truth is the average of both.

Where they are more than half a second apart, both look again, still without the model. Every first
answer stays in the study, and how far apart people are is always measured on the first answers.
"""
import numpy as np

from .metrics.edges import match
from .repeats import Repeat
from .words import Listed, say

APART = .5          # seconds between the two answers for one edge. Above it, both look again
MOST = .3           # seconds in the median. Above it, the step sheet is not clear enough


def _side(store, job, video, round):
    """(whose labels, [(number, repeat now)], {number: repeat at first}, {number: edges}).

    Only what this person said counts. Nobody can move an edge for somebody else.
    """
    people, now, first, edges = set(), [], {}, {}
    for id_, r in store.repeats(video, job, split="exam", round=round, source="person"):
        said = {e["step"]: store.history(id_, e["step"]) for e in store.edges(id_)}
        people |= {_name(h[0]) for h in said.values()}
        said = {k: [e for e in h if _name(e) == _name(h[0])] for k, h in said.items()}
        now.append((id_, _repeat({k: h[-1]["seconds"] for k, h in said.items()}, r.kind)))
        first[id_] = _repeat({k: h[0]["seconds"] for k, h in said.items()}, r.kind)
        edges[id_] = said
    if len(people) > 1:
        raise ValueError(say("video {video}: labelling {round} has to come from one person, not "
                             "from {people}",
                             video=video, round=round, people=Listed(sorted(people), say(" and "))))
    return next(iter(people), None), now, first, edges


def _name(edge) -> str:
    return (edge["who"] or "").strip().upper()


def _repeat(times: dict[int, float], kind) -> Repeat:
    return Repeat(times[0], {k: t for k, t in times.items() if k}, kind)


def _times(r: Repeat) -> dict[int, float]:
    return {0: r.start, **r.ends}


def compare_people(store, job: str, video: int) -> dict:
    """{people, median, open, truth, alone}. The truth counts only when nothing is open."""
    a, one, first_a, said_a = _side(store, job, video, 1)
    b, two, first_b, said_b = _side(store, job, video, 2)
    if not one or not two:
        raise ValueError(say("video {video} of {job}: a second person has to label the exam too",
                             video=video, job=job))
    if a == b or not a or not b:
        raise ValueError(say("video {video} of {job}: the two labellings must come from two "
                             "different people, with their initials", video=video, job=job))
    pairs = {j: i for i, j in match([r for _, r in two], [r for _, r in one])}
    todo: list[dict] = []
    truth, gaps = [], []

    def alone(id_, r):
        if r.kind == "normal":
            todo.append({"why": say("only one person has this repeat"), "at": r.start})
        truth.append((id_, r))      # an odd one is neither a hit nor a false alarm, so keep it

    for j, (id_a, x) in enumerate(one):
        if j not in pairs:
            alone(id_a, x)
            continue
        id_b, y = two[pairs[j]]
        fx, fy = _times(first_a[id_a]), _times(first_b[id_b])
        gaps += [abs(fx[k] - fy[k]) for k in fx.keys() & fy.keys()]
        if x.kind != y.kind:
            odd = "odd" in (x.kind, y.kind)
            todo.append({"why": say("one says odd") if odd else say("one says unfinished"),
                         "at": x.start})
        tx, ty = _times(x), _times(y)
        todo += [{"why": say("only one person has this step"), "at": (tx | ty)[k], "step": k}
                 for k in sorted(tx.keys() ^ ty.keys())]
        both = sorted(tx.keys() & ty.keys())
        for k in both:
            sides = {1: said_a[id_a][k], 2: said_b[id_b][k]}
            looked = [n for n, said in sides.items() if len(said) > 1]
            if abs(tx[k] - ty[k]) > APART and len(looked) < 2:
                todo.append({"why": say("more than {apart} s apart", apart=APART),
                             "at": (tx[k] + ty[k]) / 2, "step": k, "looked": looked,
                             "edges": {n: said[-1]["id"] for n, said in sides.items()}})
        mean = {k: (tx[k] + ty[k]) / 2 for k in both}
        truth.append((id_a, Repeat(mean.pop(0), mean, x.kind)))
    for i, (id_b, y) in enumerate(two):
        if i not in pairs.values():
            alone(id_b, y)
    return {"people": [a, b], "median": float(np.median(gaps)) if gaps else None,
            "open": sorted(todo, key=lambda o: o["at"]),
            "truth": sorted(truth, key=lambda t: t[1].start),
            "alone": {a: list(first_a.values()), b: list(first_b.values())}}


def look_again(store, job: str, video: int, round: int) -> dict:
    """The places for one of the two. It says where to look, and not what anybody answered."""
    try:
        r = compare_people(store, job, video)
    except (ValueError, KeyError):
        return {"places": [], "median": None}       # not labelled by two people yet
    return {"median": r["median"], "places": [
        {"at": int(o["at"]), "step": o.get("step"), "why": o["why"],
         "edge": o.get("edges", {}).get(round)}
        for o in r["open"] if round not in o.get("looked", ())]}
