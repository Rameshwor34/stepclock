"""The Excel file for the engineer. Its times are formulas, so every number can be followed."""
from typing import Any

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.properties import PageSetupProperties

from ..metrics.timing import like_before, summary, time_error
from ..practice import FACTS, VALUES, Practice, outputs
from ..sheet import JobSheet

BOLD, INPUT = Font(name="Calibri", bold=True), PatternFill("solid", fgColor="E8F0FE")
HEAD, AMBER = PatternFill("solid", fgColor="E7ECE9"), PatternFill("solid", bgColor="FCE8C5")
COLUMNS = ["Step", "Name", "Repeats", "Mean, s", "Median, s", "Spread, %", "Repeats needed",
           "Rating", "Allowance", "Standard time, s", "Timed by the program", "Constant error, s",
           "Within, ± s", "Like the one before", "Per repeat", "Done by", "Value"]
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


def step_statistics(sheet, normal, errors=None, practice=None):
    """errors: what the exam says about the program that measured these times. See Work.errors_of.

    practice: what the engineer entered. Without it, rating 1.00 and 12%.
    per: how often the step happens in one repeat. A box that is changed in every fifth repeat
    counts for a fifth of its time.
    range: the true standard time lies within plus or minus this, if rating and allowance are right.
    """
    errors, practice = errors or NO_ERRORS, practice or Practice()
    results = []
    for step in sheet.steps:
        cells, rule = _cells(normal, step.id), practice.rule(step.id)
        values = [t for t in cells if t is not None]
        share = errors["share"].get(step.id, 0.0)
        per = 1 / rule.every if rule.every else len(values) / len(cells) if cells else 0.
        stats: dict[str, Any] = {"n": len(values), "mean": None, "median": None, "spread_pct": None,
                                 "needed": None, "standard": None, "range": None,
                                 "constant": None, "by_program_pct": 100 * share,
                                 "per": per, "like_before": like_before(
                                     cells if rule.every else _filled(cells)),
                                 "rating": rule.rating, "allowance": rule.allowance,
                                 "by": rule.by, "value": rule.value}
        if values:
            stats.update(summary(values) if sum(values) else {"mean": 0., "median": 0.})
            stats["standard"] = stats["mean"] * per * rule.weight
            offs = _offs(errors, step.id)
            if rule.every:
                e, scale = time_error(values, offs, share), per * rule.weight
            else:       # 0 where it did not happen, so not knowing how often widens the range too
                e, scale = time_error(_filled(cells), offs, share * per), rule.weight
            stats |= e | {"range": None if e["range"] is None else scale * e["range"]}
        results.append({"id": step.id, "name": step.name, **stats})
    return results


def _filled(cells) -> list[float]:
    return [t or 0. for t in cells]


def _stated(sheet, practice) -> bool:
    """Did a person say how often a step happens, in place of the video?"""
    return any(practice.rule(s.id).every for s in sheet.steps)


def whole_repeat(sheet, normal, errors=None, practice=None) -> dict:
    """The same for the whole repeat. A late edge makes one step longer and the next one shorter,
    so the total is safer than its steps. If a person said how often a step happens, the ranges
    are added, which is an upper limit."""
    errors, practice = errors or NO_ERRORS, practice or Practice()
    steps = step_statistics(sheet, normal, errors, practice)
    timed = [s for s in steps if s["n"]]
    standard = sum(s["standard"] for s in timed) if timed else None
    out = {"standard": standard,
           "constant": sum(s["constant"] * s["per"] for s in timed)
           if timed and all(s["constant"] is not None for s in timed) else None,
           "range": None} | outputs(standard, practice, timed)
    if not timed or any(s["range"] is None for s in timed):
        return out
    if _stated(sheet, practice):
        return out | {"range": sum(s["range"] for s in timed)}
    weight = {s["id"]: practice.rule(s["id"]).weight for s in timed}
    share = {k: errors["share"].get(k, 0.0) for k in weight}
    total = [sum(v) for v in zip(*([weight[k] * t for t in _filled(_cells(normal, k))]
                                   for k in weight))]
    offs = [sum(weight[k] * share[k] * round(o.get(k, 0.0), 3) for k in weight)
            for o in errors["offs"] or []]
    return out | {"range": time_error(total, offs, float(any(share.values())))["range"]}


