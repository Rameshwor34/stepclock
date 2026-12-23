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
