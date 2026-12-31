"""The Excel file for the engineer. Its times are formulas, so every number can be followed."""
from datetime import datetime
from typing import Any

from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.legend import LegendEntry
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.properties import PageSetupProperties

from .. import __version__
from ..practice import BY, FACTS, MIDDLES, PACED, PARTS, UNITS, VALUES, Practice
from ..recordings import ENOUGH, few_people
from ..sheet import JobSheet
from ..times import (
    NO_ERRORS,
    WIDER,
    cases,
    counts,
    offs_of,
    stated,
    step_statistics,
    study,
    whole_repeat,
)
from ..words import Day, Listed, Said, note, say, tell
from .results import Book

__all__ = ["ENOUGH", "NO_ERRORS", "few_people", "step_statistics", "whole_repeat", "workbook"]
BOLD, INPUT = Font(name="Calibri", bold=True), PatternFill("solid", fgColor="E8F0FE")
HEAD, AMBER = PatternFill("solid", fgColor="E7ECE9"), PatternFill("solid", bgColor="FCE8C5")
GREEN, RED, BROWN = "1B6B43", "B3261E", "8A5A00"
SHEETS = (say("Standard times"), say("Every repeat"), say("Errors in the exam"), say("Method"),
          say("Charts"), say("Combination table"))
COLUMNS = [say("Step"), say("Name"), say("Repeats"), say("Mean, s"), say("Median, s"),
           say("Spread, %"), say("Repeats needed"), say("Rating"), say("Allowance"),
           say("Standard time, s"), say("Timed by the program"), say("Constant error, s"),
           say("Known within, ± s"), say("Like the one before"), say("Per repeat"), say("Done by"),
           say("Value"), say("Any worker, ± s"), say("With an unsure rating, ± s"),
           say("Smallest, s"), say("Quarter below, s"), say("Three quarters below, s"),
           say("Largest, s")]
WIDTHS = [7, 26, 10, 10, 10, 10, 11, 9, 11, 12, 11, 11, 11, 11, 9, 9, 13, 11, 12, 10, 10, 12, 10]
FORMS = {4: "0.00", 5: "0.00", 6: "0.0", 8: "0.00", 9: "0%", 10: "0.00", 11: "0%",
         12: "+0.00;-0.00", 13: "0.00", 14: "0.00", 15: "0.00", 18: "0.00", 19: "0.00",
         20: "0.00", 21: "0.00", 22: "0.00", 23: "0.00", 24: "0.00", 25: "0.0000"}
MEANING = {
    3: say("How many normal repeats have this step. Odd ones are not in it."),
    6: say("How much the repeats differ: the standard deviation as a share of the mean."),
    7: say("How many repeats it takes until the mean is as exact as the method sheet asks for."),
    8: say("The pace that was seen, against the normal pace of a trained person. 1.10 means that "
           "the person worked a tenth faster. An engineer enters it."),
    9: say("Added for personal needs, fatigue and delays. 12% means 0.12."),
    13: say("The true standard time lies between the standard time minus and plus this number. "
            "Example: 4.20 and ± 0.30 means between 3.90 and 4.50 seconds."),
    14: say("From 0 to 0.9. It is high when slow repeats follow each other. Such repeats say "
            "less, so the range is wider."),
    15: say("How often the step happens in one repeat. 0.20 means once in five repeats."),
    18: say("The same for a trained person who was not filmed. It needs at least two people."),
    19: say("The range if the rating may be off by the share in the blue cell below.")}
KINDS = {"normal": say("normal"), "odd": say("odd"), "unfinished": say("unfinished"),
         "setup": say("setup")}
UNKNOWN = say("not tested")


def _head(ws, row, names, widths):
    for c, (name, w) in enumerate(zip(names, widths), 1):
        cell = ws.cell(row, c, name)
        cell.font, cell.fill = BOLD, HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        # Other languages have longer words, and a broken one is hard to read.
        ws.column_dimensions[letter(c)].width = max([w, *(len(x) + 3 for x in name.split())])


def _safe(text) -> str:
    """Text from people must stay text. Excel reads these signs as the start of a formula, some of
    them only when the table was saved as CSV and opened again."""
    text = str(text)
    return " " + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def _quoted(text) -> str:
    """Text inside a formula. Excel allows 255 letters there."""
    return '"' + str(text).replace('"', "'")[:250] + '"'


def _rename(book, language):
    """The names of the sheets, also where a formula points at them."""
    names = {f"'{n}'!": f"'{tell(n, language)}'!" for n in SHEETS}
    for ws in book:
        ws.title = tell(next(n for n in SHEETS if str(n) == ws.title), language)
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    for old, new in names.items():
                        cell.value = cell.value.replace(old, new)


def step_title(s) -> str:
    return s.label if s.times == 1 else f"{s.label} ({s.times}x)"


