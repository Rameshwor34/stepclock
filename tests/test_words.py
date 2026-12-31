"""Other languages: nothing is left out, nothing is lost, and nobody takes a machine for a person.

The main trick is a made-up language in which every letter is a dot. What still shows a letter of
the English alphabet afterwards was never offered for translation. All that a person typed is
written in Greek letters here, because that has to stay as it is.
"""
import ast
import importlib.util
import json
import re
import shutil
import subprocess
from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from stepclock import cli, words
from stepclock.app import export, pdf
from stepclock.app.api import make_app
from stepclock.app.phone import Phone, phone_app
from stepclock.app.work import Work
from stepclock.exam import report as exam_report
from stepclock.line import balance, book
from stepclock.practice import parse as practice
from stepclock.recordings import CONDITIONS
from stepclock.repeats import Repeat
from stepclock.sheet import parse
from stepclock.words import Listed, Said, say, tell

SPEC = importlib.util.spec_from_file_location("list_of_words", Path("scripts/words.py"))
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)
FILES = sorted(Path("stepclock/languages").glob("*.json"))
DOTS = "xx"
# Codes and units, the same in every language.
SAME = {"stepclock", "s", "v", "tiny", "vitl", "ok"}



def dots(text: str) -> str:
    return "".join(p if p.startswith("{") else re.sub(r"[^\W\d_]", "•", p)
                   for p in re.split(r"(\{[^{}]*\})", text))


class Dots(dict):
    def get(self, key, default=None):
        return dots(key)


@pytest.fixture
def dotted(monkeypatch):
    real, file = words.texts, words._file
    monkeypatch.setattr(words, "_file", lambda la: {"months": ["•"] * 12} if la == DOTS
                        else file(la))
    monkeypatch.setattr(words, "texts", lambda la: Dots() if la == DOTS else real(la))
    monkeypatch.setattr(words, "languages", lambda: ("en", DOTS))


def left(text) -> set[str]:
    """Words in English letters that are still there."""
    return {w for w in re.findall(r"[A-Za-z]{2,}", str(text)) if w.lower() not in SAME}


# ---- the layer itself ----
def test_a_text_is_english_until_somebody_asks_for_another_language(monkeypatch):
    monkeypatch.setattr(words, "_file", lambda la: {
        "comma": True, "machine": {"{n} of {all}: {why}, {t:.2f} s": "{t:.2f} s, {why}: {all}/{n}",
                                   "too few": "zu wenig"}} if la == "de" else {})
    said = say("{n} of {all}: {why}, {t:.2f} s", n=1, all=2, why=say("too few"), t=1.5)
    assert said == "1 of 2: too few, 1.50 s" and json.dumps(said) == f'"{said}"'
    assert tell(said, "de") == "1,50 s, zu wenig: 2/1"
    assert tell({"a": [said, "too few", 3, None]}, "de") == {
        "a": ["1,50 s, zu wenig: 2/1", "too few", 3, None]}, "what people typed stays"
    assert tell(Listed([say("too few"), "Ä. B."], ", "), "de") == "zu wenig, Ä. B."
    assert tell(say("never seen"), "de") == "never seen"
    assert tell(said, "en") == said


def test_words_of_a_person_with_braces_do_no_harm():
    said = say("no file {name}", name="a{b}{0.__class__}.mp4")
    assert said == "no file a{b}{0.__class__}.mp4" and "a{b}{0.__class__}.mp4" in tell(said, "de")


def test_one_is_not_written_like_many():
    """'1 repeats' is wrong in English, German and Spanish."""
    many = "{n} normal repeats"
    assert say("{n} normal repeats", n=1) == "1 normal repeat"
    assert say("{n} normal repeats", n=2) == "2 normal repeats"
    assert tell(say("{n} normal repeats", n=1), "de") == "1 normaler Zyklus"
    assert tell(say("{n} normal repeats", n=1), "es") == "1 ciclo normal"
    assert tell(say("{n} normal repeats", n=1), "tr") == words.texts("tr")[many].replace("{n}", "1")


