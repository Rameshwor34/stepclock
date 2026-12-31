"""Several jobs side by side as the stations of one line, against the takt.

The takt is the time that may pass between two finished pieces if the customer is to get enough.
A station fits only if the whole range of its time fits. Where the range crosses the takt, the
answer is that nobody can say yet, because a mean just below it proves nothing.
"""
import math
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.properties import PageSetupProperties

from .practice import VALUES
from .words import note, say
from .words import tell as translated

KINDS = {**VALUES, "not said": say("Not said")}
FITS = {"yes": say("yes"), "no": say("no"), "cannot say": say("cannot say")}
COLORS = {"adds value": "0B6B43", "needed": "E8B65A", "waste": "B3261E", "not said": "9AA8A3"}


def station(work, job: str, people: int) -> dict:
    """The approved repeats of one job, in seconds for one piece."""
    if people < 1:
        raise ValueError(say("{job}: how many people do this job side by side? Write 1 or more",
                             job=job))
    s, pieces = work.summary(job), work.practice(job).pieces
    total = s["total"]
    if not total["standard"]:
        raise ValueError(say("{job} has no approved normal repeat yet", job=job))
    split = total["value"] or {"not said": 1.0}
    each = total["standard"] / pieces
    return {"job": job, "seconds": each, "people": people, "approved": s["approved_by"],
            "range": None if total["range"] is None else total["range"] / pieces,
            "value": {k: share * each for k, share in split.items()}}


def _fits(s, takt) -> str:
    if s["range"] is not None and s["pace"] + s["range"] / s["people"] <= takt:
        return "yes"
    if s["range"] is not None and s["pace"] - s["range"] / s["people"] > takt:
        return "no"
    return "cannot say"


def balance(stations: list[dict], takt: float | None = None) -> dict:
    """pace: the seconds between two pieces from this station. Two people halve it."""
    if not stations:
        raise ValueError(say("name at least one station"))
    if takt is not None and not 0 < takt < math.inf:
        raise ValueError(say("the takt is a number of seconds above 0"))
    rows = [s | {"pace": s["seconds"] / s["people"]} for s in stations]
    slow = max(rows, key=lambda s: s["pace"])
    people, work = sum(s["people"] for s in rows), sum(s["seconds"] for s in rows)
    low = slow["pace"] - (slow["range"] or 0) / slow["people"]
    for s in rows:
        s["load"] = s["pace"] / (takt or slow["pace"])
        s["fits"] = _fits(s, takt) if takt else None
    return {"stations": rows, "takt": takt, "slowest": slow["job"], "people": people,
            "pieces_per_hour": 3600 / slow["pace"], "balance": work / (people * slow["pace"]),
            "least_people": math.ceil(round(work / takt, 9)) if takt else None,
            "maybe": [s["job"] for s in rows if s is not slow
                      and s["pace"] + (s["range"] or 0) / s["people"] >= low],
            "drafts": [s["job"] for s in rows if not s["approved"]]}


def tell(b: dict) -> str:
    lines = [f"{s['job']:20} {s['people']} x  {s['seconds']:7.2f} s "
             f"{'' if s['range'] is None else '±' + format(s['range'], '.2f') + ' s':10} "
             f"{100 * s['load']:4.0f}%" + (f"  fits: {s['fits']}" if s["fits"] else "")
             for s in b["stations"]]
    lines += [f"The slowest: {b['slowest']}"
              + (f", or perhaps {' or '.join(b['maybe'])}" if b["maybe"] else "")
              + f". The line makes {b['pieces_per_hour']:.0f} pieces per hour at most.",
              f"Balance: {100 * b['balance']:.0f}% of the time of {b['people']} people is work."]
    if b["takt"]:
        lines.append(f"At a takt of {b['takt']:g} s the work needs {b['least_people']} people at "
                     "least, if it could be shared out evenly.")
    lines += [f"{job} is a draft. Nobody has approved its times." for job in b["drafts"]]
    return "\n".join(lines)


def book(b: dict, language="en") -> Workbook:
    """The same in Excel, with the takt in a cell that a planner can change, and a stacked chart."""
    def w(text):
        return translated(text, language)
    fits = {k: str(w(v)).replace('"', "") for k, v in FITS.items()}
    wb = Workbook()
    ws: Any = wb.active
    ws.title = w(say("Line"))
    bold, head = Font(name="Calibri", bold=True), 10
    first, last = head + 1, head + len(b["stations"])
    ws["A1"], ws["A1"].font = w(say("Line balance")), Font(name="Calibri", bold=True, size=14)
    ws["A2"] = w(say("Draft: {jobs}", jobs=", ".join(b["drafts"])) if b["drafts"]
                 else say("All times are approved"))
    ws["A8"] = note(language) or None
    slow, load = f"MAX(G{first}:G{last})", f"SUM(D{first}:D{last})"
    for n, (name, value, form) in enumerate([
            (say("Takt, s"), b["takt"] or f"={slow}", "0.0"),
            (say("Pieces per hour"), f"=3600/{slow}", "0.0"),
            (say("Balance of the line, %"), f"=100*{load}/(SUM(C{first}:C{last})*{slow})", "0"),
            (say("People needed at least"), f"=ROUNDUP(ROUND({load}/$C$3,9),0)", "0")], 3):
        ws.cell(n, 1, w(name))
        ws.cell(n, 3, value).number_format = form
    ws["C3"].fill = PatternFill("solid", fgColor="E8F0FE")
    ws["A7"] = w(say("Change the takt in the blue cell. A station fits only if the whole range of "
                     "its time fits."))
    titles = w([say("Station"), say("Approved by"), say("People"), say("Seconds per piece"),
                say("Within, ± s"), "", say("Seconds between pieces"), say("Load, %"),
                say("Fits the takt"), say("Takt"), *KINDS.values()])
    for c, name in enumerate(titles, 1):
        cell = ws.cell(head, c, name)
        cell.font, cell.alignment = bold, Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[letter(c)].width = 22 if c == 1 else 13
    for n, s in enumerate(b["stations"], first):
        within = f"E{n}/C{n}"
        for c, value in enumerate([
                s["job"].replace("_", " "), s["approved"] or w(say("draft")), s["people"],
                s["seconds"],
                s["range"] if s["range"] is not None else w(say("not known")), None, f"=D{n}/C{n}",
                f"=100*G{n}/$C$3",
                f'=IF(ISNUMBER(E{n}),IF(G{n}+{within}<=$C$3,"{fits["yes"]}",'
                f'IF(G{n}-{within}>$C$3,"{fits["no"]}","{fits["cannot say"]}")),'
                f'"{fits["cannot say"]}")', "=$C$3",
                *[s["value"].get(k, 0) / s["people"] for k in KINDS]], 1):
            ws.cell(n, c, value)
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