class _Making:
    """What every sheet of the file needs. One method fills one sheet."""
    def __init__(self, sheet: JobSheet, rows, method: dict, approved_by, language):
        self.sheet, self.method, self.approved_by = sheet, method, approved_by
        self.language = language
        self.all_, self.st = cases(rows), study(sheet, rows, method)
        self.normal = [c for c in self.all_ if c.repeat.kind == "normal"]
        self.left_out = [c for c in self.all_ if c.repeat.kind != "normal"]
        st = self.st
        self.errors, self.practice = st.errors, st.practice
        about = (st.normal, st.errors, st.practice, st.people, st.videos)
        self.known, self.total = step_statistics(sheet, *about), whole_repeat(sheet, *about)
        self.steps = [f"{s.id}. {step_title(s)}, s" for s in sheet.steps]
        self.last = len(self.normal) + 1
        self.end = 7 + len(sheet.steps)
        self.book = Book()

    def w(self, text):
        return tell(text, self.language)

    def every_repeat(self, two):
        """Every repeat, the normal ones on top so that the formulas can point at them."""
        w, steps, sheet = self.w, self.steps, self.sheet
        _head(two, 1, w([say("Repeat"), say("Kind"), say("Starts at, s"), *steps,
                         say("Standard time, s"), say("Remark")]),
              [9, 12, 12] + [16] * (len(steps) + 1) + [40])
        far = {s["id"]: set(s["unusual"]) for s in self.known}
        # Leave row 2 empty when there are only excluded repeats.
        for n, c in enumerate(self.normal + self.left_out, 2 if self.normal else 3):
            times, kind = c.repeat.step_times(), "setup" if c.setup else c.repeat.kind
            for k, value in enumerate([c.id, w(KINDS[kind]), round(c.repeat.start, 2),
                                       *[round(times[s.id], 3) if s.id in times else None
                                         for s in sheet.steps]], 1):
                two.cell(n, k, value).number_format = "0.00" if k > 2 else "General"
                if kind == "normal" and k > 3 and n - 2 in far[k - 3]:
                    two.cell(n, k).fill = PatternFill("solid", fgColor="FCE8C5")
                    two.cell(n, k).font = BOLD
            if remark := self.method.get("remarks", {}).get(c.id):
                two.cell(n, 5 + len(steps), _safe(remark)).alignment = Alignment(wrap_text=True)
            if kind == "normal":
                self.book.put(two, n, 4 + len(steps), _weighed(sheet, n, 3), sum(
                    round(times.get(s["id"], 0), 3) * s["rating"] * (1 + s["allowance"])
                    for s in self.known), "0.00")
        two.freeze_panes = "D2"
        if any(far.values()):
            two.cell(self.last + len(self.left_out) + 2, 1, w(say(
                "Bold and amber: far from the usual time of this step. Look at it once more. It "
                "is in the mean.")))

    def errors_of_the_exam(self, four):
        """How far the program was off in each repeat of the exam."""
        w, steps, errors, offs = self.w, self.steps, self.errors, self.errors["offs"] or []
        _head(four, 1, w([say("Repeat of the exam"), *steps, say("In the standard time, s")]),
              [12] + [16] * (len(steps) + 1))
        for n, o in enumerate(offs, 2):
            for k, value in enumerate([n - 1, *[round(o[s.id], 3) if s.id in o else None
                                                for s in self.sheet.steps]], 1):
                four.cell(n, k, value)
            self.book.put(four, n, 2 + len(steps), _weighed(self.sheet, n, 1, "K"), sum(
                round(o.get(s["id"], 0), 3) * s["rating"] * (1 + s["allowance"])
                * errors["share"].get(s["id"], 0) for s in self.known), "0.000")
        if not offs:
            four["A2"] = w(say("Nothing here. {why}", why=errors["why"] or say(
                "The times were labelled by hand.")))

    def words_above(self, one):
        w, sheet, practice, errors = self.w, self.sheet, self.practice, self.errors
        one["A1"] = _safe(" - ".join(x for x in (
            self.method.get("company"), sheet.job.replace("_", " "),
            practice.facts.get("number")) if x))
        one["A1"].font = Font(name="Calibri", bold=True, size=14)
        one["A3"] = " ".join([w(say("Step sheet version {version}. Times are for the job, not for "
                                    "a person.", version=sheet.version)),
                              note(self.language)]).strip()
        people = set(self.st.people)
        if people and len(people) < ENOUGH:
            one["A4"] = w(few_people(len(people)))
            one["A4"].font = Font(name="Calibri", bold=True, color=BROWN)
        one["A5"] = " ".join(w([rated(practice), say(
            "Try others in the blue cells. They stay in this file. Amber means too few repeats "
            "for a mean within {within:.3g}%.", within=100 * practice.within)]))
        one["A6"] = " ".join(w([say(
            "Known within: the true standard time of the people filmed lies in this range with "
            "{sure:.0f}% confidence, if your rating is right. It is wider when slow repeats come "
            "in runs, which \"Like the one before\" shows, from 0 to {most:.1f}.",
            sure=100 * practice.confidence, most=.9),
            *([say("Not tested: {why}.", why=errors["why"])] if errors["why"] else [])]))

    def approval(self, one):
        w, end, who = self.w, self.end, self.approved_by
        one["A2"].font = Font(name="Calibri", bold=True, color=GREEN if who else RED)
        if who and self.normal:
            approved = w(say("Approved by {who}", who=who))
            self.book.put(one, 2, 1, _still_approved(
                self.known, end, self.practice, self.total, approved, w(say(
                    "CHANGED AFTER THE APPROVAL. These are not the approved times"))),
                str(approved))
            one.conditional_formatting.add("A2", FormulaRule(
                formula=[f"LEFT($A$2,8)<>LEFT({_quoted(approved)},8)"], font=Font(color=RED)))
        else:
            one["A2"] = w(say("DRAFT. No person has approved these times"))
        if checked := self.method.get("checked_by"):
            one["C2"] = w(say("Checked by {who}", who=checked))
            one["C2"].font = Font(name="Calibri", bold=True, color=GREEN)

    def times(self, one):
        """The first sheet: the times."""
        w, end, practice, total, sheet = (self.w, self.end, self.practice, self.total, self.sheet)
        self.words_above(one)
        more, tested = _more_columns(sheet, practice), len(self.errors["offs"] or [])
        _head(one, 7, w(COLUMNS + [name for name, _ in more]), WIDTHS + [12] * len(more))
        for k, text in MEANING.items():
            one.cell(7, k).comment = Comment(str(w(text)), "Stepclock", height=120, width=280)
        for n, (s, k) in enumerate(zip(sheet.steps, self.known), 8):
            _step_row(self.book, one, n, s, k, self.st, w, self.last, more)
        _total_row(self.book, one, end, self.st, total, w, self.last, tested, more)
        row = _planning(self.book, one, end + 1, practice, self.known, total, self.language)
        self.approval(one)
        one.conditional_formatting.add(f"A8:N{end}", FormulaRule(
            formula=["AND(ISNUMBER($G8),$C8<$G8)"], fill=AMBER))
        if self.left_out:
            row += 1
            one.cell(row, 1, w(say("{n} odd or unfinished repeats are not in the means. They are "
                                   "at the bottom of the second sheet.", n=len(self.left_out))))
        if total["needed"]:
            row += 1
            enough = total["needed"] <= len(self.normal)
            one.cell(row, 1, w(whole_advice(total, len(self.normal), practice))).font = Font(
                name="Calibri", bold=True, color=GREEN if enough else BROWN)
        one.freeze_panes = "C8"
        _lists(one, end, w)

    def method_of_the_study(self, three):
        """How the numbers came about."""
        w = self.w
        facts = w(method_facts(self.sheet, self.method, self.approved_by, self.all_))
        _head(three, 1, w([say("What"), say("Value")]), [36, 80])
        for n, (a, b) in enumerate(facts, 2):
            three.cell(n, 1, a)
            three.cell(n, 2, _safe(b)).alignment = Alignment(wrap_text=True)


