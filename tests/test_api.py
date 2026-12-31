import shutil
import subprocess
import time
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from stepclock.app.api import make_app
from stepclock.app.work import Work
from stepclock.demo import draw
from stepclock.repeats import Repeat
from stepclock.sheet import load

SHEET = load("configs/jobs/made_up_box.yaml")


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """A made-up video of 16 repeats, added, turned into features and partly labelled."""
    root = tmp_path_factory.mktemp("data")
    (root / "raw").mkdir()
    truth = draw(root / "raw" / "box.mp4", repeats=16, seed=4)
    work = Work(root, encoder="tiny")
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    assert web.put("/jobs/made_up_box", json=SHEET.as_dict()).status_code == 200
    r = web.post("/videos", json={"path": "raw/box.mp4", "consent": "made up", "camera": "fixed",
                                  "factory": "none", "worker": "w1",
                                  "sure": ["faces", "rate", "small"], "who": "me"})
    assert r.status_code == 200, r.text
    v = r.json()["id"]
    for _ in range(300):
        state = web.get(f"/videos/{v}").json()["state"]
        if state in ("ready", "failed"):
            break
        time.sleep(.1)
    assert state == "ready"
    for i, t in enumerate(truth[:8]):
        r = web.post(f"/videos/{v}/repeats", json={
            "job": "made_up_box", "start": t.start, "ends": t.ends, "who": "me",
            "split": "learn" if i < 6 else "tune"})
        assert r.status_code == 200, r.text
    return web, v, truth, work


@pytest.fixture(scope="module")
def learned(made):
    web, v, *_ = made
    r = web.post("/jobs/made_up_box/learn", json={"rounds": 60})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_video_outside_the_data_folder_is_refused(made):
    web = made[0]
    r = web.post("/videos", json={"path": "../../etc/hostname", "consent": "x", "camera": "fixed",
                                  "factory": "f", "worker": "w"})
    assert r.status_code == 400 and "data folder" in r.json()["detail"]


def test_other_web_pages_cannot_talk_to_it(made):
    assert made[0].get("/jobs", headers={"host": "evil.example"}).status_code == 400


def test_learning_finds_the_other_repeats(made, learned):
    web, v, truth, _ = made
    got = web.get(f"/videos/{v}/repeats", params={"job": "made_up_box"}).json()
    person = [r for r in got if r["source"] == "person"]
    model = [r for r in got if r["source"] == "model" and r["kind"] == "normal"]
    assert len(person) == 8 and 7 <= len(model) <= 8
    first = min(model, key=lambda r: r["start"])
    assert first["start"] == pytest.approx(truth[8].start, abs=.5)
    assert all(e["doubt"] is not None for e in first["edges"][1:-1])
    assert learned["repeats_found"] == len([r for r in got if r["source"] == "model"])


def test_the_labelling_view_hides_every_guess(made, learned):
    web, v, *_ = made
    got = web.get(f"/videos/{v}/repeats", params={"job": "made_up_box", "blind": True}).json()
    assert {r["source"] for r in got} == {"person"}


def test_correcting_an_edge_keeps_the_old_value(made, learned):
    web, v, *_ = made
    r = [r for r in web.get(f"/videos/{v}/repeats", params={"job": "made_up_box"}).json()
         if r["source"] == "model"][0]
    e = r["edges"][2]
    new = web.patch(f"/edges/{e['id']}", json={"seconds": e["seconds"] + .05, "who": "me"}).json()
    assert [h["source"] for h in new["history"]] == ["model", "person"]
    assert web.patch(f"/edges/{e['id']}", json={"seconds": 9999, "who": "me"}).status_code == 400


def test_a_clip_of_one_edge_plays(made, learned, tmp_path):
    web, v, *_ = made
    e = web.get(f"/videos/{v}/repeats", params={"job": "made_up_box"}).json()[0]["edges"][1]
    r = web.get(f"/jobs/made_up_box/clip/{e['id']}")
    assert r.headers["content-type"] == "video/mp4" and len(r.content) > 1000