def test_each_text_for_one_belongs_to_a_text_and_has_the_same_gaps():
    keys, _ = tool.everything()
    for key, one in words.ones().items():
        assert key in keys, key
        assert set(one) == {"gap", "en", "de", "es"}
        for language in ("en", "de", "es"):
            assert {g.split(":")[0] for g in tool.gaps(one[language])} <= {
                g.split(":")[0] for g in tool.gaps(key)} and f"{{{one['gap']}" in one[language]


def test_a_day_has_the_month_as_a_word():
    at = "2026-03-04T12:00:00+00:00"
    assert words.day(at) == "4 March 2026" and words.iso(at) == "2026-03-04"
    assert tell(words.day(at), "de") == "4. März 2026"
    assert tell(words.day(at), "es") == "4 de marzo de 2026"
    assert tell(say("{who} on {day}", who="AA", day=words.day(at)), "tr").count("4 Mart 2026") == 1
    assert re.fullmatch(r"4 March 2026, \d\d:\d\d", words.day(at, minutes=True))
    for language in words.languages()[1:]:
        assert len(set(words._file(language)["months"])) == 12


def test_errors_keep_their_text_and_their_translation():
    assert words.why(ValueError("no {braces")) == "no {braces"
    assert words.why(KeyError("no video 3")) == "no video 3"
    assert words.why(OSError(2, "gone")) == "[Errno 2] gone"
    assert words.why(ValueError()) == "ValueError"
    said = say("no video {id}", id=3)
    assert words.why(KeyError(said)) is said


@pytest.mark.parametrize("given, want", [
    (None, "en"), ("", "en"), ("fr-FR", "en"), ("de-AT", "de"), ("de_DE", "de"),
    ("German_Germany", "de"), ("../../etc/passwd", "en"), ("bn", "bn"), ("Turkish_Türkiye", "tr")])
def test_a_language_is_only_what_has_a_file(given, want):
    assert words.known(given) == want


# ---- the files ----
def test_every_text_is_written_so_that_it_can_be_translated():
    keys, wrong = tool.everything()
    assert not wrong and len(keys) > 300


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.stem)
def test_no_text_is_missing_in_a_language(file):
    """Run python scripts/words.py to see the list, and with --write to add the new ones."""
    keys, _ = tool.everything()
    loose = tool.unmarked(Path("stepclock/ingest/blur.py").read_text(encoding="utf-8"))
    problems = tool.compare(json.loads(file.read_text(encoding="utf-8")), keys)
    # A new message in blur.py is shown in English until it is translated.
    problems = {k: [t for t in v if t not in loose or k == "twice"] for k, v in problems.items()}
    assert problems == {"missing": [], "unused": [], "other gaps": [], "twice": []}


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.stem)
def test_a_translation_is_not_the_english_text(file):
    f = json.loads(file.read_text(encoding="utf-8"))
    same = [k for k, v in {**f["machine"], **f["checked"]}.items()
            if k == v and len(re.findall(r"[a-z]{3,}", k)) > 2]
    assert not same


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.stem)
def test_names_of_sheets_are_allowed_in_excel(file):
    texts = words.texts(file.stem)
    names = [texts[n] for n in export.SHEETS]
    assert len({n.lower() for n in names}) == len(names)
    assert not [n for n in names if len(n) > 31 or re.search(r"[\[\]:*?/\\']", n)]


def test_a_machine_translation_says_so_until_a_person_has_checked_it_all(monkeypatch):
    for f in FILES:
        about = words.about(f.stem)
        written = json.loads(f.read_text(encoding="utf-8"))
        assert about["unchecked"] == len(written["machine"])
        if written["machine"]:
            assert "not yet checked by a native speaker" in about["note"]
            assert tell(words.UNCHECKED, f.stem) in about["note"]
    assert words.about("en")["note"] == ""
    monkeypatch.setattr(words, "_file", lambda la: {"name": "X", "machine": {}, "checked": {}})
    assert words.about("de")["note"] == ""


