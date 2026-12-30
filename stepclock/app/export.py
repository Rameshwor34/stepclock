"""The Excel file for the engineer. Its times are formulas, so every number can be followed."""
from typing import Any

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.properties import PageSetupProperties

from ..metrics.timing import like_before, standard_time, summary, time_error
from ..sheet import JobSheet

BOLD, INPUT = Font(name="Calibri", bold=True), PatternFill("solid", fgColor="E8F0FE")
HEAD, AMBER = PatternFill("solid", fgColor="E7ECE9"), PatternFill("solid", bgColor="FCE8C5")
COLUMNS = ["Step", "Name", "Repeats", "Mean, s", "Median, s", "Spread, %", "Repeats needed",
           "Rating", "Allowance", "Standard time, s", "Timed by the program", "Constant error, s",
           "Within, ± s", "Like the one before"]
NO_ERRORS: dict[str, Any] = {"offs": None, "share": {}, "why": None}
UNKNOWN = "not tested"


def _head(ws, row, names, widths):
    for c, (name, w) in enumerate(zip(names, widths), 1):
        cell = ws.cell(row, c, name)
        cell.font, cell.fill = BOLD, HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[letter(c)].width = w


def _safe(text) -> str:
    """Text from people must stay text. A leading = would make it a formula."""
    text = str(text)
    return " " + text if text.startswith("=") else text


def _cells(normal, step) -> list[float | None]:
    """The same hundredths of a second as in the Excel sheet. None: this step was left out."""
    return [round(t[step], 2) if step in t else None for t in (r.step_times() for r in normal)]


def _offs(errors, step) -> list[float]:
    return [round(o[step], 3) for o in errors["offs"] or [] if step in o]


def step_statistics(sheet, normal, errors=None):
    """errors: what the exam says about the program that measured these times. See Work.errors_of.

    range: the true standard time lies within plus or minus this, at rating 1.00 and 12%.
    """
    errors = errors or NO_ERRORS
    results = []
    for step in sheet.steps:
        cells = _cells(normal, step.id)
        values = [t for t in cells if t is not None]
        share = errors["share"].get(step.id, 0.0)
        stats: dict[str, Any] = {"n": len(values), "mean": None, "median": None, "spread_pct": None,
                                 "needed": None, "standard": None, "range": None,
                                 "constant": None, "by_program_pct": 100 * share,
                                 "like_before": like_before(cells)}
        if values:
            stats.update(summary(values) if sum(values) else {"mean": 0., "median": 0.})
            stats["standard"] = standard_time(stats["mean"])
            stats |= _error(cells, _offs(errors, step.id), share)
        results.append({"id": step.id, "name": step.name, **stats})
    return results


def _error(values, offs, share):
    e = time_error(values, offs, share)
    return e | {"range": None if e["range"] is None else standard_time(e["range"])}


def _complete(sheet, normal) -> bool:
    return all(len(r.ends) == len(sheet.steps) for r in normal)


def whole_repeat(sheet, normal, errors=None) -> dict:
    """The same for the whole repeat. A late edge makes one step longer and the next one shorter,
    so the total is safer than its steps. If some repeats leave a step out, the ranges are added,
    which is an upper limit."""
    errors = errors or NO_ERRORS
    steps = step_statistics(sheet, normal, errors)
    timed = [s for s in steps if s["n"]]
    out = {"standard": sum(s["standard"] for s in timed) if timed else None,
           "constant": sum(s["constant"] for s in timed)
           if timed and all(s["constant"] is not None for s in timed) else None, "range": None}
    if not timed or any(s["range"] is None for s in timed):
        return out
    if not _complete(sheet, normal):
        return out | {"range": sum(s["range"] for s in timed)}
    ids = [s.id for s in sheet.steps]
    share = errors["share"]
    total = [sum(v) for v in zip(*(_cells(normal, k) for k in ids))]
    offs = [sum(share.get(k, 0.0) * o for k, o in zip(ids, v))
            for v in zip(*(_offs(errors, k) for k in ids))]
    return out | {"range": _error(total, offs, float(any(share.values())))["range"]}


