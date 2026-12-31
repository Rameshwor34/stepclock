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
from ..words import say

FOLDER = "weights"
# vitl: the checksum that another open project lists, because Meta publishes none.
# vitl2: the one that Hugging Face shows for the file.
KNOWN = {"vitl": "7ea9b7cb4a75d10644a8a8d42cff9e177b10dca8f02173f0eaf2b0bed82838c6",
         "vitl2": "25466aef85727d16546c6cf8c99f12fcfad9cbca8225d45f23685e2e025b786b"}
FROM = {"vitl": say("5.2 GB from Meta"), "vitl2": say("1.3 GB from Meta on Hugging Face")}
# Who downloads a model must know what may be done with it. Somebody who sells the work asks first.
TERMS = {"vitl": say("Meta publishes no terms for this file. Before you sell work that was made "
                     "with it, ask Meta, or use the older model: start Stepclock with --encoder "
                     "vitl2. Its file is under the MIT licence."),
         "vitl2": say("This file is under the MIT licence.")}


def base(name: str) -> str:
    """The model behind a name such as vitl+fit, whose second part says how the picture is shown."""
    return name.split("+")[0]


def address(name: str) -> str:
    from .extract import MODELS, URL
    file = MODELS[base(name)][1]
    return file if file.startswith("https://") else URL + file


def full_name(name: str) -> Path:
    """The file as it is downloaded. The small one is made from it."""
    name = base(name)
    return Path(FOLDER) / (name + (Path(address(name)).suffix if name in FROM else ".pt"))


def small_name(path) -> Path:
    return Path(path).with_name(Path(path).stem + ".small.pt")


def find(name: str) -> Path:
    """The small file if it is there, otherwise the place of the full one."""
    full = full_name(name)
    return small_name(full) if small_name(full).exists() else full


def read(path, name: str) -> dict:
    """The encoder in any of the files. weights_only: a file with a program inside is refused."""
    if Path(path).suffix == ".safetensors":
        return _from_hugging_face(path)
    saved = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
    if "stepclock" not in saved:
        return {k.replace("module.", "").replace("backbone.", ""): v
                for k, v in saved["ema_encoder"].items()}
    if saved["stepclock"] != base(name):
        raise ValueError(say("{path} holds the weights of {other} and not of {name}",
                             path=path, other=saved["stepclock"], name=name))
    return saved["encoder"]


def _from_hugging_face(path) -> dict:
    """The same encoder under the names of Meta's code, which keeps query, key and value in one."""
    from safetensors.torch import load_file
    theirs = {k.removeprefix("encoder."): v for k, v in load_file(path).items()
              if k.startswith("encoder.")}
    ours = {}
    for k, v in theirs.items():
        if ".attention.query." in k:
            v = torch.cat([theirs[k.replace("query", part)] for part in ("query", "key", "value")])
        elif ".attention.key." in k or ".attention.value." in k:
            continue
        for a, b in (("embeddings.patch_embeddings", "patch_embed"), ("layernorm", "norm"),
                     ("layer.", "blocks."), ("attention.query", "attn.qkv"),
                     ("attention.", "attn.")):
            k = k.replace(a, b)
        ours[k] = v
    return ours


def slim(path, name: str) -> Path:
    """Write the small file next to the full one, which stays as it is."""
    name, source = base(name), fingerprint(path)
    if source != KNOWN.get(name, source):
        raise ValueError(say("the checksum of {path} differs from the known one: download it again",
                             path=path))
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
    from .extract import network
    name = base(name)
    full = full_name(name)
    small = small_name(full)
    if not small.exists():
        brought = not full.exists()
        if brought:
            with download.client() as web:
                download.to_file(web, address(name), full, KNOWN.get(name), tell)
        slim(full, name)
        if brought:
            full.unlink()
    network(name)           # keeps the code of the model here, so later no internet is needed
    return small


def trusted(path, name: str) -> bool:
    """Does this file come from the known one?"""
    name = base(name)
    if name not in KNOWN:
        return True
    if Path(path).name.endswith(".small.pt"):
        saved = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
        return saved.get("stepclock") == name and saved.get("source_sha256") == KNOWN[name]
    return fingerprint(path) == KNOWN[name]


def identity(path) -> str:
    """The checksum of the file that these weights come from. The small file knows its source."""
    if Path(path).name.endswith(".small.pt"):
        saved = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
        if saved.get("source_sha256"):
            return saved["source_sha256"]
    return fingerprint(path)
