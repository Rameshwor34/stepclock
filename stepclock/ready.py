"""Is everything there for the one-time exam? The exam cannot be taken back, so look first."""
import functools
import math

import numpy as np

from .footage import shared
from .metrics.edges import match
from .words import Listed, say

NEED = {"learn": 10, "tune": 5, "exam": 20, "second": 10}
LEAST = {"learn": 3, "tune": 3, "exam": 8, "second": 5}      # below that a result says nothing
MOST_WOBBLE = .3        # seconds between your two labellings, in the median


def needs(work, job: str) -> dict[str, int]:
    """How many repeats the first test of this job wants. Rare work may need fewer."""
    return NEED | (work.store.setting(f"needs:{job}") or {})


def change_needs(work, job: str, entered: dict, who: str) -> dict[str, int]:
    work.store.job(job)
    if set(entered) != set(NEED) or any(isinstance(v, bool) or not isinstance(v, int)
                                        or not LEAST[k] <= v <= 500 for k, v in entered.items()):
        raise ValueError(say("write whole numbers: at least {learn} for learning, {tune} for "
                             "tuning, {exam} for the exam and {second} for the second labelling",
                             **LEAST))
    work.store.change_setting(f"needs:{job}", entered, who)
    return needs(work, job)


@functools.lru_cache(maxsize=256)
def _shared(a, b, changed) -> float:
    return shared(np.load(a), np.load(b))


def _copies(work, part) -> list[str]:
    """Exam clips that show the same footage as a clip for learning or tuning."""
    out: list[str] = []
    for v in part["exam"]:
        for other in sorted((part["learn"].keys() | part["tune"].keys()) - {v}):
            files = work.feature_file(other), work.feature_file(v)
            if all(f.exists() for f in files):
                s = _shared(*files, tuple(f.stat().st_mtime_ns for f in files))
                if s:
                    out.append(say("video {a} and video {b} share {s:.0f} seconds", a=v, b=other,
                                   s=float(s)))
    return out


def _count(rows, name, have, need, tell):
    text = (say("{have} of {need}", have=have, need=need) if have >= need else
            say("{have} of {need}. {todo}", have=have, need=need, todo=tell))
    rows.append({"id": str(name), "name": name, "have": have, "need": need, "ok": have >= need,
                 "tell": text})


def _check(rows, name, ok, tell):
    rows.append({"id": str(name), "name": name, "ok": ok, "tell": say("yes") if ok else tell})


def ready(work, job: str) -> dict:
    """Everything the first test needs, in the order to do it, and what comes next."""
    from .app.db import as_repeat
    from .exam import allowed, minutes
    need = needs(work, job)
    store, sheet = work.store, work.store.job(job)
    part: dict[str, dict[int, list]] = {s: {} for s in ("learn", "tune", "exam")}
    second: dict[int, list] = {}
    for row in store.rows(None, job, round=None, source="person"):      # one question for all
        if row["round"] == 1 and row["split"] in part:
            part[row["split"]].setdefault(row["video"], []).append(as_repeat(row))
        elif row["round"] == 2 and row["split"] == "exam":
            second.setdefault(row["video"], []).append(as_repeat(row))
    normal = {s: sum(r.kind == "normal" for rs in videos.values() for r in rs)
              for s, videos in part.items()}
    twice = sum(len(match(second.get(v, []), rs)) for v, rs in part["exam"].items())

    rows: list[dict] = []
    _count(rows, say("Learning"), normal["learn"], need["learn"],
           say("Label more repeats for learning"))
    _count(rows, say("Tuning"), normal["tune"], need["tune"],
           say("Label more repeats for tuning"))
    _count(rows, say("Exam"), normal["exam"], need["exam"],
           say("Label repeats from a later clip for the exam. Do not press Learn before that"))
    _count(rows, say("Exam, second labelling"), twice, need["second"],
           say("A day later, choose second labelling and label the same stretch again"))

    noise = store.noise_floor(job)
    if noise is not None:
        _check(rows, say("Your two labellings agree"), noise <= MOST_WOBBLE,
               say("They differ by {noise:.2f} s in the median, more than {most} s. Make the "
                   "end cues clearer with Change steps, then label again", noise=noise,
                   most=MOST_WOBBLE))
    late = store.exam_seen_by_a_model(job)
    _check(rows, say("Exam labelled before a model timed the clip"), not late,
           say("{n} exam repeats were labelled or moved after a model had timed their clip. "
               "Label new ones on a clip that you add now", n=len(late)))
    mixed = [v for v, rs in part["exam"].items() for s in ("learn", "tune")
             if v in part[s] and min(r.start for r in rs) < max(r.end for r in part[s][v])]
    _check(rows, say("Exam comes later in its video"), not mixed,
           say("In video {videos} the exam repeats must come after the ones for learning and "
               "tuning", videos=Listed(sorted(set(mixed)))))
    copies = _copies(work, part)
    _check(rows, say("Exam shows other footage than learning and tuning"), not copies,
           say("The same footage is in both: {copies}. Label exam repeats on another clip",
               copies=Listed(copies)))
    used = sorted(set().union(*part.values()))
    missing = [str(v) for v in used if not work.feature_file(v).exists()]
    _check(rows, say("Features are ready"), bool(used) and not missing,
           say("Make the features of video {videos}", videos=Listed(missing)) if missing
           else say("Label first"))
    spent = minutes([{s: part[s].get(v, []) for s in ("learn", "tune")} for v in used],
                    "learn", "tune")
    most = allowed([r for s in ("learn", "tune", "exam") for rs in part[s].values() for r in rs])
    _check(rows, say("At most {most:.0f} minutes labelled to learn and tune", most=most),
           spent <= most,
           say("It is {spent:.0f} minutes, so this row cannot pass any more", spent=spent))

    exam_ids = {i for i, _ in store.repeats(None, job, split="exam")}
    opened = any(exam_ids & set(r["labels"]) for r in store.runs(job)
                 if r["kind"] == "exam" and not store.unfinished(r))
    first = next((r for r in rows if not r["ok"]), None)
    if opened:
        next_step = say("This exam was opened already. Its report is in the runs folder")
    elif first:
        next_step = say("{name}: {tell}", name=first["name"], tell=first["tell"])
    else:
        next_step = say("Everything is there. Open the exam")
    return {"job": job, "version": sheet.version, "rows": rows, "opened": opened,
            "ready": first is None and not opened, "next": next_step,
            "needs": need, "fewer": any(need[k] < NEED[k] for k in NEED),
            "again": _again(part["exam"], need["second"]) if normal["exam"] >= need["exam"] > 0
            and twice < need["second"] else []}


def _again(exam: dict, second: int) -> list[tuple[int, int, int]]:
    """Where to label a second time: (video, from, to). Rounded to 5 s, so no edge is given away."""
    out, left = [], second
    for v, rs in sorted(exam.items()):
        rs = [r for r in sorted(rs, key=lambda r: r.start) if r.kind == "normal"][:left]
        if rs:
            out.append((v, 5 * math.floor(rs[0].start / 5), 5 * math.ceil(rs[-1].end / 5)))
            left -= len(rs)
    return out
