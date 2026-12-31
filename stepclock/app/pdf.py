"""Printable summary of the same reviewed repeats used by the workbook."""
import functools
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.rl_accel import fp_str
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfgen.textobject import PDFTextObject
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..practice import VALUES, Practice
from ..words import note, number, say, tell
from .export import (
    ENOUGH,
    NO_ERRORS,
    UNKNOWN,
    few_people,
    method_facts,
    rated,
    step_statistics,
    whole_repeat,
)

FONTS = Path(__file__).parent.parent / "fonts"
pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))
for script in ("Bengali", "Devanagari"):        # Devanagari: Nepali and Hindi
    for thick in ("Regular", "Bold"):
        pdfmetrics.registerFont(TTFont(script + thick.removeprefix("Regular"),
                                       str(FONTS / f"NotoSans{script}-{thick}.ttf")))
FACES = "Vera", "Bengali", "Devanagari"         # the first one that can draw a word draws it
INK, GREEN, AMBER, WHITE = "#183347", "#086552", "#FFE9BD", "#FFFFFF"


def _lacks(face: str, text: str) -> set[str]:
    known = pdfmetrics.getFont(face).face.charToGlyph
    return {c for c in text if ord(c) not in known and not c.isspace()
            and c not in "\u200c\u200d"}        # these two only say how letters join


def without_shape(text: str) -> set[str]:
    """Characters that none of the fonts can draw. A box would stand in their place."""
    return set.intersection(*(_lacks(f, text) for f in FACES))


@functools.lru_cache(maxsize=4096)
def _face(text: str) -> str:
    return min(FACES, key=lambda f: len(_lacks(f, text)))


def line(text, size=9, bold=False, color=INK, right=False):
    """A paragraph. Scripts such as Bengali need shaping: their letters join and change places."""
    text, thick = str(text), "Bold" if bold else ""
    base = _face(text)
    words = [escape(w) if not _lacks(base, w) else
             f'<font name="{_face(w)}{thick}">{escape(w)}</font>' for w in text.split(" ")]
    style = ParagraphStyle("text", fontName=base + thick, fontSize=size, leading=size * 1.45,
                           textColor=HexColor(color), alignment=TA_RIGHT if right else TA_LEFT,
                           shaping=int(any(_lacks("Vera", w) for w in words)))
    return Paragraph(" ".join(words), style)


class _Text(PDFTextObject):
    """reportlab 5.2.0 forgets a rise that replaces another one, and then the rest of a Bengali
    word stands too high."""
    _rise: float
    _y: float

    def setRise(self, rise):
        if self._code and self._code[-1].endswith(" Ts"):
            self._code.pop()
            self._y += self._rise
        self._rise = rise
        self._y -= rise
        self._code.append(f"{fp_str(rise)} Ts")


class _Canvas(Canvas):
    def beginText(self, x=0, y=0, direction=None):
        return _Text(self, x, y, direction=direction)


def draw(canvas, x, y, text, size, bold=False, color=GREEN, right=False):
    """One line at a fixed place, smaller if it is too long. right: the text ends at x.
    A paragraph, so that it is shaped."""
    p = line(text, size, bold, color, right)
    while p.wrap(500, 50)[1] > 1.5 * p.style.leading and size > 4:
        size -= .25
        p = line(text, size, bold, color, right)
    p.drawOn(canvas, x - 500 if right else x, y - p.style.leading + size)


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