def workbook(sheet: JobSheet, rows, method: dict, approved_by: str | None,
             language="en") -> Book:
    """rows: [(repeat number, Repeat, worker code, video)]. The worker code only counts people, and
    the video only tells which repeats were neighbours. Neither is written into the file."""
    m = _Making(sheet, rows, method, approved_by, language)
    one = m.book.active
    one.title = str(SHEETS[0])
    two, four, three, five = (m.book.create_sheet(str(n)) for n in (SHEETS[1], *SHEETS[2:5]))
    m.every_repeat(two)
    m.errors_of_the_exam(four)
    m.times(one)
    m.method_of_the_study(three)
    _charts(five, two, sheet, m.last, m.w)
    if m.normal:
        _combination(m.book, m.book.create_sheet(str(SHEETS[5])), sheet, m.known, m.practice,
                     method.get("takt"), m.w)
    _finish(m.book, m.end, method, m.w, sheet)
    _rename(m.book, language)
    return m.book


def whole_advice(total, n: int, practice) -> Said:
    """The main advice. A short step may ask for hundreds of repeats and hardly matter."""
    if total["needed"] <= n:
        return say("For the whole job {n} repeats are enough for a mean within {within:.3g}%.",
                   n=n, within=100 * practice.within)
    return say("For the whole job, {need} repeats are needed for a mean within {within:.3g}%. "
               "There are {n}.", need=total["needed"], n=n, within=100 * practice.within)


def _more_columns(sheet, practice) -> list[tuple[Said, str]]:
    more = []
    if any(s.times > 1 for s in sheet.steps):
        more.append((say("Standard time for one, s"), "one"))
    if practice.time_unit != "s":
        more.append((say("Standard time, {unit}", unit=practice.time_unit), "unit"))
    return more


