"""Several jobs side by side as the stations of one line, against the takt.

The takt is the time that may pass between two finished pieces if the customer is to get enough.
A station fits only if the whole range of its time fits. Where the range crosses the takt, the
answer is that nobody can say yet, because a mean just below it proves nothing.

A station can do several jobs, each for its share of the pieces. Steps can be moved to another
station on paper, which leaves the measured study as it is. Stock between the stations is not in
here: with a buffer, a short stop of one station does not reach the next one.
"""
import json
import math
from typing import Any

import numpy as np
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.properties import PageSetupProperties

from .app.export import _safe
from .app.results import Book
from .practice import VALUES
from .words import note, say
from .words import tell as translated

KINDS = {**VALUES, "not said": say("Not said")}
FITS = {"yes": say("yes"), "no": say("no"), "cannot say": say("cannot say")}
COLORS = {"adds value": "0B6B43", "needed": "E8B65A", "waste": "B3261E", "not said": "9AA8A3"}


def _share(text, words, high=1.) -> float:
    if isinstance(text, bool) or not isinstance(text, int | float) or not 0 < text <= high:
        raise ValueError(words)
    return float(text)


def of_job(work, job: str) -> dict:
    """The approved repeats of one job, in seconds for one piece, with the parts to move."""
    s, p = work.summary(job), work.practice(job)
    total, pieces = s["total"], p.pieces
    if not total["standard"]:
        raise ValueError(say("{job} has no approved normal repeat yet", job=job))
    each = (total["standard"] + total["added"]) / pieces
    split = total["value"] or {"not said": 1.0}
    after = {x.id: x.after for x in work.store.job(job).steps}
    return {"job": job, "seconds": each, "approved": work.store.approved_by(job) and str(
                s["approved_by"]),
            "range": None if total["range"] is None else total["range"] / pieces,
            "value": {k: share * each for k, share in split.items()},
            "steps": [{"job": job, "step": x["id"], "name": x["label"], "after": after[x["id"]],
                       "seconds": x["standard"] / pieces, "value": x["value"] or "not said"}
                      for x in s["steps"] if x["standard"]]}


def station(work, job: str, people: float, label: str = "") -> dict:
    return mixed(work, [{"job": job, "share": 1.}], people, label)


def mixed(work, jobs: list[dict], people: float, label: str = "") -> dict:
    """A station. jobs: [{job, share}], where the shares of the pieces add up to 1."""
    names = ", ".join(j["job"] for j in jobs)
    if isinstance(people, bool) or not isinstance(people, int | float) or not 0 < people <= 1000:
        raise ValueError(say("{job}: how many people do this job side by side? Write a number "
                             "above 0, such as 1 or 0.5", job=names))
    words = say("{job}: the shares of the jobs at one station add up to 100%", job=names)
    shares = [_share(j.get("share", 1.), words) for j in jobs]
    if not jobs or abs(sum(shares) - 1) > 1e-6:
        raise ValueError(words)
    parts = [of_job(work, j["job"]) for j in jobs]
    value: dict[str, float] = {}
    for share, p in zip(shares, parts):
        for k, seconds in p["value"].items():
            value[k] = value.get(k, 0) + share * seconds
    return {"job": names, "label": label.strip(), "people": people,
            "seconds": sum(a * p["seconds"] for a, p in zip(shares, parts)),
            "range": None if any(p["range"] is None for p in parts)
            else math.sqrt(sum((a * p["range"]) ** 2 for a, p in zip(shares, parts))),
            "approved": ", ".join(p["approved"] for p in parts)
            if all(p["approved"] for p in parts) else None, "value": value,
            "steps": [x | {"seconds": a * x["seconds"]} for a, p in zip(shares, parts)
                      for x in p["steps"]]}


def move(stations: list[dict], moves: list[dict]) -> list[dict]:
    """Steps at other stations, on paper. moves: [{job, step, to}], to: number of the station.

    The range of a station grows with the share of the work that came, because nobody measured
    the moved step there."""
    out: list[dict[str, Any]] = [
        s | {"steps": list(s["steps"]), "value": dict(s["value"])} for s in stations]
    for m in moves:
        at = next((i for i, s in enumerate(out) for x in s["steps"]
                   if (x["job"], x["step"]) == (m["job"], m["step"])), None)
        if at is None or not 0 <= m["to"] < len(out):
            raise ValueError(say("there is no step {step} of {job} to move", step=m["step"],
                                 job=m["job"]))
        x = next(x for x in out[at]["steps"] if (x["job"], x["step"]) == (m["job"], m["step"]))
        for s, sign in ((out[at], -1), (out[m["to"]], 1)):
            before = s["seconds"]
            s["seconds"] += sign * x["seconds"]
            s["value"][x["value"]] = max(0., s["value"].get(x["value"], 0) + sign * x["seconds"])
            if sign > 0 and s["range"] is not None and before:
                s["range"] *= s["seconds"] / before
        out[at]["steps"].remove(x)
        out[m["to"]]["steps"].append(x | {"moved": True})
    if empty := [name_of(s) for s in out if s["seconds"] <= 1e-9]:
        raise ValueError(say("{station} has no work left. Take it out of the line",
                             station=empty[0]))
    where = {(x["job"], x["step"]): i for i, s in enumerate(out) for x in s["steps"]}
    for s in out:
        for x in s["steps"]:
            for before in x["after"]:
                if where.get((x["job"], before), -1) > where[x["job"], x["step"]]:
                    raise ValueError(say("{name} has to come after step {step} of {job}, and that "
                                         "is done at a later station now", name=x["name"],
                                         step=before, job=x["job"]))
    return out


