"""Printable summary of the same reviewed repeats used by the workbook."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..practice import VALUES, Practice
from .export import NO_ERRORS, UNKNOWN, method_facts, step_statistics, whole_repeat

pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))
INK, GREEN, AMBER = "#183347", "#086552", "#FFE9BD"


def line(text, size=9, bold=False, color=INK):
    style = ParagraphStyle("text", fontName="VeraBold" if bold else "Vera", fontSize=size,
                           leading=size * 1.45, textColor=HexColor(color))
    return Paragraph(escape(str(text)), style)


def table(rows, widths, *, numeric=False, warnings=()):
    style = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor(INK)),
        ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ("FONTNAME", (0, 0), (-1, 0), "VeraBold"),
        ("FONTNAME", (0, 1), (-1, -1), "Vera"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [HexColor("#EDF4F3"), HexColor("#FFFFFF")]),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ])
    if numeric:
        style.add("ALIGN", (1, 0), (-1, -1), "RIGHT")
        style.add("BACKGROUND", (0, -1), (-1, -1), HexColor("#CEE5DE"))
        style.add("FONTNAME", (0, -1), (-1, -1), "VeraBold")
    for row in warnings:
        style.add("BACKGROUND", (0, row), (-1, row), HexColor(AMBER))
    return Table(rows, colWidths=widths, style=style, repeatRows=1, splitInRow=1)


def report(sheet, rows, method, approved_by) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36,
                            topMargin=52, bottomMargin=48, title=f"Standard times - {sheet.job}")

    def page(canvas, doc):
        canvas.setFillColor(HexColor(GREEN))
        canvas.setFont("VeraBold", 9)
        canvas.drawString(42, 807, "STEPCLOCK    /    STANDARD TIMES")
        if not approved_by:
            canvas.setFillColor(HexColor("#A03221"))
        canvas.drawRightString(553, 807, "APPROVED" if approved_by else "DRAFT")
        canvas.setFont("Vera", 8)
        canvas.drawString(42, 28, f"Step sheet v{sheet.version}    /    Times in seconds")
        canvas.drawRightString(553, 28, f"Page {doc.page}")

    normal = [r for _, r, _ in rows if r.kind == "normal"]
    people = {w for _, r, w in rows if r.kind == "normal"}
    story = [line(sheet.job.replace("_", " "), 20, True),
             line(f"{len(normal)} normal repeats included    /    "
                  f"{len(rows) - len(normal)} odd or unfinished repeats excluded", 10)]
    if len(people) == 1:
        story.append(line("One person was filmed, so do not use as a target.", 10, True, "#895200"))
    if not normal:
        story.append(line("No approved normal repeats yet.", 10, True))
    data = [["Step", "Have", "Mean", "Spread", "Need", "Rating", "Allow.", "Standard", "Within"]]
    errors = method.get("errors") or NO_ERRORS
    practice = method.get("practice") or Practice()

    def within(stats):
        if stats["range"] is not None:
            return f"\u00b1{stats['range']:.2f}"
        return UNKNOWN if errors["why"] and stats.get("n", 2) > 1 else "-"
    warnings, mean = [], 0.
    for stats in step_statistics(sheet, normal, errors, practice):
        text = f"{stats['id']}. {stats['name']}"
        if stats["by"] == "machine":
            text += " (machine)"
        n = stats["n"]
        if not n:
            data.append([line(text), "0", *["-"] * 7])
            continue
        if stats["per"] < 1:
            text += f" (once in {1 / stats['per']:.3g} repeats)"
        mean += stats["mean"] * stats["per"]
        needed = stats["needed"]
        if needed is None or needed > n:
            warnings.append(len(data))
        data.append([line(text), str(n), f"{stats['mean']:.2f}",
                     "-" if needed is None else f"{stats['spread_pct']:.1f}%",
                     "-" if needed is None else needed, f"{stats['rating']:.2f}",
                     f"{100 * stats['allowance']:.3g}%", f"{stats['standard']:.2f}",
                     within(stats)])
    total = whole_repeat(sheet, normal, errors, practice)
    some = total["standard"] is not None
    data.append(["Whole repeat", "", f"{mean:.2f}" if some else "-", "", "", "", "",
                 f"{total['standard']:.2f}" if some else "-", within(total) if some else "-"])
    story.extend([Spacer(1, 16), table(data, [124, 34, 44, 50, 38, 46, 44, 60, 70],
                                      numeric=True, warnings=warnings), Spacer(1, 10)])
    if total["pieces_per_hour"]:
        story.append(line(f"{total['minutes_per_piece']:.3f} standard minutes per piece    /    "
                          f"{total['pieces_per_hour']:.0f} pieces per hour", 11, True))
        split = [f"{VALUES.get(k, 'Not said')} {100 * v:.0f}%" for k, v in total["value"].items()]
        if split:
            story.append(line("    /    ".join(split)))
        story.append(Spacer(1, 6))
    story.extend([line(f"Rating and allowance: {practice.said}.", 9, True,
                       INK if practice.who else "#895200"),
                  line("Standard time = mean x how often in one repeat x rating x (1 + allowance). "
                       "A rating of 1.00 is the normal pace."),
                  line("Amber means too few repeats to estimate the mean within 5% at 95% "
                       "confidence. A dash means unavailable."),
                  line("Within: the true standard time of the people filmed lies in this range "
                       "with 95% confidence, if the rating is right."
                       + (f" Not tested: {errors['why']}." if errors["why"] else "")),
                  Spacer(1, 20)])
    facts = method_facts(sheet, method, approved_by)
    story.append(table([["Method", "Study details"], *[[line(k, bold=True), line(v)]
                                                       for k, v in facts]], [174, 336]))
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()