def _step_row(book, ws, n, step, s, st, w, last, more):
    """One step. s: the same numbers from Python, which stand beside the formulas."""
    practice, errors = st.practice, st.errors
    rule, count = practice.rule(step.id), len(st.normal)
    c, e = letter(3 + step.id), letter(1 + step.id)
    cells = f"'Every repeat'!${c}$2:${c}${max(last, 2)}"
    off = f"'Errors in the exam'!${e}$2:${e}${len(errors['offs'] or []) + 1}"
    tested = len(offs_of(errors, step.id))
    a = f"{1 - practice.confidence:.3g}"
    # From the video: 0 in the repeats without this step. See times.filled.
    now_and_then = step.may_skip or any(step.id not in r.ends for r in st.normal)
    seen = count if now_and_then and not rule.every else None
    share = errors["share"].get(step.id, 0.0)
    middle = {"mean": f"D{n}", "median": f"E{n}", "trimmed": f"TRIMMEAN({cells},0.2)"
              }[practice.middle]
    exact = f"{100 * practice.within:g}"
    several = len(set(st.videos)) > 1       # their borders would tell who did which repeat
    within = _within(n, cells, off, tested, share, seen, a, s["factor"] * 1.,
                     abs(errors.get("hand", {}).get(step.id, 0.)), WIDER[practice.middle])
    paced = rule.by in PACED
    have = s["n"] > 0
    mean = s["mean"] if have else ""
    values: list[tuple[Any, Any]] = [
        (step.id, None), (_safe(step_title(step)), None), (f"=COUNT({cells})", s["n"]),
        (f'=IF(C{n}>0,AVERAGE({cells}),"")', mean),
        (f'=IF(C{n}>0,MEDIAN({cells}),"")', s["median"] if have else ""),
        (f'=IF(C{n}>1,100*STDEV({cells})/D{n},"")', s["spread_pct"]),
        (f'=IF(C{n}>1,ROUNDUP(ROUND((TINV({a},C{n}-1)*F{n}*{s["stretch"]:.9g}/{exact})^2,6),0),"")',
         s["needed"]),
        (s["rating"], None), (rule.allowance, None),
        (f'=IF(C{n}>0,{middle}*O{n}*H{n}*(1+I{n}),"")', s["standard"]), (share, None),
        (f"=AVERAGE({off})" if tested else "", s["constant"]),
        (w(within), s["range"]),
        (round(s["like_before"], 6) if several else _like_before(c, last, seen),
         s["like_before"]),
        (1 / rule.every if rule.every else f"=C{n}/{seen}" if seen else 1, s["per"]),
        (w(BY[rule.by]), None), (w(VALUES.get(rule.value, "")), None),
        (_any_worker(s, n), s["anyone"]),
        (f'=IF(ISNUMBER(M{n}),SQRT(M{n}^2+(J{n}*{"$J$UNSURE" if paced else 0})^2),"")',
         s["with_rating"]),
        *[(f'=IF(C{n}>0,{what},"")', number) for what, number in (
            (f"MIN({cells})", s["low"]), (f"QUARTILE({cells},1)", (s["quarters"] or [None])[0]),
            (f"QUARTILE({cells},3)", (s["quarters"] or [None, None])[1]),
            (f"MAX({cells})", s["high"]))]]
    for _, kind in more:
        by = f"{step.times}" if kind == "one" else f"{UNITS[practice.time_unit]:g}"
        values.append((f'=IF(C{n}>0,J{n}/{by},"")',
                       None if s["standard"] is None else s["standard"] / float(by)))
    for k, (value, result) in enumerate(values, 1):
        book.put(ws, n, k, value, result, FORMS.get(k))
    for k in (8, 9, 15):
        ws.cell(n, k).fill = INPUT


def _total_row(book, ws, end, st, total, w, last, tested, more):
    n, practice, sheet = end + 1, st.practice, st.sheet
    some = bool(st.normal)
    ws.cell(n, 2, w(say("Whole repeat"))).font = BOLD
    column = letter(4 + len(sheet.steps))
    times = f"'Every repeat'!${column}$2:${column}${last}"
    a, exact = f"{1 - practice.confidence:.3g}", f"{100 * practice.within:g}"
    mean = sum((s["mean"] or 0) * s["per"] for s in step_statistics(
        sheet, st.normal, st.errors, practice, st.people, st.videos))
    paced = [f"J{7 + s.id}" for s in sheet.steps if practice.rule(s.id).by in PACED]
    put = {4: (f"=SUMPRODUCT(D8:D{end},O8:O{end})", mean),
           7: (f"=ROUNDUP(ROUND((TINV({a},{last - 2})*STDEV({times})/AVERAGE({times})"
               f"*{100 * total['stretch']:.9g}/{exact})^2,6),0)", total["needed"])
           if total["needed"] else ("", None),
           10: (f"=SUM(J8:J{end})", total["standard"]),
           13: (w(_within_total(st, total, tested, last, end, a)), total["range"]),
           18: (_any_worker(total, n), total["anyone"]),
           19: (f'=IF(ISNUMBER(M{n}),SQRT(M{n}^2+(({"+".join(paced) or 0})*$J$UNSURE)^2),"")',
                total["with_rating"])}
    if not stated(sheet, practice):
        put[14] = ((round(total["like_before"], 6), None) if len(set(st.videos)) > 1
                   else (_like_before(column, last), total["like_before"]))
    for k, (_, kind) in enumerate(more, len(COLUMNS) + 1):
        if kind == "unit":
            put[k] = (f"=J{n}/{UNITS[practice.time_unit]:g}",
                      (total["standard"] or 0) / UNITS[practice.time_unit])
    for k, (value, result) in put.items():
        if some:
            book.put(ws, n, k, value, result, FORMS.get(k)).font = BOLD