def test_the_tool_moves_a_text_to_the_checked_ones(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "stepclock"
    shutil.copytree("stepclock", folder, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(tool, "PACKAGE", folder)
    assert tool.main(["--check", "de", "A. Müller", "Save"]) == 0
    f = json.loads((folder / "languages" / "de.json").read_text(encoding="utf-8"))
    assert list(f["checked"]) == ["Save"] and "Save" not in f["machine"]
    assert f["checked_by"] == ["A. Müller"] and "1 checked" in capsys.readouterr().out


# ---- nothing is left out ----
# Only the command line shows what these raise, or blur.py, whose messages need no mark.
ENGLISH_ONLY = {"cli", "paper", "paper_figures", "factories", "selection", "cameras", "labels",
                "licences", "pilot", "scout", "demo", "parts", "transfer", "bootstrap", "ordered",
                "bench", "blur", "desktop"}


def test_every_message_that_the_page_can_show_is_offered_for_translation():
    left_out = []
    for f in Path("stepclock").rglob("*.py"):
        if f.stem in ENGLISH_ONLY:
            continue
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                    and node.exc.args):
                continue
            first = node.exc.args[0]
            if isinstance(first, ast.JoinedStr | ast.Constant | ast.BinOp):
                left_out.append(f"{f.name}, line {node.lineno}")
    assert not left_out


# Codes that go to the server or into the study. The page never shows them like this.
CODES = {"something else", "marked in review", "adds value", "not said", "face detector",
         "blurred copies", "(prefers-reduced-motion: reduce)", "light dark",
         "input, select, textarea", "tbody tr", "button, a, summary", "bar one-job", "cannot say",
         "Does not look like your labelled repeats",
         "Much shorter or longer than your labelled repeats"}


def test_no_script_of_the_page_writes_a_text_that_is_not_offered():
    left_out = []
    for f in Path("stepclock/app/static").glob("*.mjs"):
        code = re.sub(r"^\s*(//|/?\*).*$|\s//\s.*$", "", f.read_text(encoding="utf-8"), flags=re.M)
        code = re.sub(r'(?<![\w.$])t\(\s*"(?:[^"\\]|\\.)*"', "t(", code)
        for text in re.findall(r'"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`', code):
            plain = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", "", "".join(text))
            if re.search(r"[A-Za-z]{2,}[^/?=&;]* [a-z]{2,}", plain) and plain not in CODES:
                left_out.append(f"{f.name}: {plain}")
    assert not left_out


def study():
    sheet = parse({"job": "a1", "version": 3, "repeat_starts": "αρχή", "steps": [
        {"id": 1, "name": "βήμα", "ends": "τέλος"},
        {"id": 2, "name": "κουτί", "ends": "κλείνει", "may_skip": True},
        {"id": 3, "name": "φύλλο", "ends": "φεύγει"}]})
    repeats = [Repeat(10. * n, {1: 10. * n + 3, **({2: 10. * n + 5} if n % 2 else {}),
                                3: 10. * n + 8 + n / 10}) for n in range(5)]
    rows = [*[(n, r, "ω") for n, r in enumerate(repeats, 1)],
            (6, Repeat(90, {1: 95}, "odd"), "ω"), (7, Repeat(100, {1: 105}, "unfinished"), "ω")]
    return sheet, rows


def rated(sheet):
    return practice({"steps": {"1": {"rating": 1.1, "value": "needed"},
                               "2": {"by": "machine", "every": 3, "value": "waste"},
                               "3": {"value": "adds value"}}, "pieces": 2,
                     "facts": {k: "ελληνικά" for k in ("operation", "workplace", "conditions",
                                                       "filmed", "allowance_from")}},
                    sheet).by("Ω", "2026-12-31")


EXAM = {"found": 9, "of": 10, "false": 1, "edge_median": .21, "bias": {0: .1, 1: -.2},
        "step_error_pct": {"1": 4., "3": -2.}, "method": "matching", "encoder": "tiny"}
OFFS = [{1: .1, 2: .2, 3: -.1}, {1: .2, 3: .1}, {1: 0., 3: .05}]
METHODS = [
    {},
    {"exam": EXAM, "noise": .12, "encoder": "tiny", "errors": {
        "offs": OFFS, "share": {1: .5, 2: 1., 3: .2}, "why": None}},
    {"encoder": "tiny", "errors": {"offs": None, "share": {1: 1.},
                                   "why": say("no exam of this step sheet yet")}}]


def cells(wb):
    for ws in wb:
        yield ws.title
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    # Inside a formula: names of sheets, and words that it may show.
                    yield from re.findall(r"'([^']+)'!", c.value)
                    yield from re.findall(r'"([^"]*)"', c.value)
                elif c.value is not None:
                    yield c.value


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("by_hand", [True, False])
@pytest.mark.parametrize("who", [None, "Ω"])
def test_no_text_is_left_out_of_the_excel_sheet(dotted, method, by_hand, who):
    sheet, rows = study()
    method = method | ({"practice": rated(sheet)} if by_hand else {})
    for some in (rows, rows[-2:]):
        wb = export.workbook(sheet, some, method, who, DOTS)
        assert not {w for v in cells(wb) for w in left(v)}


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("by_hand", [True, False])
@pytest.mark.parametrize("who", [None, "Ω"])
def test_no_text_is_left_out_of_the_pdf(dotted, method, by_hand, who):
    sheet, rows = study()
    method = method | ({"practice": rated(sheet)} if by_hand else {})
    for some in (rows, rows[-2:]):
        doc = PdfReader(BytesIO(pdf.report(sheet, some, method, who, DOTS)))
        text = "\n".join(p.extract_text() for p in doc.pages) + doc.metadata.title
        assert "•" in text and not left(text)


def test_no_text_is_left_out_of_the_line(dotted):
    stations = [{"job": j, "seconds": 40., "range": r, "people": 1, "approved": a,
                 "value": {"not said": 40.}} for j, r, a in (("α", 2., None), ("β", None, "Ω"))]
    wb = book(balance(stations, 50), DOTS)
    assert not {w for v in cells(wb) for w in left(v)}
    chart = wb.worksheets[0]._charts[0]
    said = [chart.title, chart.y_axis.title]
    assert not {w for t in said for p in t.tx.rich.p for r in p.r for w in left(r.t)}


def test_no_text_is_left_out_of_the_exam_report(dotted):
    sheet, _ = study()
    score = {"found": 9, "of": 10, "false": 1, "repeat_error_pct": 3., "inner_median": .2,
             "edge_worst_tenth": .5, "step_error_pct": {1: 14., 3: -12.},
             "step_error_s": {1: .4, 3: -.3}, "in_pauses": [12.], "misbooked_pct": 4.,
             "step_offs": [{1: .1, 2: .2, 3: .1}], "bias": {0: .1, 1: .1, 2: .1, 3: .1},
             "edge_median": .2}
    from stepclock.exam import decide
    rows, verdict = decide(score, .4, 20)
    for noise in (None, .1, .5):
        result = {"verdict": verdict, "exam": {"matching": score, "plain average": score},
                  "chosen": "matching", "learned_from": 12, "rows": rows,
                  "chosen_on": 14}
        assert not left(exam_report(result, sheet, noise, DOTS))


# ---- through the program ----
@pytest.fixture
def web(tmp_path):
    work = Work(tmp_path / "data", encoder="tiny")
    work.store.save_job(study()[0])
    with TestClient(make_app(work), base_url="http://127.0.0.1") as c:
        yield c


def test_the_answers_of_the_server_come_in_the_language_of_the_page(web, dotted):
    english = web.get("/jobs/a1/ready").json()
    assert english["rows"][0]["name"] == "Learning"
    web.cookies.set("language", DOTS)
    ready = web.get("/jobs/a1/ready").json()
    assert [r["id"] for r in ready["rows"]] == [r["id"] for r in english["rows"]]
    assert not {w for r in ready["rows"] for w in left(r["name"] + r["tell"])}
    assert not left(ready["next"])
    computer = web.get("/computer").json()
    assert {"ffmpeg", "weights", "face detector", "blurred copies"} <= {
        r["id"] for r in computer} | {"weights"}
    assert not left(web.get("/jobs/a1/summary").json()["practice"]["said"])
    for answer in (web.get("/videos/7"), web.put("/jobs/a1", json={"job": "a1"}),
                   web.post("/jobs/a1/approve", json={"who": "Ω"}),
                   web.post("/jobs/a1/learn", json={}), web.put("/jobs/a2", json=dict(
                       job="a1", version=9, repeat_starts="α", steps=[
                           {"id": 1, "name": "α", "ends": "α"}])),
                   web.post("/phone", headers={"origin": "http://elsewhere"})):
        assert answer.status_code >= 400 and not left(answer.json()["detail"]), answer.text


def test_the_downloads_come_in_the_language_of_the_page(web):
    for language in words.languages():
        web.cookies.set("language", language)
        names = openpyxl.load_workbook(BytesIO(web.get("/jobs/a1/sheet.xlsx").content)).sheetnames
        assert names == [tell(n, language) for n in export.SHEETS][:len(names)]
        assert len(names) == 5, "no step has a time yet, so there is no combination table"
        text = PdfReader(BytesIO(web.get("/jobs/a1/sheet.pdf").content)).pages[0].extract_text()
        machine = "not yet checked by a native speaker" in " ".join(text.split())
        assert machine == bool(words.note(language))


def test_the_page_gets_the_list_and_the_texts(web):
    rows = web.get("/words").json()
    assert [r["code"] for r in rows] == list(words.languages())
    assert web.get("/words/de").json()["texts"]["Save"] == words.texts("de")["Save"]
    assert web.get("/words/en").json()["texts"] == {}
    assert web.get("/words/..%2Fwords").status_code == 404


def test_the_phone_gets_its_own_language(tmp_path):
    phone = Phone(Work(tmp_path / "data", encoder="tiny"))
    phone.host = "testserver"
    c = TestClient(phone_app(phone), base_url="https://testserver")
    assert c.get("/words/tr").json()["name"] == "Türkçe", "without the code, like the page itself"
    c.cookies.set("language", "de")
    assert c.post("/begin").json()["detail"] == words.texts("de")[
        "Scan the picture on the laptop again"]


def test_a_sheet_in_another_language_from_the_command_line(tmp_path, capsys):
    data = ["--data", str(tmp_path)]
    assert cli.main(["job", "configs/jobs/made_up_box.yaml", *data]) == 0
    out = tmp_path / "study.xlsx"
    assert cli.main(["sheet", "made_up_box", "--language", "de", "--out", str(out), *data]) == 0
    assert openpyxl.load_workbook(out).sheetnames[0] == words.texts("de")["Standard times"]
    with pytest.raises(SystemExit):
        cli.main(["sheet", "made_up_box", "--language", "klingon", *data])


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not here")
def test_the_formulas_give_the_same_in_every_language(tmp_path):
    sheet, rows = study()
    found = {}
    for language in words.languages():
        path = tmp_path / f"{language}.xlsx"
        export.workbook(sheet, rows, METHODS[1] | {"practice": rated(sheet)}, None,
                        language).save(path)
        subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                        "--outdir", str(tmp_path / "out"), str(path)], check=True,
                       capture_output=True, timeout=120)
        ws = openpyxl.load_workbook(tmp_path / "out" / path.name, data_only=True).worksheets[0]
        found[language] = [c.value for row in ws["C8:O17"] for c in row
                           if isinstance(c.value, int | float)]
        assert not [c.value for row in ws.iter_rows() for c in row
                    if isinstance(c.value, str) and c.value.startswith("#")]
    assert len(found["en"]) > 30
    for language, values in found.items():
        assert values == pytest.approx(found["en"]), language