def workbook(sheet: JobSheet, rows, method: dict, approved_by: str | None) -> Workbook:
    """rows: [(repeat number, Repeat, worker code)]. The worker code only counts people."""
    normal = [(i, r) for i, r, _ in rows if r.kind == "normal"]
    left_out = [(i, r) for i, r, _ in rows if r.kind != "normal"]
    people = {w for _, r, w in rows if r.kind == "normal"}
    errors = method.get("errors") or NO_ERRORS
    book = Workbook()
    one, two, four, three = (book.active, book.create_sheet("Every repeat"),
                             book.create_sheet("Errors in the exam"), book.create_sheet("Method"))
    one.title = "Standard times"

    # ---- sheet 2: every repeat, the normal ones on top so that the formulas can point at them ----
    steps = [f"{s.id}. {s.name}, s" for s in sheet.steps]
    _head(two, 1, ["Repeat", "Kind", "Starts at, s", *steps, "Standard time, s"],
          [9, 12, 12] + [16] * (len(steps) + 1))
    # Leave row 2 empty when there are only excluded repeats.
    for n, (i, r) in enumerate(normal + left_out, 2 if normal else 3):
        times = r.step_times()
        for c, value in enumerate([i, r.kind, round(r.start, 2),
                                   *[round(times[s.id], 2) if s.id in times else None
                                     for s in sheet.steps]], 1):
            two.cell(n, c, value)
        if r.kind == "normal":
            two.cell(n, 4 + len(steps), _weighed(sheet, n, 3)).number_format = "0.00"
    two.freeze_panes = "D2"
    last = len(normal) + 1

    # ---- sheet 3: how far the program was off in each repeat of the exam ----
    offs = [o for o in errors["offs"] or [] if len(o) == len(sheet.steps)]
    _head(four, 1, ["Repeat of the exam", *steps, "In the standard time, s"],
          [12] + [16] * (len(steps) + 1))
    for n, o in enumerate(offs, 2):
        for c, value in enumerate([n - 1, *[round(o[s.id], 3) for s in sheet.steps]], 1):
            four.cell(n, c, value)
        four.cell(n, 2 + len(steps), _weighed(sheet, n, 1, "K")).number_format = "0.000"
    if not offs:
        four["A2"] = "Nothing here. " + _safe(errors["why"] or "The times were labelled by hand.")

    # ---- sheet 1: the times ----
    one["A1"] = _safe(sheet.job.replace("_", " "))
    one["A1"].font = Font(name="Calibri", bold=True, size=14)
    one["A2"] = (f"Approved by {_safe(approved_by)}" if approved_by
                 else "DRAFT. No person has approved these times")
    one["A2"].font = Font(name="Calibri", bold=True, color="1B6B43" if approved_by else "B3261E")
    one["A3"] = f"Step sheet version {sheet.version}. Times are for the job, not for a person."
    if len(people) == 1:
        one["A4"] = "One person was filmed, so do not use as a target."
        one["A4"].font = Font(name="Calibri", bold=True, color="8A5A00")
    one["A5"] = ("Type the rating and the allowance in the blue cells. Amber means too few repeats "
                 "for a mean within 5%.")
    one["A6"] = ("Within: the true standard time of the people filmed lies in this range with 95% "
                 "confidence, if your rating is right. It is wider when slow repeats come in runs, "
                 "which the last column shows from 0 to 0.9."
                 + (f" Not tested: {_safe(errors['why'])}." if errors["why"] else ""))
    _head(one, 7, COLUMNS, [7, 26, 10, 10, 10, 10, 11, 9, 11, 12, 11, 11, 11, 11])
    for n, s in enumerate(sheet.steps, 8):
        c = letter(3 + s.id)
        cells = f"'Every repeat'!${c}$2:${c}${max(last, 2)}"
        e = letter(1 + s.id)
        off = f"'Errors in the exam'!${e}$2:${e}${len(offs) + 1}"
        for k, value in enumerate([
                s.id, _safe(s.name), f"=COUNT({cells})", f'=IF(C{n}>0,AVERAGE({cells}),"")',
                f'=IF(C{n}>0,MEDIAN({cells}),"")', f'=IF(C{n}>1,100*STDEV({cells})/D{n},"")',
                f'=IF(C{n}>1,ROUNDUP((1.96*F{n}/5)^2,0),"")', 1.0, .12,
                f'=IF(C{n}>0,D{n}*H{n}*(1+I{n}),"")', errors["share"].get(s.id, 0.0),
                f"=AVERAGE({off})" if offs else "",
                _within(n, cells, off, len(offs), errors["share"].get(s.id, 0.0)),
                _like_before(c, last)], 1):
            one.cell(n, k, value)
        for k, form in {4: "0.00", 5: "0.00", 6: "0.0", 8: "0.00", 9: "0%", 10: "0.00",
                        11: "0%", 12: "+0.00;-0.00", 13: "0.00", 14: "0.00"}.items():
            one.cell(n, k).number_format = form
        one.cell(n, 8).fill = one.cell(n, 9).fill = INPUT
    end = 7 + len(sheet.steps)
    one.cell(end + 1, 2, "Whole repeat").font = BOLD
    for k in (4, 10):
        cell = one.cell(end + 1, k, f"=SUM({letter(k)}8:{letter(k)}{end})")
        cell.font, cell.number_format = BOLD, "0.00"
    cell = one.cell(end + 1, 13, _within_total(sheet, [r for _, r in normal], errors, len(offs),
                                               last, end))
    cell.font, cell.number_format = BOLD, "0.00"
    if _complete(sheet, [r for _, r in normal]):
        one.cell(end + 1, 14, _like_before(letter(4 + len(sheet.steps)), last)
                 ).number_format = "0.00"
    one.conditional_formatting.add(f"A8:N{end}", FormulaRule(
        formula=["AND(ISNUMBER($G8),$C8<$G8)"], fill=AMBER))
    if left_out:
        one.cell(end + 3, 1, f"{len(left_out)} odd or unfinished repeats are not in the means. "
                             "They are at the bottom of the second sheet.")
    one.freeze_panes = "A8"

    # ---- sheet 4: how the numbers came about ----
    facts = method_facts(sheet, method, approved_by)
    _head(three, 1, ["What", "Value"], [36, 80])
    for n, (a, b) in enumerate(facts, 2):
        three.cell(n, 1, a)
        three.cell(n, 2, _safe(b)).alignment = Alignment(wrap_text=True)
    for ws in book:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    return book


