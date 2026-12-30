"""The figures of the paper, as SVG for a page and as PDF for LaTeX, from one drawing."""
import io
import math

import numpy as np
from reportlab.graphics import renderPDF, renderSVG
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .metrics.ordered import BELOW
from .metrics.ranges import SHARE

INK, SOFT, GRID = (HexColor(c) for c in ("#191919", "#5c5c5c", "#dedede"))
# Checked with a colour-blindness test. Shape and a name beside each line say the same as the hue.
TOOL, RIVAL, OTHER = (HexColor(c) for c in ("#257de0", "#f47230", "#9a9a9a"))
BLUES = [HexColor(c) for c in ("#9cc6f5", "#5fa2ea", "#257de0", "#0f4a91")]
FONT = "Vera"                               # a font that travels inside the PDF


class Plot:
    """A drawing with one pair of axes. x and y turn values into places."""
    def __init__(self, title, note, wide=360, high=244, left=44, right=92, bottom=36):
        self.d = Drawing(wide, high)
        self.left, self.right, self.bottom, self.top = left, wide - right, bottom, high - 48
        self.d.add(Rect(0, 0, wide, high, fillColor=HexColor("#ffffff"), strokeColor=None))
        self.text(8, high - 14, title, 8.5)
        if note:
            self.text(8, high - 25, f"{note}: drawn at random, not measured", 7,
                      HexColor("#b3261e"))

    def text(self, x, y, text, size=7, color=INK, anchor="start"):
        self.d.add(String(x, y, text, fontName=FONT, fontSize=size, fillColor=color,
                          textAnchor=anchor))

    def line(self, *points, color=INK, width=.6, dash=None):
        self.d.add(Line(*points, strokeColor=color, strokeWidth=width, strokeDashArray=dash))

    def axes(self, x, y, xs, ys, below, beside):
        """x, y: (lowest, highest). xs, ys: the marks to write down."""
        self.x = lambda v: self.left + (v - x[0]) / (x[1] - x[0]) * (self.right - self.left)
        self.y = lambda v: self.bottom + (v - y[0]) / (y[1] - y[0]) * (self.top - self.bottom)
        for v in ys:
            self.line(self.left, self.y(v), self.right, self.y(v), color=GRID, width=.5)
            self.text(self.left - 4, self.y(v) - 2.5, f"{v:g}", color=SOFT, anchor="end")
        for v in xs:
            self.text(self.x(v), self.bottom - 11, f"{v:g}", color=SOFT, anchor="middle")
        self.line(self.left, self.bottom, self.right, self.bottom, color=SOFT)
        self.text((self.left + self.right) / 2, 8, below, color=SOFT, anchor="middle")
        self.text(8, self.top + 6, beside, color=SOFT)

    def dot(self, x, y, color, square=False):
        white = HexColor("#ffffff")
        shape = (Rect(x - 2.6, y - 2.6, 5.2, 5.2) if square else Circle(x, y, 3))
        shape.fillColor, shape.strokeColor, shape.strokeWidth = color, white, .8
        self.d.add(shape)

    def files(self) -> tuple[bytes, bytes]:
        f = io.BytesIO()
        c = Canvas(f, pagesize=(self.d.width, self.d.height), invariant=1)
        renderPDF.draw(self.d, c, 0, 0)
        c.save()
        svg = renderSVG.drawToString(self.d)
        return (svg if isinstance(svg, bytes) else svg.encode()), f.getvalue()


def _steps(top) -> list[float]:
    """Round marks from 0 up to at least top."""
    raw = top / 4
    size = 10 ** math.floor(math.log10(raw))
    size *= next(m for m in (1, 2, 2.5, 5, 10) if m * size >= raw)
    return [round(i * size, 6) for i in range(math.ceil(top / size - 1e-9) + 1)]


def _apart(places, least=9.) -> list[float]:
    """Move labels up until none covers another."""
    order, out = sorted(range(len(places)), key=lambda i: places[i]), list(places)
    for a, b in zip(order, order[1:]):
        out[b] = max(out[b], out[a] + least)
    return out


def _labels(study, note):
    method, summary = study["method"], study["exam"]["summary"]
    counts = sorted({s["labels"] for s in summary})
    lines: dict[str, dict] = {}
    for s in summary:
        if s["misbooked_pct"]:
            lines.setdefault(s["method"], {})[s["labels"]] = s["misbooked_pct"]
    front = [m for m in (method, "labelled means") if m in lines]
    tops = [v["mean"] for line in lines.values() for v in line.values()]
    tops += [v["high"] for m in front for v in lines[m].values() if v["high"]]
    ys = _steps(max(*tops, BELOW["misbooked"]))
    p = Plot("Time booked on the wrong step, by number of labelled repeats", note)
    p.axes((0, max(counts) + .4), (0, ys[-1]), counts, ys, "Labelled repeats", "%")
    limit = p.y(BELOW["misbooked"])
    p.line(p.left, limit, p.right, limit, color=INK, dash=[3, 2])
    names = [m for m in lines if m not in front] + front[::-1]
    ends = []
    for m in names:
        color = TOOL if m == method else RIVAL if m in front else OTHER
        points = [(p.x(c) + (2 if m == "labelled means" else -2 if m in front else 0), v)
                  for c, v in sorted(lines[m].items())]
        for x, v in points:
            if m in front and v["low"] is not None:
                p.line(x, p.y(v["low"]), x, p.y(v["high"]), color=color, width=1)
        p.d.add(PolyLine([c for x, v in points for c in (x, p.y(v["mean"]))], strokeColor=color,
                         strokeWidth=1.8 if m in front else 1))
        if m in front:
            for x, v in points:
                p.dot(x, p.y(v["mean"]), color, square=m != method)
        ends.append(p.y(points[-1][1]["mean"]))
    for m, y in zip([*names, "limit of the paper"], _apart([*ends, limit])):
        p.text(p.right + 6, y - 2.5, m, color=INK if m in front else SOFT)
    return p


