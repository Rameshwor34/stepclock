from io import BytesIO

from pypdf import PdfReader

from stepclock import cli
from stepclock.app.export import workbook
from stepclock.app.pdf import report
from stepclock.repeats import Repeat
from stepclock.sheet import load

SHEET = load("configs/jobs/made_up_box.yaml")


def test_printable_sheet_uses_normal_repeats_and_hides_worker_codes():
    rows = [(1, Repeat(0, {1: 2, 2: 5}), "private1"),
            (2, Repeat(10, {1: 14}), "private1"),
            (3, Repeat(22, {1: 100}, kind="odd"), "private2")]
    pdf = PdfReader(BytesIO(report(SHEET, rows, {}, "A & B <review>")))
    text = pdf.pages[0].extract_text()
    assert "APPROVED" in text and "A & B <review>" in text
    assert "private" not in text and "do not use as a target" in text
    # Step 1 took 2 and 4 s. The 3 s of step 2 came once in two repeats.
    assert "3.36" in text and "1.68" in text and "5.04" in text
    assert "1 odd or unfinished" in text


def test_no_normal_repeats_means_no_times_in_either_export():
    rows = [(1, Repeat(0, {1: 99}, kind="odd"), "private")]
    book = workbook(SHEET, rows, {}, None)
    assert book["Every repeat"]["D2"].value is None
    assert book["Every repeat"]["D3"].value == 99
    text = PdfReader(BytesIO(report(SHEET, rows, {}, None))).pages[0].extract_text()
    assert "No approved normal" in text and "DRAFT" in text and "99.00" not in text


def test_pdf_from_command_line(tmp_path):
    data = ["--data", str(tmp_path)]
    assert cli.main(["job", "configs/jobs/made_up_box.yaml", *data]) == 0
    out = tmp_path / "study.pdf"
    assert cli.main(["sheet", SHEET.job, "--out", str(out), *data]) == 0
    assert "DRAFT" in PdfReader(out).pages[0].extract_text()