def _weighed(sheet, row, before, share=None) -> str:
    """One repeat in standard time: every step with the rating and allowance of the first sheet."""
    def weight(n):
        cells = f"'Standard times'!$H${n}*(1+'Standard times'!$I${n})"
        return cells + (f"*'Standard times'!${share}${n}" if share else "")
    return "=" + "+".join(f"{letter(before + s.id)}{row}*{weight(7 + s.id)}" for s in sheet.steps)


def _like_before(column, last) -> str:
    """How much a repeat resembles the one before it, as in metrics/timing.py."""
    if last < 3:
        return ""
    def cells(a, b):
        return f"'Every repeat'!${column}${a}:${column}${b}"
    x, y, every = cells(2, last - 1), cells(3, last), cells(2, last)
    return (f'=IFERROR(MAX(0,MIN(0.9,SUMPRODUCT(({x}<>"")*({y}<>"")*({x}-AVERAGE({every}))'
            f'*({y}-AVERAGE({every})))/DEVSQ({every}))),0)')


def _wider(row) -> str:
    return f"*SQRT((1+N{row})/(1-N{row}))"


def _half(cells) -> str:
    """Half of the 95% range of a mean, as in metrics/timing.py."""
    return f"TINV(0.05,COUNT({cells})-1)*STDEV({cells})/SQRT(COUNT({cells}))"


def _within(n, cells, off, tested, share) -> str:
    if not share:
        return f'=IF(C{n}>1,H{n}*(1+I{n})*{_half(cells)}{_wider(n)},"")'
    if tested < 2:
        return UNKNOWN
    return (f'=IF(C{n}>1,H{n}*(1+I{n})*(K{n}*ABS(L{n})+SQRT(({_half(cells)}{_wider(n)})^2'
            f'+(K{n}*{_half(off)})^2)),"")')


def _within_total(sheet, normal, errors, tested, last, end) -> str:
    if len(normal) < 2:
        return ""
    if whole_repeat(sheet, normal, errors)["range"] is None:
        return UNKNOWN
    if not _complete(sheet, normal):
        return f"=SUM(M8:M{end})"
    c = letter(4 + len(sheet.steps))
    times = f"'Every repeat'!${c}$2:${c}${last}"
    if not any(errors["share"].values()):
        return "=" + _half(times) + _wider(end + 1)
    c = letter(2 + len(sheet.steps))
    off = f"'Errors in the exam'!${c}$2:${c}${tested + 1}"
    return f"=ABS(AVERAGE({off}))+SQRT(({_half(times)}{_wider(end + 1)})^2+({_half(off)})^2)"


def _step_fact(sheet, exam):
    """The step whose mean time was most wrong in the exam. Older exams did not measure it."""
    off = {int(k): v for k, v in exam.get("step_error_pct", {}).items()}
    if not off:
        return []
    k = max(off, key=lambda k: abs(off[k]))
    return [("Step time that was most wrong in the exam", f"{sheet.names[k]}, {off[k]:+.0f}%")]


RANGE = ("The spread between the repeats, more where slow ones come in runs, the constant error "
         "of the program in the exam, and how well the exam knows that error. Not in it: other "
         "people, another camera, another day, your rating, and the person who made the labels")


def method_facts(sheet, method, approved_by):
    exam, noise = method.get("exam"), method.get("noise")
    facts = [("Step sheet", f"{sheet.job}, version {sheet.version}"),
             ("A repeat starts", sheet.repeat_starts),
             *[(f"Step {s.id} ends", s.ends) for s in sheet.steps],
             ("Last model", method.get("run") or "none, all times were labelled by hand"),
             ("Video features", method.get("encoder") or "none"),
             ("Two labellings by hand differ by", f"{noise:.2f} s (median)" if noise is not None
              else "not measured")]
    if exam:
        worst = max(exam["bias"].values(), key=abs, default=0)
        facts += [("Exam", f"{exam['found']} of {exam['of']} unseen repeats found, "
                           f"{exam['false']} false"),
                  ("Edge error in the exam", f"{exam['edge_median']:.2f} s (median)"),
                  ("Largest constant error of an edge", f"{worst:+.2f} s"),
                  *_step_fact(sheet, exam)]
    else:
        facts.append(("Exam", "none yet, so the error of the model is unknown"))
    why = (method.get("errors") or NO_ERRORS)["why"]
    facts += [("What the range covers", RANGE)]
    if why:
        facts.append(("Why the range is missing", why))
    facts.append(("Approved by", approved_by if approved_by else "nobody yet"))
    return facts