def test_the_pdf_can_draw_the_scripts_it_offers(monkeypatch):
    """Every letter needs a shape in the fonts, or a box is printed in its place."""
    monkeypatch.setattr(pdf, "FACES", ["Vera", "Bengali", "Devanagari"])     # what comes along
    for language in words.languages():
        for text in words.texts(language).values():
            assert not pdf.without_shape(text), (language, text)
    assert pdf.without_shape("步骤") == {"步", "骤"}
    # Two letters that become one shape. Without shaping they would stand next to each other.
    assert not pdf.without_shape("কাপড় ভাঁজ করা") and not pdf.without_shape("कपडा पट्याउने")


def test_letters_that_stand_lower_do_not_lift_the_rest_of_the_line():
    """In this word one part stands higher. After it, the text has to come back to its line."""
    buf = BytesIO()
    canvas = pdf._Canvas(buf, pageCompression=0)
    pdf.draw(canvas, 42, 700, "সংস্করণ 3", 20)
    canvas.save()
    rises = re.findall(rb"(-?[\d.]+) Ts", buf.getvalue())
    assert len(rises) > 1 and float(rises[-1]) == 0


@pytest.mark.parametrize("language", words.languages())
def test_the_note_at_the_foot_does_not_print_over_the_line_above(language, monkeypatch):
    """The German one is long. It took two lines, and the first lay on top of the version."""
    drawn = []
    monkeypatch.setattr(pdf.Paragraph, "drawOn", lambda p, *_: drawn.append(p))
    pdf.draw(None, 42, 16, words.note(language) or "English", 7)
    assert drawn[0].height < 12         # the line above stands 12 points higher