def _still_approved(known, end, practice, total, yes, no) -> str:
    """The blue cells are there to try something. Then the numbers are no longer the approved
    ones, and the line at the top has to say so by itself."""
    def off(column, values):
        return (f"SUMPRODUCT(ABS({column}8:{column}{end}-"
                "{" + ";".join(f"{v:.9g}" for v in values) + "}))")
    changed = "+".join([
        off("H", [s["rating"] for s in known]), off("I", [s["allowance"] for s in known]),
        off("O", [s["per"] for s in known]), f"ABS($J${end + 2}-{practice.pieces:.9g})"])
    return (f"=IF(AND({changed}<0.00001,ABS($J${end + 1}-{total['standard']:.9g})<0.0005),"
            f"{_quoted(yes)},{_quoted(no)})")


def _lists(ws, end, w):
    """The words that the formulas below look for, to choose from."""
    for column, words in (("P", BY), ("Q", VALUES)):
        text = ",".join(str(w(v)).replace(",", " ") for v in words.values())
        if len(text) < 250 and not any("," in str(w(v)) for v in words.values()):
            choice = DataValidation(type="list", formula1=f'"{text}"', allow_blank=True)
        else:       # a word with a comma cannot stand in a short list, so the words go aside
            start = end + 40
            for n, v in enumerate(words.values()):
                ws[f"AB{start + n}"] = w(v)
                ws[f"AB{start + n}"].font = Font(name="Calibri", color="999999", size=8)
            choice = DataValidation(type="list", allow_blank=True, formula1=(
                f"$AB${start}:$AB${start + len(words) - 1}"))
        ws.add_data_validation(choice)
        choice.add(f"{column}8:{column}{end}")
        for n in range(8, end + 1):
            ws[f"{column}{n}"].fill = INPUT


def _finish(book, end, method, w, sheet):
    """Print settings, protection without a password, and who made the file and when."""
    made = method.get("made") or datetime.now().astimezone()
    foot = " · ".join(str(x) for x in (
        f"Stepclock {__version__}", w(Day(made, True)), method.get("mark")) if x)
    for ws in book:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = (ws.PAPERSIZE_LETTER if method.get("paper") == "letter"
                                   else ws.PAPERSIZE_A4)
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ws.oddFooter.left.text, ws.oddFooter.right.text = foot, "&P / &N"
        ws.protection.enable()
        ws.protection.formatColumns = ws.protection.formatRows = False
        ws.protection.sort = ws.protection.autoFilter = False
        for row in ws.iter_rows():
            for cell in row:
                if cell.fill == INPUT:
                    cell.protection = Protection(locked=False)
    one = book.worksheets[0]
    one.print_title_rows = "7:7"
    one.print_area = f"A1:{letter(one.max_column if one.max_column < 28 else 23)}{end + 20}"
    if len(sheet.steps) <= 6:
        book.worksheets[4].page_setup.fitToHeight = 1
    for ws in book.worksheets[1:4]:
        ws.print_title_rows = "1:1"
    about = book.properties
    about.creator = about.lastModifiedBy = method.get("company") or "Stepclock"
    about.title = str(w(say("Standard times - {job}", job=sheet.job)))
    about.description = foot
    about.created = about.modified = made.astimezone().replace(tzinfo=None)


def _any_worker(stats, row) -> str:
    """The sheet names nobody, so it holds no times per person. The range is worked out before and
    follows the blue cells as a share of the standard time."""
    if stats["anyone"] is None or not stats["standard"]:
        return ""
    return f"={stats['anyone'] / stats['standard']:.6f}*J{row}"


def _weighed(sheet, row, before, share=None) -> str:
    """One repeat in standard time: every step with the rating and allowance of the first sheet."""
    def weight(n):
        cells = f"'Standard times'!$H${n}*(1+'Standard times'!$I${n})"
        return cells + (f"*'Standard times'!${share}${n}" if share else "")
    return "=" + "+".join(f"{letter(before + s.id)}{row}*{weight(7 + s.id)}" for s in sheet.steps)


