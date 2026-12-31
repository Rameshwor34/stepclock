"""The sheet as a page of plain HTML, for people who hear a page instead of seeing it.

The PDF has no marks that tell a screen reader what is a heading and what belongs to which column.
This file has them: one language, real headings, and tables with a heading for each row and column.
It holds the same numbers and needs no other file, so it can be sent by mail.
"""
from html import escape

from ..practice import BY, VALUES
from ..recordings import ENOUGH, few_people
from ..times import cases, step_statistics, study, whole_repeat
from ..words import note, number, say, tell
from .export import KINDS, method_facts, step_title, whole_advice

STYLE = ("body{font:16px/1.5 system-ui,sans-serif;max-width:70em;margin:2em auto;padding:0 1em}"
         "table{border-collapse:collapse;margin:1em 0}"
         "th,td{border:1px solid #889;padding:.3em .6em;text-align:left}td.n{text-align:right}"
         "caption{text-align:left;font-weight:600}")


def sheet_page(sheet, rows, method, approved_by, language="en") -> str:
    def w(text):
        return escape(str(tell(text, language)))

    def n(value, form=".2f"):
        return "–" if value is None else number(format(value, form), language)

    def table(caption, head, body):
        top = "".join(f'<th scope="col">{h}</th>' for h in head)
        lines = "".join(f'<tr><th scope="row">{r[0]}</th>'
                        + "".join(f'<td class="n">{c}</td>' for c in r[1:]) + "</tr>" for r in body)
        return (f"<table><caption>{caption}</caption><thead><tr>{top}</tr></thead>"
                f"<tbody>{lines}</tbody></table>")
    st, all_ = study(sheet, rows, method), cases(rows)
    p, people = st.practice, len(set(st.people))
    known = step_statistics(sheet, st.normal, st.errors, p, st.people, st.videos)
    total = whole_repeat(sheet, st.normal, st.errors, p, st.people, st.videos)
    title = w(say("Standard times - {job}", job=sheet.job))
    out = [f"<h1>{title}</h1>", f"<p><strong>{w(say('Approved by {who}', who=approved_by))}"
           "</strong></p>" if approved_by else
           f"<p><strong>{w(say('DRAFT. No person has approved these times'))}</strong></p>"]
    if note(language):
        out.append(f"<p>{escape(note(language))}</p>")
    if people and people < ENOUGH:
        out.append(f"<p>{w(few_people(people))}</p>")
    if total["needed"]:
        out.append(f"<p>{w(whole_advice(total, len(st.normal), p))}</p>")
    body = [[escape(step_title(s)), str(k["n"]), n(k["mean"]), n(k["rating"]),
             n(100 * k["allowance"], ".3g") + "%", n(k["standard"]), n(k["range"]), w(BY[k["by"]]),
             w(VALUES.get(k["value"], ""))] for s, k in zip(sheet.steps, known)]
    body.append([w(say("Whole repeat")), str(len(st.normal)), "", "", "", n(total["standard"]),
                 n(total["range"]), "", ""])
    out.append(table(w(say("Standard times")), [w(h) for h in (
        say("Step"), say("Repeats"), say("Mean, s"), say("Rating"), say("Allowance"),
        say("Standard time, s"), say("Known within, ± s"), say("Done by"), say("Value"))], body))
    if total["pieces_per_hour"]:
        out.append("<p>" + w(say(
            "{minutes:.3f} standard minutes per piece    /    {pieces:.0f} pieces per hour",
            minutes=total["minutes_per_piece"], pieces=total["pieces_per_hour"])) + "</p>")
    out.append(table(w(say("Method")), [w(say("What")), w(say("Value"))], [
        [w(a), w(b)] for a, b in method_facts(sheet, method, approved_by, all_)]))
    out.append(table(w(say("Every repeat")), [w(say("Repeat")), w(say("Kind")), w(
        say("Starts at, s")), *[escape(step_title(s)) for s in sheet.steps]], [
        [str(c.id), w(KINDS["setup" if c.setup else c.repeat.kind]), n(c.repeat.start, ".1f"),
         *[n(c.repeat.step_times().get(s.id)) for s in sheet.steps]] for c in all_]))
    return (f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
            f"<title>{title}</title><style>{STYLE}</style></head><body><main>"
            f"{''.join(out)}</main></body></html>")