def workbook(sheet: JobSheet, rows, method: dict, approved_by: str | None) -> Workbook:
    """rows: [(repeat number, Repeat, worker code)]. The worker code only counts people."""
    normal = [(i, r) for i, r, _ in rows if r.kind == "normal"]
    left_out = [(i, r) for i, r, _ in rows if r.kind != "normal"]
    people = {w for _, r, w in rows if r.kind == "normal"}
    errors = method.get("errors") or NO_ERRORS
    practice = method.get("practice") or Practice()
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
    offs = errors["offs"] or []
    _head(four, 1, ["Repeat of the exam", *steps, "In the standard time, s"],
          [12] + [16] * (len(steps) + 1))
    for n, o in enumerate(offs, 2):
        for c, value in enumerate([n - 1, *[round(o[s.id], 3) if s.id in o else None
                                             for s in sheet.steps]], 1):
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
    one["A5"] = (_safe(f"Rating and allowance: {practice.said}.")
                 + " Try others in the blue cells. They stay in this file. Amber means "
                 "too few repeats for a mean within 5%.")
    one["A6"] = ("Within: the true standard time of the people filmed lies in this range with 95% "
                 "confidence, if your rating is right. It is wider when slow repeats come in runs, "
                 "which \"Like the one before\" shows, from 0 to 0.9."
                 + (f" Not tested: {_safe(errors['why'])}." if errors["why"] else ""))
    _head(one, 7, COLUMNS, [7, 26, 10, 10, 10, 10, 11, 9, 11, 12, 11, 11, 11, 11, 9, 9, 13])
    for n, s in enumerate(sheet.steps, 8):
        c, rule = letter(3 + s.id), practice.rule(s.id)
        cells = f"'Every repeat'!${c}$2:${c}${max(last, 2)}"
        e = letter(1 + s.id)
        off = f"'Errors in the exam'!${e}$2:${e}${len(offs) + 1}"
        tested = sum(s.id in o for o in offs)
        # From the video: 0 in the repeats without this step. See _filled above.
        now_and_then = s.may_skip or any(s.id not in r.ends for _, r in normal)
        seen = len(normal) if now_and_then and not rule.every else None
        share = errors["share"].get(s.id, 0.0)
        for k, value in enumerate([
                s.id, _safe(s.name), f"=COUNT({cells})", f'=IF(C{n}>0,AVERAGE({cells}),"")',
                f'=IF(C{n}>0,MEDIAN({cells}),"")', f'=IF(C{n}>1,100*STDEV({cells})/D{n},"")',
                f'=IF(C{n}>1,ROUNDUP((TINV(0.05,C{n}-1)*F{n}/5)^2,0),"")',
                rule.rating, rule.allowance,
                f'=IF(C{n}>0,D{n}*O{n}*H{n}*(1+I{n}),"")', share,
                f"=AVERAGE({off})" if tested else "",
                _within(n, cells, off, tested, share, seen), _like_before(c, last, seen),
                1 / rule.every if rule.every else f"=C{n}/{seen}" if seen else 1,
                rule.by, rule.value], 1):
            one.cell(n, k, value)
        for k, form in {4: "0.00", 5: "0.00", 6: "0.0", 8: "0.00", 9: "0%", 10: "0.00",
                        11: "0%", 12: "+0.00;-0.00", 13: "0.00", 14: "0.00", 15: "0.00"}.items():
            one.cell(n, k).number_format = form
        for k in (8, 9, 15):
            one.cell(n, k).fill = INPUT
    end = 7 + len(sheet.steps)
    one.cell(end + 1, 2, "Whole repeat").font = BOLD
    for k, value in {4: f"=SUMPRODUCT(D8:D{end},O8:O{end})", 10: f"=SUM(J8:J{end})"}.items():
        cell = one.cell(end + 1, k, value if normal else "")
        cell.font, cell.number_format = BOLD, "0.00"
    cell = one.cell(end + 1, 13, _within_total(sheet, [r for _, r in normal], errors, practice,
                                               len(offs), last, end))
    cell.font, cell.number_format = BOLD, "0.00"
    if not _stated(sheet, practice):
        one.cell(end + 1, 14, _like_before(letter(4 + len(sheet.steps)), last)
                 ).number_format = "0.00"
    row = _planning(one, end + 1, practice, bool(normal))
    one.conditional_formatting.add(f"A8:N{end}", FormulaRule(
        formula=["AND(ISNUMBER($G8),$C8<$G8)"], fill=AMBER))
    if left_out:
        one.cell(row + 1, 1, f"{len(left_out)} odd or unfinished repeats are not in the means. "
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


def _planning(ws, total, practice, some) -> int:
    """Under the times: what a planner needs from them. Returns the last row that is used."""
    whole, pieces, row = f"$J${total}", f"$J${total + 1}", total
    lines: list[tuple[str, Any, str]] = [
        ("Pieces per repeat", practice.pieces, "0"),
        ("Standard minutes per piece", f"={whole}/60/{pieces}" if some else "", "0.000"),
        ("Pieces per hour", f"=3600*{pieces}/{whole}" if some else "", "0.0")]
    if some and any(r.value for r in practice.steps.values()):
        lines += [(text, f'=SUMIF($Q$8:$Q${total - 1},"{value}",$J$8:$J${total - 1})/{whole}', "0%")
                  for value, text in VALUES.items()]
    for row, (name, value, form) in enumerate(lines, total + 1):
        ws.cell(row, 2, name)
        cell = ws.cell(row, 10, value)
        cell.number_format = form
        if name == "Pieces per repeat":
            cell.fill = INPUT
    return row


def _like_before(column, last, seen=None) -> str:
    """How much a repeat resembles the one before it, as in metrics/timing.py."""
    if last < 3:
        return ""
    def cells(a, b):
        return f"'Every repeat'!${column}${a}:${column}${b}"
    x, y, every = cells(2, last - 1), cells(3, last), cells(2, last)
    if seen:
        mean = f"SUM({every})/{seen}"
        pairs = f"SUMPRODUCT(({x}-{mean})*({y}-{mean}))/{_squares(every, seen)}"
    else:
        pairs = (f'SUMPRODUCT(({x}<>"")*({y}<>"")*({x}-AVERAGE({every}))'
                 f"*({y}-AVERAGE({every})))/DEVSQ({every})")
    return f"=IFERROR(MAX(0,MIN(0.9,{pairs})),0)"


def _squares(cells, seen) -> str:
    """The squared distances from the mean. An empty cell counts as 0 seconds."""
    return f"(SUMSQ({cells})-SUM({cells})^2/{seen})"


def _wider(row) -> str:
    return f"*SQRT((1+N{row})/(1-N{row}))"


def _half(cells, seen=None) -> str:
    """Half of the 95% range of a mean, as in metrics/timing.py."""
    if seen:
        return f"TINV(0.05,{seen}-1)*SQRT({_squares(cells, seen)}/({seen}-1)/{seen})"
    return f"TINV(0.05,COUNT({cells})-1)*STDEV({cells})/SQRT(COUNT({cells}))"


def _within(n, cells, off, tested, share, seen) -> str:
    if share and tested < 2:
        return UNKNOWN
    if seen is not None and seen < 2:
        return ""
    # O holds how often the step happens. What the video says about that is in the range already.
    outer = f"H{n}*(1+I{n})*O{n}" + (f"/(C{n}/{seen})" if seen else "")
    by_program = f"K{n}" + (f"*C{n}/{seen}" if seen else "")
    spread = f"{_half(cells, seen)}{_wider(n)}"
    if not share:
        return f'=IF(C{n}>{0 if seen else 1},{outer}*{spread},"")'
    return (f'=IF(C{n}>{0 if seen else 1},{outer}*({by_program}*ABS(L{n})+SQRT(({spread})^2'
            f'+({by_program}*{_half(off)})^2)),"")')


def _within_total(sheet, normal, errors, practice, tested, last, end) -> str:
    if len(normal) < 2:
        return ""
    if whole_repeat(sheet, normal, errors, practice)["range"] is None:
        return UNKNOWN if errors["why"] else "too few"
    if _stated(sheet, practice):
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
    practice = method.get("practice") or Practice()
    facts = [*[(FACTS[k], practice.facts[k]) for k in FACTS if k in practice.facts],
             ("Rating and allowance", practice.said),
             ("Step sheet", f"{sheet.job}, version {sheet.version}"),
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