def name_of(s) -> str:
    return s.get("label") or s["job"].replace("_", " ")


def takt_from(demand: float, shift: float, breaks: float = 0, available=1., good=1.) -> float:
    """Seconds between two pieces: the time in which the line can really work, over the pieces.

    demand: good pieces that are needed in one shift. shift, breaks: minutes.
    available: the share of the time without faults. good: the share of pieces without rejects.
    """
    if not (demand > 0 and shift > breaks >= 0):
        raise ValueError(say("the demand is above 0, and the shift is longer than its breaks"))
    return 60 * (shift - breaks) * available * good / demand


def how_sure(rows: list[dict], pieces: float, draws=4000) -> tuple[float, float] | None:
    """The range of the pieces in an hour. The slowest station decides, and which one that is may
    be uncertain itself, so this draws the time of every station again and again."""
    if any(s["range"] is None for s in rows):
        return None
    rng = np.random.default_rng(0)
    pace = np.max([rng.normal(s["pace"], s["range"] / 1.96 / s["people"], draws) for s in rows],
                  axis=0)
    low, high = np.quantile(pieces / np.maximum(pace, 1e-6), [.025, .975])
    return float(low), float(high)


def _fits(s, takt) -> str:
    if s["range"] is not None and s["pace"] + s["range"] / s["people"] <= takt:
        return "yes"
    if s["range"] is not None and s["pace"] - s["range"] / s["people"] > takt:
        return "no"
    return "cannot say"


def balance(stations: list[dict], takt: float | None = None, available=1., good=1.) -> dict:
    """pace: the seconds between two pieces from this station. Two people halve it."""
    if not stations:
        raise ValueError(say("name at least one station"))
    if takt is not None and not 0 < takt < math.inf:
        raise ValueError(say("the takt is a number of seconds above 0"))
    words = say("write the available time and the good pieces as shares, such as 0.9 for 90%")
    available, good = _share(available, words), _share(good, words)
    rows = [s | {"pace": s["seconds"] / s["people"]} for s in stations]
    slow = max(rows, key=lambda s: s["pace"])
    people, work = sum(s["people"] for s in rows), sum(s["seconds"] for s in rows)
    low = slow["pace"] - (slow["range"] or 0) / slow["people"]
    for s in rows:
        s["load"] = s["pace"] / (takt or slow["pace"])
        s["fits"] = _fits(s, takt) if takt else None
    best = 3600 * available * good
    return {"stations": rows, "takt": takt, "slowest": name_of(slow) if slow.get("label")
            else slow["job"], "people": people, "available": available, "good": good,
            "pieces_per_hour": best / slow["pace"], "pieces_range": how_sure(rows, best),
            "balance": work / (people * slow["pace"]),
            "least_people": math.ceil(round(work / takt, 9)) if takt else None,
            "maybe": [s.get("label") or s["job"] for s in rows if s is not slow
                      and s["pace"] + (s["range"] or 0) / s["people"] >= low],
            "drafts": [s.get("label") or s["job"] for s in rows if not s["approved"]]}


# ---- a line that is kept in the study ----
def check(content: Any) -> dict:
    """The stations, people and takt as somebody typed them."""
    words = say("a line has stations, each with jobs and people")
    if not isinstance(content, dict) or not isinstance(content.get("stations"), list) or not all(
            isinstance(s, dict) and isinstance(s.get("jobs"), list) and s["jobs"]
            and all(isinstance(j, dict) and j.get("job") for j in s["jobs"])
            for s in content["stations"]) or not content["stations"]:
        raise ValueError(words)
    return {"stations": [{"label": str(s.get("label") or "")[:60], "people": s.get("people", 1),
                          "jobs": [{"job": j["job"], "share": j.get("share", 1.)}
                                   for j in s["jobs"]]} for s in content["stations"]],
            "moves": [{"job": m["job"], "step": int(m["step"]), "to": int(m["to"])}
                      for m in content.get("moves") or ()],
            **{k: content.get(k) for k in ("takt", "demand", "shift", "breaks", "available",
                                           "good")}}


