"""Printable summary of the same reviewed repeats used by the workbook."""
import functools
from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.rl_accel import fp_str
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfgen.textobject import PDFTextObject
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .. import __version__
from ..practice import BY, UNITS, VALUES
from ..recordings import ENOUGH, few_people
from ..times import cases, step_statistics, study, whole_repeat
from ..words import Day, note, number, say, tell
from .export import KINDS, UNKNOWN, method_facts, rated, step_title, whole_advice

FONTS = Path(__file__).parent.parent / "fonts"
pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))
for script in ("Bengali", "Devanagari"):        # Devanagari: Nepali and Hindi
    for thick in ("Regular", "Bold"):
        pdfmetrics.registerFont(TTFont(script + thick.removeprefix("Regular"),
                                       str(FONTS / f"NotoSans{script}-{thick}.ttf")))
FACES = ["Vera", "Bengali", "Devanagari"]       # the first one that can draw a word draws it
# Letters of other scripts come from the fonts of this computer, if it has one of these. Scripts
# that run from right to left are not here, because this PDF would set them in the wrong order.
ELSEWHERE = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts"), Path("/Library/Fonts"),
             Path("/System/Library/Fonts")]
OTHERS = ("msyh.ttc", "simsun.ttc", "malgun.ttf", "meiryo.ttc", "LeelawUI.ttf", "Nirmala.ttc",
          "Nirmala.ttf", "NotoSansThai-Regular.ttf", "NotoSansTamil-Regular.ttf",
          "DroidSansFallbackFull.ttf", "wqy-zenhei.ttc", "DejaVuSans.ttf")
INK, GREEN, AMBER, WHITE = "#183347", "#086552", "#FFE9BD", "#FFFFFF"


def _lacks(face: str, text: str) -> set[str]:
    known = pdfmetrics.getFont(face).face.charToGlyph
    return {c for c in text if ord(c) not in known and not c.isspace()
            and c not in "\u200c\u200d"}        # these two only say how letters join


def without_shape(text: str) -> set[str]:
    """Characters that none of the fonts can draw. A box would stand in their place."""
    return set.intersection(*(_lacks(f, text) for f in FACES))


def right_to_left(text: str) -> bool:
    return any(0x590 <= ord(c) < 0x900 for c in text)


def find_fonts(text: str):
    """Add a font of this computer for letters that the fonts of Stepclock cannot draw."""
    for name in OTHERS:
        missing = without_shape(text)
        if not missing or right_to_left("".join(missing)):
            return
        if name in FACES:
            continue
        file = next((f for d in ELSEWHERE if d.is_dir() for f in d.rglob(name)), None)
        if file is None:
            continue
        try:
            font = TTFont(name, str(file))
        except Exception:               # noqa: BLE001, S112 - a font that cannot be read is no help
            continue
        if missing & {c for c in missing if ord(c) in font.face.charToGlyph}:
            pdfmetrics.registerFont(font)
            pdfmetrics.registerFont(TTFont(name + "Bold", str(file)))
            FACES.append(name)
            _face.cache_clear()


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


def curve(values, width=240, height=70, color=GREEN) -> Drawing:
    """The time of one step, repeat after repeat, from zero up."""
    d, top = Drawing(width, height), max(values) * 1.05 or 1.
    d.add(Line(0, 4, width, 4, strokeColor=HexColor("#B9C6C2"), strokeWidth=.5))
    mean = 4 + (height - 8) * sum(values) / len(values) / top
    d.add(Line(0, mean, width, mean, strokeColor=HexColor("#B9C6C2"), strokeWidth=.5,
               strokeDashArray=[3, 2]))
    points = []
    for n, v in enumerate(values):
        points += [n * width / max(1, len(values) - 1), 4 + (height - 8) * v / top]
    d.add(PolyLine(points, strokeColor=HexColor(color), strokeWidth=1.1))
    return d