def report(sheet, rows, method, approved_by, language="en") -> bytes:
    def w(text):
        return tell(text, language)

    def n(value, form):
        return number(format(value, form), language)
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36,
                            topMargin=52, bottomMargin=48,
                            title=w(say("Standard times - {job}", job=sheet.job)))

    def page(canvas, doc):
        draw(canvas, 42, 807, "STEPCLOCK    /    " + w(say("STANDARD TIMES")), 9, True)
        draw(canvas, 553, 807, w(say("APPROVED") if approved_by else say("DRAFT")), 9, True,
             GREEN if approved_by else "#A03221", True)
        draw(canvas, 42, 28, w(say("Step sheet v{version}    /    Times in seconds",
                                   version=sheet.version)), 8)
        draw(canvas, 553, 28, w(say("Page {n}", n=doc.page)), 8, right=True)
        if note(language):
            draw(canvas, 42, 16, note(language), 7)

    normal = [r for _, r, _ in rows if r.kind == "normal"]
    filmed = [who for _, r, who in rows if r.kind == "normal"]
    people = set(filmed)
    story = [line(sheet.job.replace("_", " "), 20, True),
             line(w(say("{n} normal repeats included    /    {out} odd or unfinished repeats "
                        "excluded", n=len(normal), out=len(rows) - len(normal))), 10)]
    if people and len(people) < ENOUGH:
        story.append(line(w(few_people(len(people))), 10, True, "#895200"))
    if not normal:
        story.append(line(w(say("No approved normal repeats yet.")), 10, True))
    head = w([say("Step"), say("Have"), say("Mean"), say("Spread"), say("Need"), say("Rating"),
              say("Allow."), say("Standard"), say("Within")])
    data = [[line(h, 8, True, WHITE, right=bool(k)) for k, h in enumerate(head)]]
    # A word that does not fit would be broken anywhere, so a column is as wide as its longest.
    widths = [max(least, 13 + max(pdfmetrics.stringWidth(x, _face(h) + "Bold", 8)
                                  for x in h.split())) for h, least in
              zip(head[1:], [34, 44, 48, 38, 44, 44, 50, 52])]
    errors = method.get("errors") or NO_ERRORS
    practice = method.get("practice") or Practice()

    def within(stats, bold=False):
        if stats["range"] is not None:
            return f"\u00b1{n(stats['range'], '.2f')}"
        return line(w(UNKNOWN), 8, bold, right=True
                    ) if errors["why"] and stats.get("n", 2) > 1 else "-"
    warnings, mean = [], 0.
    for stats in step_statistics(sheet, normal, errors, practice):
        text = f"{stats['id']}. {stats['name']}"
        if stats["by"] == "machine":
            text += f" ({w(say('machine'))})"
        if not stats["n"]:
            data.append([line(text), "0", *["-"] * 7])
            continue
        if stats["per"] < 1:
            text += " " + w(say("(once in {n:.3g} repeats)", n=1 / stats["per"]))
        mean += stats["mean"] * stats["per"]
        needed = stats["needed"]
        if needed is None or needed > stats["n"]:
            warnings.append(len(data))
        data.append([line(text), str(stats["n"]), n(stats["mean"], ".2f"),
                     "-" if needed is None else n(stats["spread_pct"], ".1f") + "%",
                     "-" if needed is None else needed, n(stats["rating"], ".2f"),
                     n(100 * stats["allowance"], ".3g") + "%", n(stats["standard"], ".2f"),
                     within(stats)])
    total = whole_repeat(sheet, normal, errors, practice, filmed)
    some = total["standard"] is not None
    data.append([line(w(say("Whole repeat")), 9, True), "", n(mean, ".2f") if some else "-",
                 "", "", "", "", n(total["standard"], ".2f") if some else "-",
                 within(total, True) if some else "-"])
    story.extend([Spacer(1, 16), table(data, [510 - sum(widths), *widths], numeric=True,
                                      warnings=warnings), Spacer(1, 10)])
    if total["anyone"] is not None:
        story.append(line(w(say("For any trained worker, judged by the differences between the "
                                "{n} people filmed: whole repeat \u00b1{x:.2f} s.", n=len(people),
                                x=float(total["anyone"]))), 9, True))
    if total["pieces_per_hour"]:
        story.append(line(w(say("{minutes:.3f} standard minutes per piece    /    {pieces:.0f} "
                                "pieces per hour", minutes=total["minutes_per_piece"],
                                pieces=total["pieces_per_hour"])), 11, True))
        split = [f"{w(VALUES.get(k, say('Not said')))} {100 * v:.0f}%"
                 for k, v in total["value"].items()]
        if split:
            story.append(line("    /    ".join(split)))
        story.append(Spacer(1, 6))
    facts = method_facts(sheet, method, approved_by)
    story.extend([line(w(rated(practice)), 9, True, INK if practice.who else "#895200"),
                  line(w(say("Standard time = mean x how often in one repeat x rating x "
                             "(1 + allowance). A rating of {normal:.2f} is the normal pace.",
                             normal=1.))),
                  line(w(say("Amber means too few repeats to estimate the mean within 5% at 95% "
                             "confidence. A dash means unavailable."))),
                  line(" ".join(w([say("Within: the true standard time of the people filmed lies "
                                       "in this range with 95% confidence, if the rating is "
                                       "right."),
                                   *([say("Not tested: {why}.", why=errors["why"])]
                                     if errors["why"] else [])])))])
    typed = "".join(map(str, (sheet.job, *sheet.names.values(), *(v for _, v in facts))))
    if without_shape(typed):
        story.append(line(w(say("A box stands for a letter that this PDF cannot draw. The Excel "
                                "sheet shows it.")), 9, True, "#895200"))
    story.append(Spacer(1, 12))
    story.append(table([[line(w(h), 9, True, WHITE) for h in (say("Method"), say("Study details"))],
                        *[[line(w(k), bold=True), line(w(v))] for k, v in facts]], [174, 336]))
    doc.build(story, onFirstPage=page, onLaterPages=page, canvasmaker=_Canvas)
    return buf.getvalue()
