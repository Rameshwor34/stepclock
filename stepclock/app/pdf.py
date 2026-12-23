"""Printable summary of the same reviewed repeats used by the workbook."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..metrics.timing import standard_time, summary
from .export import method_facts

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

    normal = [r.step_times() for _, r, _ in rows if r.kind == "normal"]
    people = {w for _, r, w in rows if r.kind == "normal"}
    story = [line(sheet.job.replace("_", " "), 20, True),
             line(f"{len(normal)} normal repeats included    /    "
                  f"{len(rows) - len(normal)} odd or unfinished repeats excluded", 10)]
    if len(people) == 1:
        story.append(line("One person was filmed, so do not use as a target.", 10, True, "#895200"))
    if not normal:
        story.append(line("No approved normal repeats yet.", 10, True))
    data = [["Step", "Have", "Mean", "Median", "Spread", "Need", "Standard"]]
    warnings, means = [], []
    for step in sheet.steps:
        times = [round(t[step.id], 2) for t in normal if step.id in t]
        name = line(f"{step.id}. {step.name}")
        if not times:
            data.append([name, 0, "-", "-", "-", "-", "-"])
            continue
        stats = summary(times) if sum(times) else None
        mean = stats["mean"] if stats else 0
        means.append(mean)
        needed = stats and stats["needed"]
        if needed is None or needed > len(times):
            warnings.append(len(data))
        spread = "-" if needed is None else f"{stats['spread_pct']:.1f}%"
        median = stats["median"] if stats else 0
        data.append([name, len(times), f"{mean:.2f}", f"{median:.2f}", spread,
                     "-" if needed is None else needed, f"{standard_time(mean):.2f}"])
    total = sum(means)
    data.append(["Whole repeat", "", f"{total:.2f}" if means else "-", "", "", "",
                 f"{standard_time(total):.2f}" if means else "-"])
    story.extend([Spacer(1, 16), table(data, [156, 42, 54, 60, 64, 54, 80],
                                      numeric=True, warnings=warnings),
                  Spacer(1, 10),
                  line("Standard time = mean x rating x (1 + allowance). "
                       "This PDF uses rating 1.00 and allowance 12%."),
                  line("Amber means too few repeats to estimate the mean within 5% at 95% "
                       "confidence. A dash means unavailable. Totals sum the observed step means."),
                  Spacer(1, 20)])
    facts = method_facts(sheet, method, len(normal), approved_by)
    story.append(table([["Method", "Study details"], *[[line(k, bold=True), line(v)]
                                                       for k, v in facts]], [174, 336]))
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()