def _repeats(sheet, all_, st, w, n, wide) -> list:
    """Every single repeat, so that a reader can check the means, and a small chart per step."""
    story: list = [PageBreak(), line(w(say("Every repeat")), 14, True), Spacer(1, 6)]
    by_step = [(s, [t for t in st.seen(s.id) if t is not None]) for s in sheet.steps]
    charts = [[line(f"{s.id}. {step_title(s)}: "
                    + w(say("{low:.2f} to {high:.2f} s", low=min(v), high=max(v))), 8, True),
               curve(v, wide / 2 - 20)] for s, v in by_step if len(v) > 2]
    if charts:
        rows = [charts[k:k + 2] + [""] * (len(charts[k:k + 2]) % 2)
                for k in range(0, len(charts), 2)]
        story += [Table(rows, colWidths=[wide / 2] * 2, style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP")])), Spacer(1, 8)]
    for k in range(0, len(sheet.steps), 9):
        part = sheet.steps[k:k + 9]
        head = w([say("Repeat"), say("Kind"), say("Starts at, s")]) + [str(s.id) for s in part]
        body = []
        for c in all_:
            times = c.repeat.step_times()
            body.append([str(c.id), line(w(KINDS["setup" if c.setup else c.repeat.kind]), 7.5),
                         n(c.repeat.start, ".1f"),
                         *[n(times[s.id], ".2f") if s.id in times else "-" for s in part]])
        each = (wide - 154) / 9
        t = table([[line(h, 8, True, WHITE, right=j > 1) for j, h in enumerate(head)], *body],
                  [48, 56, 50] + [each] * len(part))
        t.setStyle(TableStyle([("FONTSIZE", (0, 1), (-1, -1), 7.5), ("TOPPADDING", (0, 1),
                               (-1, -1), 1.5), ("BOTTOMPADDING", (0, 1), (-1, -1), 1.5),
                               ("ALIGN", (2, 1), (-1, -1), "RIGHT")]))
        t.hAlign = "LEFT"
        story += [t, Spacer(1, 10)]
    return story


def _logo(path) -> list:
    if not path or not Path(path).exists():
        return []
    picture = Image(str(path))
    scale = min(150 / picture.imageWidth, 40 / picture.imageHeight)
    picture.drawWidth, picture.drawHeight = (picture.imageWidth * scale,
                                             picture.imageHeight * scale)
    picture.hAlign = "LEFT"
    return [picture, Spacer(1, 8)]


def report(sheet, rows, method, approved_by, language="en") -> bytes:
    def w(text):
        return tell(text, language)

    def n(value, form):
        return number(format(value, form), language)
    all_, st = cases(rows), study(sheet, rows, method)
    errors, practice = st.errors, st.practice
    facts = method_facts(sheet, method, approved_by, all_)
    company = method.get("company") or "STEPCLOCK"
    typed = "".join(map(str, (company, sheet.job, *sheet.names.values(), *(v for _, v in facts))))
    find_fonts(typed)
    buf, made = BytesIO(), method.get("made") or datetime.now().astimezone()
    width, height = size = LETTER if method.get("paper") == "letter" else A4
    title = w(say("Standard times - {job}", job=sheet.job))
    doc = SimpleDocTemplate(
        buf, pagesize=size, leftMargin=36, rightMargin=36, topMargin=52, bottomMargin=48,
        title=title, author=company, lang=language, creator=f"Stepclock {__version__}",
        subject=w(say("Step sheet v{version}    /    Times in seconds", version=sheet.version)))
    wide = width - 85

    def page(canvas, doc):
        draw(canvas, 42, height - 35, f"{company}    /    " + w(say("STANDARD TIMES")), 9, True)
        draw(canvas, width - 42, height - 35, w(say("APPROVED") if approved_by else say("DRAFT")),
             9, True, GREEN if approved_by else "#A03221", True)
        draw(canvas, 42, 28, w(say("Step sheet v{version}    /    Times in seconds",
                                   version=sheet.version))
             + f"    /    {w(Day(made, True))}"
             + (f"    /    {method['mark']}" if method.get("mark") else ""), 8)
        draw(canvas, width - 42, 28, w(say("Page {n}", n=doc.page)), 8, right=True)
        if note(language):
            draw(canvas, 42, 16, note(language), 7)

    normal, filmed = st.normal, st.people
    people = set(filmed)
    known = step_statistics(sheet, normal, errors, practice, filmed, st.videos)
    total = whole_repeat(sheet, normal, errors, practice, filmed, st.videos)
    number_ = practice.facts.get("number")
    story = [*_logo(method.get("logo")),
             line(" - ".join(x for x in (sheet.job.replace("_", " "), number_) if x), 20, True),
             line(w(say("{n} normal repeats included    /    {out} odd or unfinished repeats "
                        "excluded", n=len(normal), out=len(all_) - len(normal))), 10)]
    if approved_by:
        story.append(line(w(say("Approved by {who}", who=approved_by)), 10, True, GREEN))
    if method.get("checked_by"):
        story.append(line(w(say("Checked by {who}", who=method["checked_by"])), 10, True, GREEN))
    if people and len(people) < ENOUGH:
        story.append(line(w(few_people(len(people))), 10, True, "#895200"))
    if not normal:
        story.append(line(w(say("No approved normal repeats yet.")), 10, True))
    unit = practice.time_unit
    head = w([say("Step"), say("Repeats"), say("Mean, s"), say("Spread, %"),
              say("Repeats needed"), say("Rating"),
              say("Allowance"), say("Standard time"), say("Known within")]
             ) + ([unit] if unit != "s" else [])
    # A word that does not fit would be broken anywhere, so a column is as wide as its longest.
    # Where the words of a language are long, the heading gets smaller and not the steps.
    for size in (8, 7.5, 7, 6.5, 6):
        widths = [max(least, 13 + max(pdfmetrics.stringWidth(x, _face(h) + "Bold", size)
                                      for x in h.split())) for h, least in
                  zip(head[1:], [34, 44, 44, 38, 40, 40, 46, 48, 44])]
        if wide - sum(widths) >= wide / 5:
            break
    data = [[line(h, size, True, WHITE, right=bool(k)) for k, h in enumerate(head)]]

    def within(stats, bold=False):
        if stats["range"] is not None:
            return f"\u00b1{n(stats['range'], '.2f')}"
        return line(w(UNKNOWN), 8, bold, right=True
                    ) if errors["why"] and stats.get("n", 2) > 1 else "-"

    def also(seconds):
        return [] if unit == "s" else [n(seconds / UNITS[unit], ".4f" if unit == "min" else ".1f")]
    warnings, mean = [], 0.
    for step, stats in zip(sheet.steps, known):
        text = f"{stats['id']}. {step_title(step)}"
        if stats["by"] != "hand":
            text += f" ({w(BY[stats['by']])})"
        if not stats["n"]:
            data.append([line(text), "0", *["-"] * (len(head) - 2)])
            continue
        if stats["per"] < 1:
            text += " " + w(say("(once in {n:.3g} repeats)", n=1 / stats["per"]))
        if step.times > 1:
            text += ", " + w(say("{x:.2f} s for one", x=stats["standard"] / step.times))
        mean += stats["mean"] * stats["per"]
        needed = stats["needed"]
        if needed is None or needed > stats["n"]:
            warnings.append(len(data))
        data.append([line(text), str(stats["n"]), n(stats["mean"], ".2f"),
                     "-" if needed is None else n(stats["spread_pct"], ".1f") + "%",
                     "-" if needed is None else needed, n(stats["rating"], ".2f"),
                     n(100 * stats["allowance"], ".3g") + "%", n(stats["standard"], ".2f"),
                     within(stats), *also(stats["standard"])])
    some = total["standard"] is not None
    data.append([line(w(say("Whole repeat")), 9, True), "", n(mean, ".2f") if some else "-",
                 "", total["needed"] or "", "", "",
                 n(total["standard"], ".2f") if some else "-",
                 within(total, True) if some else "-", *(also(total["standard"] or 0))])
    story.extend([Spacer(1, 16), table(data, [wide - sum(widths), *widths], numeric=True,
                                      warnings=warnings), Spacer(1, 10)])
    if total["needed"]:
        story.append(line(w(whole_advice(total, len(normal), practice)), 9, True,
                          GREEN if total["needed"] <= len(normal) else "#895200"))
    if total["range"] is not None:
        story.append(line(w(say(
            "That means: the true standard time of a whole repeat lies between {low:.2f} and "
            "{high:.2f} s, if the rating is right.", low=total["standard"] - total["range"],
            high=total["standard"] + total["range"]))))
        if practice.unsure:
            story.append(line(w(say(
                "If the rating may be off by {off:.3g}%, it lies between {low:.2f} and "
                "{high:.2f} s.", off=100 * practice.unsure,
                low=total["standard"] - total["with_rating"],
                high=total["standard"] + total["with_rating"]))))
    if total["anyone"] is not None:
        story.append(line(w(say("For any trained worker, judged by the differences between the "
                                "{n} people filmed: whole repeat \u00b1{x:.2f} s.", n=len(people),
                                x=float(total["anyone"]))), 9, True))
    story += [line(w(hint) + ".", 9, True, "#895200") for hint in method.get("hints", ())]
    if total["pieces_per_hour"]:
        story.append(line(w(
            say("{minutes:.3f} standard minutes per piece    /    {pieces:.0f} pieces per hour",
                minutes=total["minutes_per_piece"], pieces=total["pieces_per_hour"])
            if not practice.unit else
            say("{minutes:.3f} standard minutes for one    /    {pieces:.1f} in one hour, counted "
                "in {unit}", minutes=total["minutes_per_piece"], pieces=total["pieces_per_hour"],
                unit=practice.unit)), 11, True))
        story += [line(w(say("With added work: {job}, once in {n:g} pieces",
                             job=e.job.replace("_", " "), n=float(e.pieces))))
                  for e in practice.extra]
        split = [f"{w(VALUES.get(k, say('Not said')))} {100 * v:.0f}%"
                 for k, v in total["value"].items()]
        if split:
            story.append(line("    /    ".join(split)))
        story.append(Spacer(1, 6))
    sure = 100 * practice.confidence
    story.extend([line(w(rated(practice)), 9, True, INK if practice.who else "#895200"),
                  line(w(say("Standard time = mean x how often in one repeat x rating x "
                             "(1 + allowance). A rating of {normal:.2f} is the normal pace.",
                             normal=1.))),
                  line(w(say("Repeats needed: how many repeats it takes for a mean within "
                             "{within:.3g}% at {sure:.0f}% confidence. Amber means that there "
                             "are fewer. A dash means unavailable.",
                             within=100 * practice.within, sure=sure))),
                  line(" ".join(w([say("Known within: the true standard time of the people "
                                       "filmed lies in this range with {sure:.0f}% confidence, "
                                       "if the rating is right.", sure=sure),
                                   *([say("Not tested: {why}.", why=errors["why"])]
                                     if errors["why"] else [])])))])
    if without_shape(typed):
        story.append(line(w(say("A box stands for a letter that this PDF cannot draw. The Excel "
                                "sheet shows it.")), 9, True, "#895200"))
    story.append(Spacer(1, 12))
    story.append(table([[line(w(h), 9, True, WHITE) for h in (say("Method"), say("Study details"))],
                        *[[line(w(k), bold=True), line(w(v))] for k, v in facts]],
                       [174, wide - 174]))
    if method.get("cues"):
        story += _cues(method["cues"], w, wide)
    if normal:
        story += _repeats(sheet, all_, st, w, n, wide)
    if method.get("exam_text"):
        story += [PageBreak(), *exam_story(method["exam_text"], wide)]
    doc.build(story, onFirstPage=page, onLaterPages=page, canvasmaker=_Canvas)
    return buf.getvalue()


def _cues(cues, w, wide) -> list:
    """A picture of the moment where each step ends, from the copy with blurred faces."""
    cells = [[line(text, 8, True), Image(BytesIO(picture), wide / 3 - 12, (wide / 3 - 12) * h / b)]
             for text, picture, (b, h) in cues]
    rows = [cells[k:k + 3] + [""] * (-len(cells[k:k + 3]) % 3) for k in range(0, len(cells), 3)]
    return [PageBreak(), line(w(say("Where each step ends")), 14, True), Spacer(1, 6),
            Table(rows, colWidths=[wide / 3] * 3, style=TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP")]))]


def exam_story(text: str, wide=510) -> list:
    """The report of the exam, whose tables are written with bars and dashes, as real tables."""
    out: list = []
    rows: list[list[str]] = []

    def close():
        if rows:
            many = len(rows[0])
            body = [[line(c, 8, j == 0, WHITE if j == 0 else INK) for c in
                     (row + [""] * many)[:many]] for j, row in enumerate(rows)]
            out.extend([table(body, [wide / many] * many), Spacer(1, 8)])
            rows.clear()
    for raw in text.splitlines():
        row = raw.strip()
        if row.startswith("|"):
            found = [c.strip().replace("**", "") for c in row.strip("|").split("|")]
            if not all(set(c) <= set("-: ") for c in found):
                rows.append(found)
            continue
        close()
        if row:
            big = len(row) - len(row.lstrip("#"))
            bold = bool(big) or row.startswith("**")
            out.append(line(row.lstrip("# ").replace("**", "").replace("`", ""),
                            {1: 16, 2: 12}.get(big, 9), bold))
            out.append(Spacer(1, 4))
    close()
    return out


def line_report(b: dict, language="en", paper="a4", company=None) -> bytes:
    """One page about a line: how long each station takes against the takt, and the table."""
    from ..line import COLORS, FITS, name_of
    from ..line import KINDS as WORTH

    def w(text):
        return tell(text, language)

    def n(value, form):
        return number(format(value, form), language)
    names = [name_of(s) for s in b["stations"]]
    title = b.get("name") or w(say("Line balance"))
    find_fonts("".join([title, *names]))
    buf = BytesIO()
    width, height = size = LETTER if paper == "letter" else A4
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=36, rightMargin=36, topMargin=40,
                            bottomMargin=40, title=title, author=company or "Stepclock",
                            lang=language, creator=f"Stepclock {__version__}")
    wide = width - 85
    top = 1.08 * max([s["pace"] for s in b["stations"]] + [b["takt"] or 0])
    each, tall = wide / len(names), 170
    d = Drawing(wide, tall + 4)
    for i, s in enumerate(b["stations"]):
        at = 0.
        for key, color in COLORS.items():
            h = tall * s["value"].get(key, 0) / s["people"] / top
            d.add(Rect(i * each + .18 * each, at, .64 * each, h, fillColor=HexColor("#" + color),
                       strokeColor=None))
            at += h
    if b["takt"]:
        y = tall * b["takt"] / top
        d.add(Line(0, y, wide, y, strokeColor=HexColor(INK), strokeWidth=1.5,
                   strokeDashArray=[5, 3]))
    d.add(Line(0, 0, wide, 0, strokeColor=HexColor(INK), strokeWidth=.7))
    story = [line(title, 18, True)]
    if b.get("approved_by"):
        story.append(line(w(say("Approved by {who}", who=b["approved_by"])), 10, True))
    if b["drafts"]:
        story.append(line(w(say("Draft: {jobs}", jobs=", ".join(b["drafts"]))), 10, True,
                          "#895200"))
    said = [say("{pieces:.0f} pieces per hour", pieces=float(b["pieces_per_hour"])),
            say("Balance {share:.0f}%", share=100 * b["balance"]),
            say("People: {n:g}", n=float(b["people"]))]
    if b["takt"]:
        said.insert(0, say("Takt {x:.1f} s", x=float(b["takt"])))
    story += [Spacer(1, 6), line("    /    ".join(w(said)), 11, True)]
    if b["pieces_range"]:
        story.append(line(w(say("Pieces per hour lie between {low:.0f} and {high:.0f} with 95% "
                                "confidence.", low=b["pieces_range"][0],
                                high=b["pieces_range"][1]))))
    story += [Spacer(1, 12), d, Table([[line(x, 8) for x in names]], colWidths=[each] * len(names)),
              Spacer(1, 4)]
    story.append(Table([[Drawing(8, 8, Rect(0, 0, 8, 8, fillColor=HexColor("#" + COLORS[k]),
                                            strokeColor=None)), line(w(v), 8)]
                        for k, v in WORTH.items()], colWidths=[14, wide - 14]))
    head = w([say("Station"), say("People"), say("Seconds per piece"), say("Known within, ± s"),
              say("Seconds between pieces"), say("Load, %"), say("Fits the takt")])
    rows = [[line(name), n(s["people"], "g"), n(s["seconds"], ".2f"),
             "-" if s["range"] is None else n(s["range"], ".2f"), n(s["pace"], ".2f"),
             n(100 * s["load"], ".0f"), line(w(FITS[s["fits"]]), 8, right=True)
             if s["fits"] else "-"] for name, s in zip(names, b["stations"])]
    t = table([[line(h, 8, True, WHITE, right=bool(k)) for k, h in enumerate(head)], *rows],
              [wide - 6 * 62] + [62] * 6)
    t.setStyle(TableStyle([("ALIGN", (1, 1), (-1, -1), "RIGHT")]))
    story += [Spacer(1, 10), t, Spacer(1, 8),
              line(w(say("Stock between the stations is not in this. With a buffer, a short stop "
                         "of one station does not reach the next one."))),
              line(w(say("Time without faults {a:.0f}%, pieces without rejects {g:.0f}%.",
                         a=100 * b["available"], g=100 * b["good"])))]
    if note(language):
        story.append(line(note(language), 7))
    doc.build(story, canvasmaker=_Canvas)
    return buf.getvalue()