def test_a_said_text_survives_a_copy():
    import copy
    import pickle
    said = say("no video {id}", id=3)
    for other in (copy.deepcopy(said), pickle.loads(pickle.dumps(said))):
        assert isinstance(other, Said) and other == said and other.key == said.key


def test_a_native_speaker_gets_a_sheet_and_brings_it_back(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tool, "PACKAGE", tmp_path)
    (tmp_path / "app/static").mkdir(parents=True)
    for page in tool.PAGES:
        (tmp_path / "app/static" / page).write_text("<p>Line</p>")
    (tmp_path / "a.py").write_text('say("{n} videos")\nsay("=Sum")\nsay("Share")')
    (tmp_path / "languages").mkdir()
    file = tmp_path / "languages/de.json"
    file.write_text(json.dumps({"machine": {"Line": "Zeile", "{n} videos": "{n} Filme",
                                            "=Sum": "=Summe", "Share": "Teilen"},
                                "checked": {}, "checked_by": []}))
    sheet = tmp_path / "de.xlsx"
    assert tool.main(["--sheet", "de", str(sheet)]) == 0
    book = openpyxl.load_workbook(sheet)
    page = book.active
    rows = {r[0].value: r for r in page.iter_rows(min_row=3)}
    assert rows["Line"][1].value == "page, page on the phone"
    assert "production line" in rows["Line"][2].value and rows["Line"][3].value == "Zeile"
    assert rows["=Sum"][0].data_type == "s", "no formula out of a text"
    rows["Line"][5].value = "Linie"
    rows["{n} videos"][4].value = "x"
    rows["Share"][5].value = "Anteil {x}"
    book.save(sheet)
    tool.main(["--read", "de", "N. Speaker", str(sheet)])
    now = json.loads(file.read_text())
    assert now["checked"] == {"Line": "Linie", "{n} videos": "{n} Filme"}
    assert now["checked_by"] == ["N. Speaker"] and set(now["machine"]) == {"=Sum", "Share"}
    assert "other names in braces: Share" in capsys.readouterr().out


def test_notes_belong_to_texts_that_exist():
    keys, _ = tool.everything()
    assert not set(tool.NOTES) - set(keys)


def test_the_shift_key_and_the_shift_at_work_are_two_texts():
    """German wrote the name of the key on the sheet, and Nepali the shift at work on the key."""
    assert str(CONDITIONS["shift"]) == "Work shift"
    for language in set(words.languages()) - {"en"}:
        given = words.texts(language)
        assert given["Shift"] != given["Work shift"], language
    page = Path("stepclock/app/static/index.html").read_text(encoding="utf-8")
    assert '<label>Work shift <input name="shift"' in page