def _planning(book, ws, total, practice, known, numbers, language) -> int:
    """Under the times: what a planner needs from them. Returns the last row that is used."""
    some = numbers["standard"] is not None
    whole, pieces, row = f"$J${total}", f"$J${total + 1}", total
    unit = practice.unit
    lines: list[tuple[str, Any, Any, str]] = [
        (say("Pieces per repeat") if not unit else
         say("One repeat makes, in {unit}", unit=unit), practice.pieces, None, "General")]
    extra = []
    for e in practice.extra:
        extra.append(f"$J${total + 1 + len(lines)}")
        lines.append((say("Added to each repeat: {job}, once in {n:g} pieces",
                          job=e.job.replace("_", " "), n=float(e.pieces)),
                      f"={e.seconds:.9g}/{e.pieces:.9g}*{pieces}",
                      e.seconds / e.pieces * practice.pieces, "0.00"))
    all_ = f"({'+'.join([whole, *extra])})"
    lines += [(say("Standard minutes per piece") if not unit else
               say("Standard minutes for one, in {unit}", unit=unit),
               f"={all_}/60/{pieces}" if some else "", numbers["minutes_per_piece"], "0.000"),
              (say("Pieces per hour") if not unit else say("In one hour, in {unit}", unit=unit),
               f"=3600*{pieces}/{all_}" if some else "", numbers["pieces_per_hour"], "0.0"),
              (say("The rating may be off by"), practice.unsure, None, "0%")]
    unsure = total + len(lines)
    if some and any(r.value for r in practice.steps.values()):
        steps = f"$J$8:$J${total - 1}"
        for key, text in VALUES.items():
            plus = f"+{'+'.join(extra)}" if key == "needed" and extra else ""
            lines.append((text, f'=(SUMIF($Q$8:$Q${total - 1},"{tell(text, language)}",{steps})'
                                f"{plus})/{all_}", numbers["value"].get(key, 0), "0%"))
    for row, (name, value, result, form) in enumerate(lines, total + 1):
        ws.cell(row, 2, tell(name, language))
        cell = book.put(ws, row, 10, value, result, form)
        if row in (total + 1, unsure):
            cell.fill = INPUT
    for r in range(8, total + 1):
        cell = ws.cell(r, 19)
        if isinstance(cell.value, str):
            cell.value = cell.value.replace("$J$UNSURE", f"$J${unsure}")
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


def _uneven(cells, seen=None) -> str:
    """How much wider the range is if a few repeats are much slower, as in metrics/timing.py."""
    if not seen:
        return f"*(1+IFERROR(ABS(SKEW({cells})),0)/SQRT(COUNT({cells})))"
    if seen < 3:
        return ""
    third = f"SUMPRODUCT(({cells}-SUM({cells})/{seen})^3)"
    spread = f"({_squares(cells, seen)}/({seen}-1))^1.5"
    return (f"*(1+IFERROR(ABS({seen}/({seen}-1)/({seen}-2)*{third}/{spread}),0)/SQRT({seen}))")


def _half(cells, a, seen=None) -> str:
    """Half of the range of a mean, as in metrics/timing.py. a: how often it may be wrong."""
    if seen:
        return f"TINV({a},{seen}-1)*SQRT({_squares(cells, seen)}/({seen}-1)/{seen})"
    return f"TINV({a},COUNT({cells})-1)*STDEV({cells})/SQRT(COUNT({cells}))"


def _times(factor) -> str:
    return "" if abs(factor - 1) < 1e-9 else f"*{factor:.9g}"


def _within(n, cells, off, tested, share, seen, a, factor, hand, wider) -> str:
    if share and tested < 2:
        return UNKNOWN
    if seen is not None and seen < 2:
        return ""
    # O holds how often the step happens. What the video says about that is in the range already.
    outer = f"H{n}*(1+I{n})*O{n}" + (f"/(C{n}/{seen})" if seen else "") + _times(wider)
    often = f"*C{n}/{seen}" if seen else ""
    by_program = f"K{n}{often}"
    spread = f"{_half(cells, a, seen)}{_uneven(cells, seen)}{_wider(n)}{_times(factor)}"
    squares = [f"({spread})^2"] + ([f"({hand:.9g}{often})^2"] if hand else [])
    constant = ""
    if share:
        constant = f"{by_program}*ABS(L{n})+"
        squares.append(f"({by_program}*{_half(off, a)})^2")
    return (f"=IF(C{n}>{0 if seen else 1},{outer}*({constant}SQRT({'+'.join(squares)})),"
            '"")')


