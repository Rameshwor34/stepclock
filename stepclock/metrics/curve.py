"""A small multiples plot of job means and ranges, readable without a server."""
import math
from xml.sax.saxutils import escape


def chart(rows):
    counts = [row["labels"] for row in rows[0]]
    names = [key for key in rows[0][0] if key != "labels"]
    maximum = max((v for job in rows for row in job for k, v in row.items()
                   if k != "labels" and math.isfinite(v)), default=0)
    top = max(.5, math.ceil(maximum * 10) / 10)
    height = 100 + 195 * ((len(names) + 2) // 3)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {height}">',
             '<rect width="100%" height="100%" fill="#fafbf8"/>',
             '<g font-family="sans-serif" font-size="13" fill="#163648">',
             '<text x="22" y="30" font-size="20" font-weight="bold">Synthetic jobs'
             ' / Median internal edge error in seconds</text>',
             f'<text x="22" y="54">Mean and range over {len(rows)} jobs by labelled repeats.'
             ' A cross means at least one job had no measurable error.</text>']
    for i, name in enumerate(names):
        parts.extend([f'<g transform="translate({20 + i % 3 * 295},{90 + i // 3 * 195})">',
                      f'<text font-weight="bold">{escape(name)}</text>'])
        for tick in (0, top / 2, top):
            y = 145 - 120 * tick / top
            parts += [f'<text y="{y + 4}">{tick:.2f}</text>',
                      f'<path d="M38 {y}h225" stroke="#ccdad9"/>']
        previous = None
        for j, count in enumerate(counts):
            values = [job[j][name] for job in rows]
            x = 50 + 200 * (count - counts[0]) / max(1, counts[-1] - counts[0])
            parts.append(f'<text x="{x}" y="165" text-anchor="middle">{count}</text>')
            if not all(map(math.isfinite, values)):
                parts.append(f'<text x="{x}" y="90" fill="#ac4520">x</text>')
                previous = None
                continue
            points = [145 - v / top * 120 for v in values]
            y = sum(points) / len(points)
            parts.append(f'<path d="M{x} {min(points)}V{max(points)}" stroke="#8bbdb1" '
                         'stroke-width="6"/>')
            if previous:
                parts.append(f'<path d="M{previous}L{x} {y}" stroke="#00574d" stroke-width="2"/>')
            parts.append(f'<circle cx="{x}" cy="{y}" r="4" fill="#00574d"/>')
            previous = f"{x} {y}"
        parts.append('</g>')
    return "\n".join([*parts, '</g></svg>'])
