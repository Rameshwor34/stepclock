"""The Excel file for the engineer. Its times are formulas, so every number can be followed."""
from typing import Any

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.properties import PageSetupProperties

from ..metrics.timing import measuring_error, standard_time, summary
from ..sheet import JobSheet

BOLD, INPUT = Font(name="Calibri", bold=True), PatternFill("solid", fgColor="E8F0FE")
HEAD, AMBER = PatternFill("solid", fgColor="E7ECE9"), PatternFill("solid", bgColor="FCE8C5")
COLUMNS = ["Step", "Name", "Repeats", "Mean, s", "Median, s", "Spread, %", "Repeats needed",
           "Rating", "Allowance", "Standard time, s"]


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


def step_statistics(sheet, normal):
    """Use the same hundredths of a second as the Excel observation cells."""
    observations = [r.step_times() for r in normal]
    results = []
    for step in sheet.steps:
        values = [round(t[step.id], 2) for t in observations if step.id in t]
        stats: dict[str, Any] = {"n": len(values), "mean": None, "median": None, "spread_pct": None,
                                 "needed": None, "standard": None}
        if values:
            stats.update(summary(values) if sum(values) else {"mean": 0., "median": 0.})
            stats["standard"] = standard_time(stats["mean"])
        results.append({"id": step.id, "name": step.name, **stats})
    return results


def workbook(sheet: JobSheet, rows, method: dict, approved_by: str | None) -> Workbook:
    """rows: [(repeat number, Repeat, worker code)]. The worker code only counts people."""
    normal = [(i, r) for i, r, _ in rows if r.kind == "normal"]
    left_out = [(i, r) for i, r, _ in rows if r.kind != "normal"]
    people = {w for _, r, w in rows if r.kind == "normal"}
    book = Workbook()
    one, two, three = book.active, book.create_sheet("Every repeat"), book.create_sheet("Method")
    one.title = "Standard times"

    # ---- sheet 2: every repeat, the normal ones on top so that the formulas can point at them ----
    names = ["Repeat", "Kind", "Starts at, s", *[f"{s.id}. {s.name}, s" for s in sheet.steps]]
    _head(two, 1, names, [9, 12, 12] + [16] * len(sheet.steps))
    # Leave row 2 empty when there are only excluded repeats.
    for n, (i, r) in enumerate(normal + left_out, 2 if normal else 3):
        times = r.step_times()
        for c, value in enumerate([i, r.kind, round(r.start, 2),
                                   *[round(times[s.id], 2) if s.id in times else None
                                     for s in sheet.steps]], 1):
            two.cell(n, c, value)
    two.freeze_panes = "D2"
    last = len(normal) + 1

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
    _head(one, 7, COLUMNS, [7, 26, 10, 10, 10, 10, 11, 9, 11, 12])
    for n, s in enumerate(sheet.steps, 8):
        c = letter(3 + s.id)
        cells = f"'Every repeat'!${c}$2:${c}${max(last, 2)}"
        for k, value in enumerate([
                s.id, _safe(s.name), f"=COUNT({cells})", f'=IF(C{n}>0,AVERAGE({cells}),"")',
                f'=IF(C{n}>0,MEDIAN({cells}),"")', f'=IF(C{n}>1,100*STDEV({cells})/D{n},"")',
                f'=IF(C{n}>1,ROUNDUP((1.96*F{n}/5)^2,0),"")', 1.0, .12,
                f'=IF(C{n}>0,D{n}*H{n}*(1+I{n}),"")'], 1):
            one.cell(n, k, value)
        for k, form in {4: "0.00", 5: "0.00", 6: "0.0", 8: "0.00", 9: "0%", 10: "0.00"}.items():
            one.cell(n, k).number_format = form
        one.cell(n, 8).fill = one.cell(n, 9).fill = INPUT
    end = 7 + len(sheet.steps)
    one.cell(end + 1, 2, "Whole repeat").font = BOLD
    for k in (4, 10):
        cell = one.cell(end + 1, k, f"=SUM({letter(k)}8:{letter(k)}{end})")
        cell.font, cell.number_format = BOLD, "0.00"
    one.conditional_formatting.add(f"A8:J{end}", FormulaRule(
        formula=["AND(ISNUMBER($G8),$C8<$G8)"], fill=AMBER))
    if left_out:
        one.cell(end + 3, 1, f"{len(left_out)} odd or unfinished repeats are not in the means. "
                             "They are at the bottom of the second sheet.")
    one.freeze_panes = "A8"

    # ---- sheet 3: how the numbers came about ----
    facts = method_facts(sheet, method, len(normal), approved_by)
    _head(three, 1, ["What", "Value"], [36, 80])
    for n, (a, b) in enumerate(facts, 2):
        three.cell(n, 1, a)
        three.cell(n, 2, _safe(b)).alignment = Alignment(wrap_text=True)
    for ws in book:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    return book


def _step_fact(sheet, exam):
    """The step whose mean time was most wrong in the exam. Older exams did not measure it."""
    off = {int(k): v for k, v in exam.get("step_error_pct", {}).items()}
    if not off:
        return []
    k = max(off, key=lambda k: abs(off[k]))
    return [("Step time that was most wrong in the exam", f"{sheet.names[k]}, {off[k]:+.0f}%")]


def method_facts(sheet, method, count, approved_by):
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
                  ("Largest constant error", f"{worst:+.2f} s"),
                  *_step_fact(sheet, exam),
                  (f"Expected error of a mean over {max(count, 1)} repeats",
                   f"{measuring_error(exam['edge_median'], worst, max(count, 1)):.2f} s")]
    else:
        facts.append(("Exam", "none yet, so the error of the model is unknown"))
    facts.append(("Approved by", approved_by if approved_by else "nobody yet"))
    return facts
