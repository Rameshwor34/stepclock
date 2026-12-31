"""The Excel file for the engineer. Its times are formulas, so every number can be followed."""
from typing import Any

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.properties import PageSetupProperties

from ..metrics.timing import between_people, like_before, summary, time_error
from ..practice import BY, FACTS, VALUES, Practice, outputs
from ..sheet import JobSheet
from ..words import Said, note, say, tell

BOLD, INPUT = Font(name="Calibri", bold=True), PatternFill("solid", fgColor="E8F0FE")
HEAD, AMBER = PatternFill("solid", fgColor="E7ECE9"), PatternFill("solid", bgColor="FCE8C5")
SHEETS = say("Standard times"), say("Every repeat"), say("Errors in the exam"), say("Method")
COLUMNS = [say("Step"), say("Name"), say("Repeats"), say("Mean, s"), say("Median, s"),
           say("Spread, %"), say("Repeats needed"), say("Rating"), say("Allowance"),
           say("Standard time, s"), say("Timed by the program"), say("Constant error, s"),
           say("Within, ± s"), say("Like the one before"), say("Per repeat"), say("Done by"),
           say("Value"), say("Any worker, ± s")]
KINDS = {"normal": say("normal"), "odd": say("odd"), "unfinished": say("unfinished")}
NO_ERRORS: dict[str, Any] = {"offs": None, "share": {}, "why": None}
UNKNOWN = say("not tested")


def _head(ws, row, names, widths):
    for c, (name, w) in enumerate(zip(names, widths), 1):
        cell = ws.cell(row, c, name)
        cell.font, cell.fill = BOLD, HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        # Other languages have longer words, and a broken one is hard to read.
        ws.column_dimensions[letter(c)].width = max([w, *(len(x) + 3 for x in name.split())])


def _safe(text) -> str:
    """Text from people must stay text. A leading = would make it a formula."""
    text = str(text)
    return " " + text if text.startswith("=") else text


def _cells(normal, step) -> list[float | None]:
    """The same hundredths of a second as in the Excel sheet. None: this step was left out."""
    return [round(t[step], 2) if step in t else None for t in (r.step_times() for r in normal)]


def _offs(errors, step) -> list[float]:
    return [round(o[step], 3) for o in errors["offs"] or [] if step in o]