def of_content(work, content: dict) -> dict:
    c = check(content)
    available, good = c["available"] or 1., c["good"] or 1.
    takt = c["takt"] or None
    if c["demand"]:
        takt = takt_from(c["demand"], c["shift"] or 0, c["breaks"] or 0, available, good)
    stations = [mixed(work, s["jobs"], s["people"], s["label"]) for s in c["stations"]]
    return balance(move(stations, c["moves"]), takt, available, good) | {
        k: c[k] for k in ("demand", "shift", "breaks")}


def _state(work, content: dict) -> str:
    """Changes with every label, rating and step behind the times of this line."""
    return " ".join(f"{j}:{work.mark(j)}" for j in sorted(
        {j["job"] for s in content["stations"] for j in s["jobs"]}))


def lines(work) -> list[dict]:
    """The saved lines. An approval counts only while the times are the ones that were approved."""
    return [r | {"approved_by": r["approved_by"] if r["approved_by"]
                 and r["state"] == _state(work, r["content"]) else None}
            for r in work.store.lines()]


def approve(work, name: str, who: str):
    r = next((r for r in work.store.lines() if r["name"] == name), None)
    if not r:
        raise KeyError(say("no line {name}", name=name))
    work.store.approve_line(r["id"], who, _state(work, r["content"]))


def save(work, name: str, content: dict, who: str) -> int:
    """A new version of the line with this name. The older ones stay."""
    of_content(work, content)
    return work.store.add_line(name, json.dumps(check(content), ensure_ascii=False), who)


def tell(b: dict) -> str:
    lines = [f"{s.get('label') or s['job']:20} {s['people']:g} x  {s['seconds']:7.2f} s "
             f"{'' if s['range'] is None else '±' + format(s['range'], '.2f') + ' s':10} "
             f"{100 * s['load']:4.0f}%" + (f"  fits: {s['fits']}" if s["fits"] else "")
             for s in b["stations"]]
    lines += [f"The slowest: {b['slowest']}"
              + (f", or perhaps {' or '.join(b['maybe'])}" if b["maybe"] else "")
              + f". The line makes {b['pieces_per_hour']:.0f} pieces per hour at most"
              + (f", between {b['pieces_range'][0]:.0f} and {b['pieces_range'][1]:.0f}"
                 if b["pieces_range"] else "") + ".",
              f"Available time {100 * b['available']:.0f}%, good pieces {100 * b['good']:.0f}%. "
              "Stock between the stations is not in this.",
              f"Balance: {100 * b['balance']:.0f}% of the time of {b['people']:g} people is work."]
    if b["takt"]:
        lines.append(f"At a takt of {b['takt']:g} s the work needs {b['least_people']} people at "
                     "least, if it could be shared out evenly.")
    lines += [f"{job} is a draft. Nobody has approved its times." for job in b["drafts"]]
    return "\n".join(lines)


