"""Meta's file holds 5 GB, and the program uses only a part of it."""
import pytest
import torch

from stepclock import cli
from stepclock.features import extract, weights
from stepclock.features.bench import doctor
from stepclock.ingest.probe import fingerprint


@pytest.fixture
def full(tmp_path, monkeypatch):
    """A tiny copy of Meta's file: the encoder we use, another encoder and training leftovers."""
    torch.manual_seed(0)
    net = torch.nn.Linear(4, 3)
    f = tmp_path / "vitl.pt"
    torch.save({"ema_encoder": {f"module.backbone.{k}": v for k, v in net.state_dict().items()},
                "encoder": {"x": torch.zeros(1000, 1000)}, "opt": torch.zeros(1000, 1000)}, f)
    monkeypatch.setattr(extract, "network", lambda name: torch.nn.Linear(4, 3))
    monkeypatch.setitem(weights.KNOWN, "vitl", fingerprint(f))
    return f, net


def test_the_small_file_gives_the_same_model(full):
    f, net = full
    small = weights.slim(f, "vitl")
    assert small.name == "vitl.small.pt" and small.stat().st_size < f.stat().st_size / 100
    a, b = (extract.encoder("vitl", p, "cpu") for p in (f, small))
    x = torch.randn(5, 4)
    assert torch.equal(a(x), net(x))
    # Half precision is what the graphics card uses anyway.
    assert b.bias.dtype == torch.float32
    assert torch.equal(a.half().weight, b.half().weight)


def test_a_wrong_download_is_not_made_small(full, tmp_path):
    f, _ = full
    f.write_bytes(f.read_bytes()[:-10] + b"0123456789")
    with pytest.raises(ValueError, match="checksum"):
        weights.slim(f, "vitl")
    assert not (tmp_path / "vitl.small.pt").exists()


def test_the_small_file_is_preferred_and_the_check_accepts_it(full, tmp_path, monkeypatch, capsys):
    f, _ = full
    monkeypatch.chdir(tmp_path)
    (tmp_path / "weights").mkdir()
    f.rename("weights/vitl.pt")
    assert weights.find("vitl").name == "vitl.pt"
    assert cli.main(["slim"]) == 0
    assert "vitl.small.pt" in capsys.readouterr().out
    assert weights.find("vitl").name == "vitl.small.pt"
    rows = {name: (ok, text) for name, ok, text in doctor(weights.find("vitl"))}
    assert rows["weights"][0] is True
    damaged = tmp_path / "weights" / "vitl.small.pt"
    saved = torch.load(damaged, weights_only=True)
    torch.save(saved | {"source_sha256": "0" * 64}, damaged)
    assert dict((n, ok) for n, ok, _ in doctor(damaged))["weights"] is False


def test_a_small_file_of_another_model_is_refused(full):
    small = weights.slim(full[0], "vitl")
    with pytest.raises(ValueError, match="vitl and not of vitb"):
        extract.encoder("vitb", small, "cpu")


def test_getting_the_model_needs_one_order_and_leaves_only_the_small_file(full, tmp_path,
                                                                          monkeypatch):
    import httpx

    from stepclock.ingest import download
    f, net = full
    body = f.read_bytes()
    f.unlink()
    asked, told = [], []

    def reply(request):
        asked.append(str(request.url))
        return httpx.Response(200, content=body)
    monkeypatch.setattr(download, "client",
                        lambda: httpx.Client(transport=httpx.MockTransport(reply)))
    monkeypatch.chdir(tmp_path)
    out = weights.get("vitl", lambda done, total: told.append(done))
    assert [p.name for p in (tmp_path / "weights").iterdir()] == ["vitl.small.pt"]
    assert out == weights.find("vitl") and told[-1] == len(body)
    assert asked == [extract.URL + extract.MODELS["vitl"][1]]
    assert torch.equal(extract.encoder("vitl", out, "cpu").weight.half(), net.weight.half())
    assert weights.get("vitl") == out and len(asked) == 1           # a second order does nothing


def test_a_full_file_that_a_person_put_there_is_kept(full, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "weights").mkdir()
    full[0].rename("weights/vitl.pt")
    weights.get("vitl")
    assert {p.name for p in (tmp_path / "weights").iterdir()} == {"vitl.pt", "vitl.small.pt"}


def test_the_page_gets_the_model_and_shows_how_far_it_is(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from stepclock.app import work as works
    from stepclock.app.api import make_app
    seen = []

    def get(name, tell):
        tell(50, 200)
        seen.append(web.get("/computer/weights").json())
        assert web.post("/computer/weights").status_code == 400         # one at a time
        return tmp_path / "vitl.small.pt"
    monkeypatch.setattr(works.model_files, "get", get)
    web = TestClient(make_app(works.Work(tmp_path)), base_url="http://127.0.0.1")
    assert web.get("/computer/weights").json() == {"state": "idle", "done": 0, "total": 0,
                                                   "tell": ""}
    assert web.post("/computer/weights").status_code == 200
    assert seen == [{"state": "working", "done": 50, "total": 200, "tell": ""}]
    assert web.get("/computer/weights").json()["state"] == "ready"

    def broken(name, tell):
        raise OSError("8 tries brought nothing new")
    monkeypatch.setattr(works.model_files, "get", broken)
    web.post("/computer/weights")
    assert web.get("/computer/weights").json()["state"] == "failed"
    assert "8 tries" in web.get("/computer/weights").json()["tell"]
    assert web.post("/computer/anything").status_code == 422
