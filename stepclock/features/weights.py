"""The file with what the video model learned.

Meta's file for ViT-L holds 5.15 GB: two encoders, a predictor and the state of its training. The
program needs one encoder. `slim` keeps that one in half precision, which is what a graphics card
uses anyway: about 0.6 GB, faster to load and small enough to pack with an app.
"""
import os
from pathlib import Path

import torch

from ..ingest import download
from ..ingest.probe import fingerprint

FOLDER = "weights"
# The checksum that another open project lists for the ViT-L file. Meta publishes none.
KNOWN = {"vitl": "7ea9b7cb4a75d10644a8a8d42cff9e177b10dca8f02173f0eaf2b0bed82838c6"}


def small_name(path) -> Path:
    return Path(path).with_name(Path(path).name.replace(".pt", ".small.pt"))


def find(name: str) -> Path:
    """The small file if it is there, otherwise the place of the full one."""
    full = Path(FOLDER) / f"{name}.pt"
    return small_name(full) if small_name(full).exists() else full


def read(path, name: str) -> dict:
    """The encoder in either file. weights_only: a file with a program inside is refused."""
    saved = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
    if "stepclock" not in saved:
        return {k.replace("module.", "").replace("backbone.", ""): v
                for k, v in saved["ema_encoder"].items()}
    if saved["stepclock"] != name:
        raise ValueError(f"{path} holds the weights of {saved['stepclock']} and not of {name}")
    return saved["encoder"]


def slim(path, name: str) -> Path:
    """Write the small file next to the full one, which stays as it is."""
    source = fingerprint(path)
    if source != KNOWN.get(name, source):
        raise ValueError(f"the checksum of {path} differs from the known one: download it again")
    keep = {k: v.half().clone() if v.is_floating_point() else v.clone()
            for k, v in read(path, name).items()}
    out = small_name(path)
    tmp = out.with_suffix(".tmp")       # a crash never leaves half a file with a good name
    torch.save({"stepclock": name, "source_sha256": source, "encoder": keep}, tmp)
    os.replace(tmp, out)
    return out


def get(name: str, tell=lambda done, total: None) -> Path:
    """Everything the model needs, in one go: Meta's file, the small file and Meta's code.

    A stopped download goes on at the next call. The big file is removed if this call brought it.
    """
    from .extract import MODELS, URL, network
    small, full = small_name(Path(FOLDER) / f"{name}.pt"), Path(FOLDER) / f"{name}.pt"
    if not small.exists():
        brought = not full.exists()
        if brought:
            with download.client() as web:
                download.to_file(web, URL + MODELS[name][1], full, KNOWN.get(name), tell)
        slim(full, name)
        if brought:
            full.unlink()
    network(name)           # keeps the code of the model here, so later no internet is needed
    return small


def trusted(path, name: str) -> bool:
    """Does this file come from the known one?"""
    if name not in KNOWN:
        return True
    if Path(path).name.endswith(".small.pt"):
        saved = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
        return saved.get("stepclock") == name and saved.get("source_sha256") == KNOWN[name]
    return fingerprint(path) == KNOWN[name]