def book(b: dict, language="en") -> Book:
    """The same in Excel, with the takt in a cell that a planner can change, and a stacked chart."""
    def w(text):
        return translated(text, language)
    fits = {k: str(w(v)).replace('"', "") for k, v in FITS.items()}
    wb = Book()
    ws: Any = wb.active
    ws.title = w(say("Line"))
    bold, blue = Font(name="Calibri", bold=True), PatternFill("solid", fgColor="E8F0FE")
    head = 16
    first, last = head + 1, head + len(b["stations"])
    ws["A1"], ws["A1"].font = (_safe(b["name"]) if b.get("name") else w(say("Line balance"))
                               ), Font(name="Calibri", bold=True, size=14)
    ws["A2"] = w(say("Approved by {who}", who=b["approved_by"]) if b.get("approved_by")
                 else say("Draft: {jobs}", jobs=", ".join(b["drafts"])) if b["drafts"]
                 else say("All times are approved"))
    ws["A13"] = note(language) or None
    slow, load = f"MAX(G{first}:G{last})", f"SUM(D{first}:D{last})"
    pace = max(s["pace"] for s in b["stations"])
    work = sum(s["seconds"] for s in b["stations"])
    best = 3600 * b["available"] * b["good"]
    takt = b["takt"] or pace
    from_demand = "=60*(F4-F5)*F6*F7/F3" if b.get("demand") else b["takt"] or f"={slow}"
    for n, (name, value, result, form) in enumerate([
            (say("Takt, s"), from_demand, takt, "0.0"),
            (say("Pieces per hour"), f"=3600*F6*F7/{slow}", best / pace, "0.0"),
            (say("Balance of the line, %"), f"=100*{load}/(SUM(C{first}:C{last})*{slow})",
             100 * b["balance"], "0"),
            (say("People needed at least"), f"=ROUNDUP(ROUND({load}/$C$3,9),0)",
             math.ceil(round(work / takt, 9)), "0")], 3):
        ws.cell(n, 1, w(name))
        wb.put(ws, n, 3, value, result, form)
    for n, (name, value, form) in enumerate([
            (say("Good pieces needed in a shift"), b.get("demand"), "0"),
            (say("Shift, minutes"), b.get("shift"), "0"),
            (say("Breaks, minutes"), b.get("breaks") or 0, "0"),
            (say("Time without faults"), b["available"], "0%"),
            (say("Pieces without rejects"), b["good"], "0%")], 3):
        ws.cell(n, 5, w(name)).alignment = Alignment(horizontal="right")
        ws.cell(n, 6, value).number_format = form
        ws.cell(n, 6).fill = blue
    ws["C3"].fill = blue
    if b["pieces_range"]:
        ws["A7"] = w(say("Pieces per hour lie between {low:.0f} and {high:.0f} with 95% "
                         "confidence.", low=b["pieces_range"][0], high=b["pieces_range"][1]))
    ws["A9"] = w(say("Change the takt in the blue cell. A station fits only if the whole range of "
                     "its time fits."))
    ws["A10"] = w(say("Stock between the stations is not in this. With a buffer, a short stop of "
                      "one station does not reach the next one."))
    if any(x.get("moved") for s in b["stations"] for x in s.get("steps", ())):
        ws["A11"] = w(say("Steps were moved on paper. Nobody measured them at their new "
                          "station."))
        ws["A11"].font = Font(name="Calibri", bold=True, color="8A5A00")
    titles = w([say("Station"), say("Approved by"), say("People"), say("Seconds per piece"),
                say("Known within, ± s"), "", say("Seconds between pieces"), say("Load, %"),
                say("Fits the takt"), say("Takt"), *KINDS.values(), say("Steps")])
    for c, name in enumerate(titles, 1):
        cell = ws.cell(head, c, name)
        cell.font, cell.alignment = bold, Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[letter(c)].width = 22 if c == 1 else 13
    ws.column_dimensions["E"].width = 26
    for n, s in enumerate(b["stations"], first):
        within = f"E{n}/C{n}"
        for c, (value, result) in enumerate([
                (_safe(name_of(s)), None),
                (_safe(s["approved"]) if s["approved"] else w(say("draft")), None),
                (s["people"], None), (s["seconds"], None),
                (s["range"] if s["range"] is not None else w(say("not known")), None),
                (None, None), (f"=D{n}/C{n}", s["pace"]),
                (f"=100*G{n}/$C$3", 100 * s["pace"] / takt),
                (f'=IF(ISNUMBER(E{n}),IF(G{n}+{within}<=$C$3,"{fits["yes"]}",'
                 f'IF(G{n}-{within}>$C$3,"{fits["no"]}","{fits["cannot say"]}")),'
                 f'"{fits["cannot say"]}")', fits[_fits(s, takt)]), ("=$C$3", takt),
                *[(s["value"].get(k, 0) / s["people"], None) for k in KINDS],
                (_safe(", ".join(x["name"] for x in s.get("steps", ()))), None)], 1):
            wb.put(ws, n, c, value, result)
        for c in (4, 5, 7, 10, 11, 12, 13, 14):
            ws.cell(n, c).number_format = "0.00"
        ws.cell(n, 8).number_format = "0"
    ws.freeze_panes = f"B{first}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.add_chart(_chart(ws, head, last, w), f"A{last + 3}")
    return wb


def _chart(ws, head, last, w):
    bars, takt = BarChart(), LineChart()
    bars.type, bars.grouping, bars.overlap, bars.gapWidth = "col", "stacked", 100, 60
    bars.title, bars.y_axis.title = (
        w(say("Work at each station")), w(say("Seconds between pieces")))
    bars.add_data(Reference(ws, min_col=11, max_col=14, min_row=head, max_row=last),
                  titles_from_data=True)
    bars.set_categories(Reference(ws, min_col=1, min_row=head + 1, max_row=last))
    for series, key in zip(bars.series, KINDS):
        series.graphicalProperties.solidFill = COLORS[key]
    takt.add_data(Reference(ws, min_col=10, min_row=head, max_row=last), titles_from_data=True)
    takt.series[0].graphicalProperties.line.solidFill = "183347"
    bars.x_axis.delete = bars.y_axis.delete = False         # openpyxl hides them otherwise
    bars.height, bars.width = 9, 20
    bars += takt
    return bars
