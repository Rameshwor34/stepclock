"""Another web page in the same browser must not be able to press the buttons of this program."""
import pytest
from fastapi.testclient import TestClient

from stepclock.app.api import make_app
from stepclock.app.work import Work

HOME = "http://127.0.0.1:8321"


@pytest.fixture
def web(tmp_path):
    return TestClient(make_app(Work(tmp_path, encoder="tiny")), base_url=HOME)


@pytest.mark.parametrize("headers", [
    {"origin": "https://example.com"},
    {"origin": "null"},                             # a page inside a sandbox, or a local file
    {"origin": "http://127.0.0.1:9999"},            # another program on this computer
    {"origin": "https://127.0.0.1:8321"},
    {"sec-fetch-site": "cross-site"},
])
def test_another_site_cannot_open_the_exam_or_change_anything(web, headers):
    """The exam needs no body, so a browser would send this without asking anyone first."""
    r = web.post("/jobs/box/exam", headers=headers)
    assert r.status_code == 403 and "another site" in r.json()["detail"]
    assert web.delete("/repeats/1", headers=headers).status_code == 403


@pytest.mark.parametrize("headers", [
    {}, {"origin": HOME, "sec-fetch-site": "same-origin"}, {"sec-fetch-site": "none"}])
def test_the_own_page_and_the_command_line_still_work(web, headers):
    r = web.post("/jobs/box/exam", headers=headers)
    assert r.status_code == 404 and "no job box" in r.json()["detail"]


def test_the_page_cannot_be_framed_and_loads_nothing_from_elsewhere(web):
    r = web.get("/")
    rules = r.headers["content-security-policy"]
    assert "default-src 'self'" in rules and "frame-ancestors 'none'" in rules
    assert r.headers["x-content-type-options"] == "nosniff"
    assert web.get("/docs").status_code == 404      # this page would load code from the internet