def _factories(study, note):
    method = study["method"]
    mine, means = ({r["factory"]: r["scores"]["misbooked_pct"] for r in study["records"]
                    if r["labels"] == 10 and r["method"] == m} for m in (method, "labelled means"))
    known = [v for v in [*mine.values(), *means.values()] if math.isfinite(v)]
    order = sorted(mine, key=lambda f: (not math.isfinite(mine[f]), mine[f]))
    xs = _steps(max(*known, BELOW["misbooked"]))
    p = Plot("Every exam factory, with 10 labelled repeats", note, high=92 + 13 * len(order),
             left=96, right=20)
    p.axes((0, xs[-1]), (0, len(order)), xs, [], "Time booked on the wrong step, %", "")
    limit = p.x(BELOW["misbooked"])
    p.line(limit, p.bottom, limit, p.top, dash=[3, 2])
    p.text(limit + 3, p.top + 2, "limit", color=SOFT)
    for i, f in enumerate(reversed(order)):
        y = p.y(i + .5)
        p.text(p.left - 6, y - 2.5, f, color=SOFT, anchor="end")
        if not math.isfinite(mine[f]):
            p.text(p.left + 4, y - 2.5, "nothing found")
            continue
        p.line(p.x(mine[f]), y, p.x(means[f]), y, color=GRID, width=1.2)
        p.dot(p.x(means[f]), y, RIVAL, square=True)
        p.dot(p.x(mine[f]), y, TOOL)
    p.dot(p.left + 3, p.top + 6, TOOL)
    p.text(p.left + 9, p.top + 3.5, method)
    p.dot(p.left + 75, p.top + 6, RIVAL, square=True)
    p.text(p.left + 81, p.top + 3.5, "labelled means")
    return p


def _hold(study, note):
    held = {r["factory"]: 100 * r["scores"]["range"]["inside"] for r in study["records"]
            if r["labels"] == 10 and r["method"] == study["method"] and "range" in r["scores"]}
    order = sorted(held, key=lambda f: (math.isfinite(held[f]), held[f]))
    low = 10 * math.floor(min([v for v in held.values() if math.isfinite(v)] + [80]) / 10)
    p = Plot("Edges that lie inside their stated range", note, high=90 + 13 * len(order),
             left=96, right=20)
    p.axes((low, 100), (0, len(order)), range(low, 101, 10), [], "Edges inside, %", "")
    want = p.x(100 * SHARE)
    p.line(want, p.bottom, want, p.top, dash=[3, 2])
    p.text(want, p.top + 2, "promised", color=SOFT, anchor="middle")
    for i, f in enumerate(order):
        y = p.y(i + .5)
        p.text(p.left - 6, y - 2.5, f, color=SOFT, anchor="end")
        if math.isfinite(held[f]):
            p.line(p.left, y, p.x(held[f]), y, color=GRID, width=1.2)
            p.dot(p.x(held[f]), y, TOOL)
        else:
            p.text(p.left + 4, y - 2.5, "no range")
    return p


def _edges(study, note):
    by_count: dict[int, dict] = {}
    for r in study["records"]:
        if r["method"] == study["method"] and r["scores"]["edges"]:
            by_count.setdefault(r["labels"], {}).setdefault(r["factory"], []).extend(
                e for e, _ in r["scores"]["edges"])
    x = np.linspace(0, 1.5, 76)
    p = Plot("How close the found edges are, each factory counting the same", note)
    p.axes((0, 1.5), (0, 100), (0, .5, 1, 1.5), (0, 25, 50, 75, 100), "Seconds from the truth",
           "% of the edges are closer than this")
    ends = []
    for color, (_, factories) in zip(BLUES, sorted(by_count.items())):
        share = np.mean([[np.mean(np.array(e) <= v) for v in x] for e in factories.values()], 0)
        p.d.add(PolyLine([c for a, b in zip(x, share) for c in (p.x(a), p.y(100 * b))],
                         strokeColor=color, strokeWidth=1.8))
        ends.append(float(100 * share[-1]))
    # The lines meet at the right, so a key names them, from few labels to many.
    for i, (color, n) in enumerate(zip(BLUES, sorted(by_count))):
        y = p.bottom + 12 + 12 * (len(by_count) - 1 - i)
        p.line(p.right + 6, y + 2.5, p.right + 20, y + 2.5, color=color, width=1.8)
        p.text(p.right + 24, y, f"{n} label{'s' if n > 1 else ''}")
    return p


def figures(study, note) -> list[tuple[str, str, bytes, bytes]]:
    """[(name, caption, svg, pdf)]"""
    pdfmetrics.registerFont(TTFont(FONT, "Vera.ttf"))
    method = study["method"]
    out: list[tuple[str, str, bytes, bytes]] = []
    for name, draw, caption in (
            ("labels", _labels, "Time booked on the wrong step for the typical job. Bars are the "
             f"95% range over whole factories, for {method} and for the labelled means"),
            ("factories", _factories, "Time booked on the wrong step in every exam "
             "factory, with 10 labels"),
            ("ranges", _hold, "Share of the found edges inside their stated range in each exam "
             "factory, with 10 labels"),
            ("edges", _edges, f"Distance of the found edges of {method} from the truth")):
        svg, pdf = draw(study, note).files()
        out.append((name, f"{note}. {caption}" if note else caption, svg, pdf))
    return out