def test_the_player_can_jump_in_the_video(made):
    r = made[0].get(f"/videos/{made[1]}/file", headers={"range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100


def test_the_page_and_its_scripts_are_served_with_the_right_type(made):
    web = made[0]
    assert "text/html" in web.get("/").headers["content-type"]
    for f in ("app.mjs", "labels.mjs"):
        assert "javascript" in web.get(f"/static/{f}").headers["content-type"]


def test_the_sheet_is_a_draft_until_a_person_approves_it(made, tmp_path):
    web = made[0]

    def status():
        (tmp_path / "s.xlsx").write_bytes(web.get("/jobs/made_up_box/sheet.xlsx").content)
        ws = openpyxl.load_workbook(tmp_path / "s.xlsx")["Standard times"]
        return " ".join(str(c.value) for row in ws["A1:K6"] for c in row if c.value)
    def pdf():
        response = web.get("/jobs/made_up_box/sheet.pdf")
        assert response.headers["content-type"] == "application/pdf"
        assert "made_up_box_v1_" in response.headers["content-disposition"]
        return PdfReader(BytesIO(response.content)).pages[0].extract_text()

    assert "DRAFT" in pdf()
    assert "DRAFT" in status()
    assert "do not use as a target" in status()
    web.put("/jobs/made_up_box/practice", json={"who": "A. Engineer", "entered": {
        "steps": {str(k): {"rating": 1, "allowance": .12} for k in range(1, 6)}}})
    # The guesses that wait would stay out of the times, so the page asks first.
    asked = web.post("/jobs/made_up_box/approve", json={"who": "A. Engineer"})
    assert asked.status_code == 409 and asked.json()["ask"][0]["id"] == "waiting"
    assert "DRAFT" in pdf()
    web.post("/jobs/made_up_box/approve", json={"who": "A. Engineer", "sure": ["waiting"]})
    assert "APPROVED" in pdf() and "A. Engineer" in pdf()
    assert "DRAFT" not in status() and "A. Engineer" in status()


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice to compute formulas")
def test_the_formulas_give_what_you_get_by_hand(tmp_path):
    from stepclock.app.export import workbook
    rs = [(1, Repeat(0, {1: 2, 2: 5, 3: 6, 4: 8, 5: 10}), "w1"),
          (2, Repeat(10, {1: 14, 2: 17, 3: 18, 4: 20, 5: 22}), "w1"),
          (3, Repeat(22, {1: 40}, kind="odd"), "w1")]
    workbook(SHEET, rs, method={}, approved_by=None).save(tmp_path / "s.xlsx")
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                    "--outdir", str(tmp_path / "out"), str(tmp_path / "s.xlsx")], check=True,
                   capture_output=True)
    ws = openpyxl.load_workbook(tmp_path / "out" / "s.xlsx", data_only=True)["Standard times"]
    head = next(r for r in range(1, 20) if ws.cell(r, 1).value == "Step")
    col = {ws.cell(head, c).value: c for c in range(1, 12)}
    one = {k: ws.cell(head + 1, c).value for k, c in col.items()}
    assert one["Repeats"] == 2
    assert one["Mean, s"] == pytest.approx(3)               # 2 s and 4 s. The odd one is out
    assert one["Standard time, s"] == pytest.approx(3 * 1.12)
    total = ws.cell(head + 6, col["Standard time, s"]).value
    assert total == pytest.approx(11 * 1.12)                # 10 s and 12 s


def test_exam_from_the_command_line_opens_once(made):
    *_, truth, work = made
    for t in truth[8:]:
        work.store.add_repeat(1, "made_up_box", t, split="exam", who="me")
    if work.store.runs("made_up_box"):      # a model has run before these labels were made
        with pytest.raises(ValueError, match="after a model"):
            work.exam("made_up_box", rounds=60)
    text = work.exam("made_up_box", rounds=60, allow_seen=True, anyway=True)
    assert text.startswith("# Exam of made_up_box")
    with pytest.raises(ValueError, match="once"):
        work.exam("made_up_box", rounds=60, allow_seen=True, anyway=True)


def test_study_summary_agrees_with_the_approved_normal_repeats(tmp_path):
    work = Work(tmp_path, encoder="tiny")
    web = TestClient(make_app(work), base_url="http://127.0.0.1")
    work.store.save_job(SHEET)
    v = work.store.add_video(path="test.mp4", sha256="abc", fps=30, seconds=40,
                             camera="fixed", factory="f", worker="w", consent="synthetic")
    for start in (0, 10):
        ends = {k: start + k * 2 for k in range(1, 6)}
        work.store.add_repeat(v, SHEET.job, Repeat(start, ends))
    work.store.add_repeat(v, SHEET.job, Repeat(20, {1: 26}, kind="odd"))
    work.store.add_repeat(v, SHEET.job, Repeat(26, {1: 30}, kind="unfinished"), source="model")
    data = web.get("/jobs/made_up_box/summary").json()
    assert data["normal"] == 2 and data["excluded"] == 1
    assert data["steps"][0]["mean"] == 2
    assert data["steps"][0]["standard"] == pytest.approx(2.24)


def test_the_page_can_ask_what_is_missing_and_an_unready_exam_stays_closed(tmp_path):
    web = TestClient(make_app(Work(tmp_path, encoder="tiny")), base_url="http://127.0.0.1")
    web.put("/jobs/made_up_box", json=SHEET.as_dict())
    r = web.get("/jobs/made_up_box/ready").json()
    assert r["ready"] is False and r["rows"][0]["tell"].startswith("0 of 10")
    assert web.post("/jobs/made_up_box/exam").status_code == 400
    assert web.get("/jobs/nothing/ready").status_code == 404