def _within_total(st, total, tested, last, end, a) -> str:
    if len(st.normal) < 2:
        return ""
    if total["range"] is None:
        return UNKNOWN if st.errors["why"] else say("too few")
    if stated(st.sheet, st.practice):
        return f"=SUM(M8:M{end})"
    c = letter(4 + len(st.sheet.steps))
    times = f"'Every repeat'!${c}$2:${c}${last}"
    spread = (f"{_half(times, a)}{_uneven(times)}{_wider(end + 1)}{_times(total['factor'])}")
    squares, constant = [f"({spread})^2"], ""
    if total["hand"]:
        squares.append(f"({total['hand'] / total['standard']:.9g}*J{end + 1})^2")
    if any(st.errors["share"].values()):
        c = letter(2 + len(st.sheet.steps))
        off = f"'Errors in the exam'!${c}$2:${c}${tested + 1}"
        constant = f"ABS(AVERAGE({off}))+"
        squares.append(f"({_half(off, a)})^2")
    return f"=({constant}SQRT({'+'.join(squares)})){_times(WIDER[st.practice.middle])}"


# ---- pictures of the times ----
def _charts(ws, two, sheet, last, w):
    """One small chart for each step, with the repeats in order of the second sheet."""
    ws["A1"] = w(say("The time of each step, repeat after repeat"))
    ws["A1"].font = BOLD
    if last < 3:
        return
    for n, s in enumerate(sheet.steps):
        chart = LineChart()
        chart.title = f"{s.id}. {s.label}"
        chart.add_data(Reference(two, min_col=3 + s.id, min_row=2, max_row=last))
        chart.series[0].smooth = False
        chart.series[0].graphicalProperties.line.solidFill = "0B6B43"
        chart.legend = None
        chart.y_axis.title, chart.x_axis.title = w(say("Seconds")), w(say("Repeats"))
        chart.x_axis.delete = chart.y_axis.delete = False
        chart.y_axis.scaling.min = 0
        chart.height, chart.width = 6, 14
        ws.add_chart(chart, f"{'AJ'[n % 2]}{3 + 13 * (n // 2)}")


COLORS = {"hand": "0B6B43", "walking": "E8B65A", "waiting": "9AA8A3", "machine": "2F6DA8"}


def _combination(book, ws, sheet, known, practice, takt, w):
    """The standardized work combination table: what each step takes, by whom, against the takt."""
    ws["A1"] = w(say("Standard work, step after step"))
    ws["A1"].font = Font(name="Calibri", bold=True, size=14)
    ws["A2"] = w(say("Takt, s"))
    ws["C2"] = takt
    ws["C2"].fill = INPUT
    names = [say("Step"), say("Name"), say("Starts at, s"), *BY.values()]
    _head(ws, 4, w(names), [7, 26, 12, 12, 12, 12, 12])
    at = 0.
    for n, (s, k) in enumerate(zip(sheet.steps, known), 5):
        long = k["standard"] or 0.
        for c, value in enumerate([s.id, _safe(step_title(s)), at,
                                   *[long if k["by"] == by else None for by in BY]], 1):
            ws.cell(n, c, value).number_format = "0.00" if c > 2 else "General"
        at += long
    n = 5 + len(sheet.steps)
    ws.cell(n, 2, w(say("Whole repeat"))).font = BOLD
    ws.cell(n, 3, at).number_format = "0.00"
    for c, by in enumerate(BY, 4):
        ws.cell(n, c, sum(k["standard"] or 0 for k in known if k["by"] == by) or None
                ).number_format = "0.00"
    if takt:
        ws.cell(n + 1, 2, w(say("Share of the takt")))
        book.put(ws, n + 1, 3, f"=C{n}/$C$2", at / takt, "0%")
    ws.cell(n + 2, 2, w(say("With rating and allowance. One step begins where the one before it "
                            "ends.")))
    chart = BarChart()
    chart.type, chart.grouping, chart.overlap, chart.gapWidth = "bar", "stacked", 100, 40
    chart.add_data(Reference(ws, min_col=3, max_col=7, min_row=4, max_row=n - 1),
                   titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=2, min_row=5, max_row=n - 1))
    chart.series[0].graphicalProperties.noFill = True           # only moves the bar to its place
    chart.series[0].graphicalProperties.line.noFill = True
    for series, by in zip(chart.series[1:], BY):
        series.graphicalProperties.solidFill = COLORS[by]
    chart.legend.legendEntry = [LegendEntry(idx=0, delete=True)]
    chart.x_axis.scaling.orientation = "maxMin"
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.y_axis.title = w(say("Seconds"))
    chart.y_axis.scaling.min = 0
    if takt:
        chart.y_axis.scaling.max = max(takt, at)
        chart.y_axis.majorUnit = takt / 4       # so that one line of the grid is the takt
    chart.height, chart.width = max(6, 1.1 * len(sheet.steps) + 3), 22
    ws.add_chart(chart, f"A{n + 4}")


# ---- how the numbers came about ----
def _step_fact(sheet, exam):
    """The step whose mean time was most wrong in the exam. Older exams did not measure it."""
    off = {int(k): v for k, v in exam.get("step_error_pct", {}).items()}
    if not off:
        return []
    k = max(off, key=lambda k: abs(off[k]))
    return [(say("Step time that was most wrong in the exam"),
             say("{step}, {off:+.0f}%", step=sheet.names[k], off=float(off[k])))]


