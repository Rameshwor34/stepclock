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


def test_the_model_with_clear_terms_is_read_from_the_file_of_hugging_face(tmp_path, monkeypatch):
    """There, the names differ, and one matrix for query, key and value is three."""
    from safetensors.torch import save_file
    torch.manual_seed(0)
    ours, theirs = {}, {}
    names = {"patch_embed": "embeddings.patch_embeddings", "norm": "layernorm"}
    for a, b in names.items():
        ours[f"{a}.weight"] = theirs[f"encoder.{b}.weight"] = torch.randn(3, 2)
    for i in range(2):
        for end in ("weight", "bias"):
            parts = [torch.randn(4, 4) if end == "weight" else torch.randn(4) for _ in range(3)]
            ours[f"blocks.{i}.attn.qkv.{end}"] = torch.cat(parts)
            for part, name in zip(parts, ("query", "key", "value")):
                theirs[f"encoder.layer.{i}.attention.{name}.{end}"] = part
            for a, b in {"attn.proj": "attention.proj", "norm1": "norm1", "mlp.fc1": "mlp.fc1"
                         }.items():
                t = torch.randn(2, 2)
                ours[f"blocks.{i}.{a}.{end}"] = theirs[f"encoder.layer.{i}.{b}.{end}"] = t
    f = tmp_path / "vitl2.safetensors"
    save_file(theirs | {"predictor.layer.0.norm1.weight": torch.zeros(5)}, f)
    got = weights.read(f, "vitl2")
    assert got.keys() == ours.keys()
    assert all(torch.equal(got[k], ours[k]) for k in ours)

    monkeypatch.setitem(weights.KNOWN, "vitl2", fingerprint(f))
    small = weights.slim(f, "vitl2")
    assert small.name == "vitl2.small.pt"
    assert torch.equal(weights.read(small, "vitl2")["norm.weight"], ours["norm.weight"].half())


def test_each_model_has_its_own_address_and_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert weights.address("vitl").startswith("https://dl.fbaipublicfiles.com/vjepa2/vjepa2_1_vitl")
    assert "huggingface.co/facebook/vjepa2-vitl-fpc64-256/resolve/" in weights.address("vitl2")
    assert weights.find("vitl").as_posix() == "weights/vitl.pt"
    assert weights.find("vitl2").as_posix() == "weights/vitl2.safetensors"
    assert len(weights.KNOWN["vitl2"]) == 64
