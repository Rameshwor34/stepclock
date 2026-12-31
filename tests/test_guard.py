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


def test_no_other_site_may_show_or_measure_a_video(web):
    for path in ("/", "/jobs", "/nothing"):
        h = web.get(path).headers
        assert h["cross-origin-resource-policy"] == h["cross-origin-opener-policy"] == "same-origin"
    assert web.get("/openapi.json").status_code == 404      # a list of all addresses


@pytest.fixture
def locked(tmp_path):
    return make_app(Work(tmp_path, encoder="tiny"), "secret")


def test_another_program_or_account_on_this_computer_gets_nothing(locked):
    """Port 8321 is open to all of them. What they do not have is the key of this start."""
    stranger = TestClient(locked, base_url=HOME, follow_redirects=False)
    for path in ("/", "/?key=guess", "/?key=", "/jobs", "/videos/1/file", "/files",
                 "/static/app.mjs", "/phone", "/words"):
        r = stranger.get(path)
        assert r.status_code == 403 and "Open Stepclock again" in r.text, path
        assert "set-cookie" not in r.headers
    assert stranger.put("/jobs/a", json={}, headers={"x-key": "guess"}).status_code == 403
    assert stranger.get("/jobs", cookies={"stepclock-8321": "guess"}).status_code == 403
    assert stranger.get("/about").json().keys() == {"program", "version"}   # for a second start


def test_the_address_with_the_key_opens_the_page_and_the_key_leaves_the_address(locked):
    own = TestClient(locked, base_url=HOME, follow_redirects=False)
    r = own.get("/?key=secret")
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert "<title>Stepclock" in own.get("/").text and own.get("/jobs").json() == []
    assert TestClient(locked, base_url=HOME, headers={"x-key": "secret"}).get("/jobs").json() == []