RANGE = say("The spread between the repeats, more where slow ones come in runs or a few are much "
            "slower, the constant error of the program in the exam, how well the exam knows that "
            "error, and the difference between two labellings by hand if somebody labelled twice. "
            "Not in it: other people, another camera, another day and your rating. The range for "
            "any worker counts each person once, so it needs several people")


def rated(practice) -> Said:
    return say("Rating and allowance: {said}.", said=practice.said)


def _choices(practice, sheet) -> list[tuple[Said, Any]]:
    """What the engineer chose about the counting. Every sheet says it, also the usual choice."""
    out: list[tuple[Said, Any]] = [
        (say("How sure and how exact"), say(
            "ranges hold the truth in {sure:.0f}% of cases. The needed repeats are for a mean "
            "within {within:.3g}%", sure=100 * practice.confidence, within=100 * practice.within)),
        (say("Which middle of the times"), MIDDLES[practice.middle])]
    if practice.parts:
        out.append((say("The allowance is made of"), Listed([
            say("{part} {share:.3g}%", part=PARTS[k], share=100 * v)
            for k, v in practice.parts.items()])))
    if practice.unsure:
        out.append((say("The rating may be off by"),
                    say("{off:.3g}%", off=100 * practice.unsure)))
    if practice.videos:
        out.append((say("Rated apart"), say(
            "{n} videos have ratings of their own. The rating on the sheet is their mean, with "
            "the longer times counting more", n=len(practice.videos))))
    return out + [(say("Added work"), say(
        "{job}, version {version}: {seconds:.2f} s, once in {n:g} pieces", job=e.job,
        version=e.version, seconds=float(e.seconds), n=float(e.pieces))) for e in practice.extra]


def method_facts(sheet, method, approved_by, all_=()):
    exam, noise = method.get("exam"), method.get("noise")
    practice = method.get("practice") or Practice()
    kinds = counts(cases(all_))
    facts = [*[(FACTS[k], practice.facts[k]) for k in FACTS if k in practice.facts],
             (say("Rating and allowance"), practice.said), *_choices(practice, sheet),
             (say("Step sheet"), say("{job}, version {version}", job=sheet.job,
                                     version=sheet.version)),
             (say("A repeat starts"), sheet.repeat_starts),
             *[(say("Step {id} ends", id=s.id), s.ends) for s in sheet.steps],
             *[(say("Step {id} is done several times", id=s.id),
                say("{n} times in a row", n=s.times)) for s in sheet.steps if s.times > 1],
             *method.get("recorded", ()),
             (say("Last model"), method.get("run") or say("none, all times were labelled by hand")),
             *([(say("The model and the exam"), method["tested_model"])]
               if method.get("tested_model") else []),
             (say("Video features"), method.get("encoder") or say("none")),
             (say("Two labellings by hand differ by"),
              say("{x:.2f} s (median)", x=float(noise)) if noise is not None
              else say("not measured"))]
    if kinds["setup"]:
        long = [c.repeat.end - c.repeat.start for c in cases(all_) if c.setup]
        facts.append((say("Setup and first pieces"), say(
            "{n} repeats of {x:.1f} s on average. They are not in the means", n=len(long),
            x=sum(long) / len(long))))
    if exam:
        worst = max(exam["bias"].values(), key=abs, default=0)
        facts += [(say("Exam"), say("{found} of {all} unseen repeats found, {false} false",
                                    found=exam["found"], all=exam["of"], false=exam["false"])),
                  (say("Edge error in the exam"),
                   say("{x:.2f} s (median)", x=float(exam["edge_median"]))),
                  (say("Largest constant error of an edge"), say("{x:+.2f} s", x=float(worst))),
                  *_step_fact(sheet, exam), *method.get("exam_covers", ())]
    else:
        facts.append((say("Exam"), say("none yet, so the error of the model is unknown")))
    why = (method.get("errors") or NO_ERRORS)["why"]
    facts += [(say("What the range covers"), RANGE)]
    if why:
        facts.append((say("Why the range is missing"), why))
    for hint in method.get("hints", ()):
        facts.append((say("Please note"), hint))
    for s in method.get("samples", ()):
        facts.append((say("Accepted after a sample"),
                      say("{n} repeats of video {video} that nobody looked at. {checked} others "
                          "were checked before, and {wrong} of those needed a correction",
                          n=s["accepted"], video=s["video"], checked=s["checked"],
                          wrong=s["wrong"])))
    if method.get("waiting"):
        facts.append((say("Found by the program and not checked"),
                      say("{n} repeats. They are not in the times", n=method["waiting"])))
    facts.append((say("Approved by"), approved_by if approved_by else say("nobody yet")))
    if method.get("checked_by"):
        facts.append((say("Checked by"), method["checked_by"]))
    if method.get("mark"):
        facts.append((say("Mark of this state of the study"), say(
            "{mark}. The command stepclock find {mark} tells which labels and ratings it stands "
            "for", mark=method["mark"])))
    return facts