def step_statistics(sheet, normal, errors=None, practice=None, people=None):
    """errors: what the exam says about the program that measured these times. See Work.errors_of.

    practice: what the engineer entered. Without it, rating 1.00 and 12%.
    per: how often the step happens in one repeat. A box that is changed in every fifth repeat
    counts for a fifth of its time.
    range: the true standard time lies within plus or minus this, if rating and allowance are right.
    people: who did each repeat. anyone: the same range for a trained person who was not filmed.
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
                                 "anyone": None, "constant": None, "by_program_pct": 100 * share,
                                 "per": per, "like_before": like_before(
                                     cells if rule.every else _filled(cells)),
                                 "rating": rule.rating, "allowance": rule.allowance,
                                 "by": rule.by, "value": rule.value}
        if values:
            stats.update(summary(values) if sum(values) else {"mean": 0., "median": 0.})
            stats["standard"] = stats["mean"] * per * rule.weight
            offs = _offs(errors, step.id)
            if rule.every:
                e, scale = time_error(values, offs, share, between_people(cells, people or [])
                                      ), per * rule.weight
            else:       # 0 where it did not happen, so not knowing how often widens the range too
                e, scale = time_error(_filled(cells), offs, share * per,
                                      between_people(_filled(cells), people or [])), rule.weight
            stats |= e | {k: None if e[k] is None else scale * e[k] for k in ("range", "anyone")}
        results.append({"id": step.id, "name": step.name, **stats})
    return results


def _filled(cells) -> list[float]:
    return [t or 0. for t in cells]


def _stated(sheet, practice) -> bool:
    """Did a person say how often a step happens, in place of the video?"""
    return any(practice.rule(s.id).every for s in sheet.steps)


def whole_repeat(sheet, normal, errors=None, practice=None, people=None) -> dict:
    """The same for the whole repeat. A late edge makes one step longer and the next one shorter,
    so the total is safer than its steps. If a person said how often a step happens, the ranges
    are added, which is an upper limit."""
    errors, practice = errors or NO_ERRORS, practice or Practice()
    steps = step_statistics(sheet, normal, errors, practice, people)
    timed = [s for s in steps if s["n"]]
    standard = sum(s["standard"] for s in timed) if timed else None
    out = {"standard": standard,
           "constant": sum(s["constant"] * s["per"] for s in timed)
           if timed and all(s["constant"] is not None for s in timed) else None,
           "range": None, "anyone": None} | outputs(standard, practice, timed)
    if not timed or any(s["range"] is None for s in timed):
        return out
    if _stated(sheet, practice):
        return out | {"range": sum(s["range"] for s in timed),
                      "anyone": None if any(s["anyone"] is None for s in timed)
                      else sum(s["anyone"] for s in timed)}
    weight = {s["id"]: practice.rule(s["id"]).weight for s in timed}
    share = {k: errors["share"].get(k, 0.0) for k in weight}
    total = [sum(v) for v in zip(*([weight[k] * t for t in _filled(_cells(normal, k))]
                                   for k in weight))]
    offs = [sum(weight[k] * share[k] * round(o.get(k, 0.0), 3) for k in weight)
            for o in errors["offs"] or []]
    e = time_error(total, offs, float(any(share.values())), between_people(total, people or []))
    return out | {"range": e["range"], "anyone": e["anyone"]}


def _rename(book, language):
    """The names of the sheets, also where a formula points at them."""
    names = {f"'{n}'!": f"'{tell(n, language)}'!" for n in SHEETS}
    for ws, name in zip(book, SHEETS):
        ws.title = tell(name, language)
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    for old, new in names.items():
                        cell.value = cell.value.replace(old, new)


def workbook(sheet: JobSheet, rows, method: dict, approved_by: str | None,
             language="en") -> Workbook:
    """rows: [(repeat number, Repeat, worker code)]. The worker code only counts people."""
    def w(text):
        return tell(text, language)
    normal = [(i, r) for i, r, _ in rows if r.kind == "normal"]
    left_out = [(i, r) for i, r, _ in rows if r.kind != "normal"]
    filmed = [who for _, r, who in rows if r.kind == "normal"]
    people = set(filmed)
    errors = method.get("errors") or NO_ERRORS
    practice = method.get("practice") or Practice()
    book = Workbook()
    one, two, four, three = book.active, *(book.create_sheet(str(n)) for n in SHEETS[1:])
    one.title = str(SHEETS[0])

    # ---- sheet 2: every repeat, the normal ones on top so that the formulas can point at them ----
    steps = [f"{s.id}. {s.name}, s" for s in sheet.steps]
    _head(two, 1, w([say("Repeat"), say("Kind"), say("Starts at, s"), *steps,
                     say("Standard time, s"), say("Remark")]),
          [9, 12, 12] + [16] * (len(steps) + 1) + [40])
    # Leave row 2 empty when there are only excluded repeats.
    for n, (i, r) in enumerate(normal + left_out, 2 if normal else 3):
        times = r.step_times()
        for c, value in enumerate([i, w(KINDS[r.kind]), round(r.start, 2),
                                   *[round(times[s.id], 2) if s.id in times else None
                                     for s in sheet.steps]], 1):
            two.cell(n, c, value)
        if remark := method.get("remarks", {}).get(i):
            two.cell(n, 5 + len(steps), _safe(remark)).alignment = Alignment(wrap_text=True)
        if r.kind == "normal":
            two.cell(n, 4 + len(steps), _weighed(sheet, n, 3)).number_format = "0.00"
    two.freeze_panes = "D2"
    last = len(normal) + 1

    # ---- sheet 3: how far the program was off in each repeat of the exam ----
    offs = errors["offs"] or []
    _head(four, 1, w([say("Repeat of the exam"), *steps, say("In the standard time, s")]),
          [12] + [16] * (len(steps) + 1))
    for n, o in enumerate(offs, 2):
        for c, value in enumerate([n - 1, *[round(o[s.id], 3) if s.id in o else None
                                             for s in sheet.steps]], 1):
            four.cell(n, c, value)
        four.cell(n, 2 + len(steps), _weighed(sheet, n, 1, "K")).number_format = "0.000"
    if not offs:
        four["A2"] = w(say("Nothing here. {why}", why=errors["why"] or say(
            "The times were labelled by hand.")))

    # ---- sheet 1: the times ----
    one["A1"] = _safe(sheet.job.replace("_", " "))
    one["A1"].font = Font(name="Calibri", bold=True, size=14)
    one["A2"] = w(say("Approved by {who}", who=approved_by) if approved_by
                  else say("DRAFT. No person has approved these times"))
    one["A2"].font = Font(name="Calibri", bold=True, color="1B6B43" if approved_by else "B3261E")
    one["A3"] = " ".join([w(say("Step sheet version {version}. Times are for the job, not for a "
                                "person.", version=sheet.version)), note(language)]).strip()
    if people and len(people) < ENOUGH:
        one["A4"] = w(few_people(len(people)))
        one["A4"].font = Font(name="Calibri", bold=True, color="8A5A00")
    one["A5"] = " ".join(w([rated(practice), say(
        "Try others in the blue cells. They stay in this file. Amber means too few repeats for a "
        "mean within 5%.")]))
    one["A6"] = " ".join(w([say(
        "Within: the true standard time of the people filmed lies in this range with 95% "
        "confidence, if your rating is right. It is wider when slow repeats come in runs, which "
        "\"Like the one before\" shows, from 0 to {most:.1f}.", most=.9),
        *([say("Not tested: {why}.", why=errors["why"])] if errors["why"] else [])]))
    _head(one, 7, w(COLUMNS), [7, 26, 10, 10, 10, 10, 11, 9, 11, 12, 11, 11, 11, 11, 9, 9, 13, 11])
    known = step_statistics(sheet, [r for _, r in normal], errors, practice, filmed)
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
                w(_within(n, cells, off, tested, share, seen)), _like_before(c, last, seen),
                1 / rule.every if rule.every else f"=C{n}/{seen}" if seen else 1,
                w(BY[rule.by]), w(VALUES.get(rule.value, "")),
                _any_worker(known[n - 8], n)], 1):
            one.cell(n, k, value)
        for k, form in {4: "0.00", 5: "0.00", 6: "0.0", 8: "0.00", 9: "0%", 10: "0.00",
                        11: "0%", 12: "+0.00;-0.00", 13: "0.00", 14: "0.00", 15: "0.00",
                        18: "0.00"}.items():
            one.cell(n, k).number_format = form
        for k in (8, 9, 15):
            one.cell(n, k).fill = INPUT
    end = 7 + len(sheet.steps)
    one.cell(end + 1, 2, w(say("Whole repeat"))).font = BOLD
    for k, value in {4: f"=SUMPRODUCT(D8:D{end},O8:O{end})", 10: f"=SUM(J8:J{end})"}.items():
        cell = one.cell(end + 1, k, value if normal else "")
        cell.font, cell.number_format = BOLD, "0.00"
    cell = one.cell(end + 1, 13, w(_within_total(sheet, [r for _, r in normal], errors, practice,
                                                 len(offs), last, end)))
    cell.font, cell.number_format = BOLD, "0.00"
    cell = one.cell(end + 1, 18, _any_worker(whole_repeat(
        sheet, [r for _, r in normal], errors, practice, filmed), end + 1))
    cell.font, cell.number_format = BOLD, "0.00"
    if not _stated(sheet, practice):
        one.cell(end + 1, 14, _like_before(letter(4 + len(sheet.steps)), last)
                 ).number_format = "0.00"
    row = _planning(one, end + 1, practice, bool(normal), language)
    one.conditional_formatting.add(f"A8:N{end}", FormulaRule(
        formula=["AND(ISNUMBER($G8),$C8<$G8)"], fill=AMBER))
    if left_out:
        one.cell(row + 1, 1, w(say("{n} odd or unfinished repeats are not in the means. They are "
                                   "at the bottom of the second sheet.", n=len(left_out))))
    one.freeze_panes = "A8"

    # ---- sheet 4: how the numbers came about ----
    facts = w(method_facts(sheet, method, approved_by))
    _head(three, 1, w([say("What"), say("Value")]), [36, 80])
    for n, (a, b) in enumerate(facts, 2):
        three.cell(n, 1, a)
        three.cell(n, 2, _safe(b)).alignment = Alignment(wrap_text=True)
    for ws in book:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    _rename(book, language)
    return book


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


def _planning(ws, total, practice, some, language) -> int:
    """Under the times: what a planner needs from them. Returns the last row that is used."""
    whole, pieces, row = f"$J${total}", f"$J${total + 1}", total
    lines: list[tuple[str, Any, str]] = [
        (say("Pieces per repeat"), practice.pieces, "0"),
        (say("Standard minutes per piece"), f"={whole}/60/{pieces}" if some else "", "0.000"),
        (say("Pieces per hour"), f"=3600*{pieces}/{whole}" if some else "", "0.0")]
    if some and any(r.value for r in practice.steps.values()):
        lines += [(text, f'=SUMIF($Q$8:$Q${total - 1},"{tell(text, language)}",'
                         f'$J$8:$J${total - 1})/{whole}', "0%") for text in VALUES.values()]
    for row, (name, value, form) in enumerate(lines, total + 1):
        ws.cell(row, 2, tell(name, language))
        cell = ws.cell(row, 10, value)
        cell.number_format = form
        if row == total + 1:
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
        return UNKNOWN if errors["why"] else say("too few")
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
    return [(say("Step time that was most wrong in the exam"),
             say("{step}, {off:+.0f}%", step=sheet.names[k], off=float(off[k])))]


ENOUGH = 5          # people, before the times say something about workers who were not filmed


def few_people(n: int) -> Said:
    if n == 1:
        return say("One person was filmed, so do not use as a target.")
    return say("Only {n} people were filmed. The times hold for them. For any other worker they "
               "are uncertain, so do not use them as a target.", n=n)


RANGE = say("The spread between the repeats, more where slow ones come in runs, the constant error "
            "of the program in the exam, and how well the exam knows that error. Not in it: other "
            "people, another camera, another day, your rating, and the person who made the labels. "
            "The range for any worker counts each person once, so it needs several people")


def rated(practice) -> Said:
    return say("Rating and allowance: {said}.", said=practice.said)


def method_facts(sheet, method, approved_by):
    exam, noise = method.get("exam"), method.get("noise")
    practice = method.get("practice") or Practice()
    facts = [*[(FACTS[k], practice.facts[k]) for k in FACTS if k in practice.facts],
             (say("Rating and allowance"), practice.said),
             (say("Step sheet"), say("{job}, version {version}", job=sheet.job,
                                     version=sheet.version)),
             (say("A repeat starts"), sheet.repeat_starts),
             *[(say("Step {id} ends", id=s.id), s.ends) for s in sheet.steps],
             (say("Last model"), method.get("run") or say("none, all times were labelled by hand")),
             (say("Video features"), method.get("encoder") or say("none")),
             (say("Two labellings by hand differ by"),
              say("{x:.2f} s (median)", x=float(noise)) if noise is not None
              else say("not measured"))]
    if exam:
        worst = max(exam["bias"].values(), key=abs, default=0)
        facts += [(say("Exam"), say("{found} of {all} unseen repeats found, {false} false",
                                    found=exam["found"], all=exam["of"], false=exam["false"])),
                  (say("Edge error in the exam"),
                   say("{x:.2f} s (median)", x=float(exam["edge_median"]))),
                  (say("Largest constant error of an edge"), say("{x:+.2f} s", x=float(worst))),
                  *_step_fact(sheet, exam)]
    else:
        facts.append((say("Exam"), say("none yet, so the error of the model is unknown")))
    why = (method.get("errors") or NO_ERRORS)["why"]
    facts += [(say("What the range covers"), RANGE)]
    if why:
        facts.append((say("Why the range is missing"), why))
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
    return facts
