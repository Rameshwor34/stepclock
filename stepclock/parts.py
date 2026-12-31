"""What the program is made of: every package, the models and the programs it starts, with terms.

Buyers ask for this list, and a maker of software that is sold in the EU has to keep one that a
machine can read. It is made from what is installed on this computer, so it cannot be out of date.
It names what is still open. Whether something may be sold is a question for a lawyer.
"""
import re
from importlib import metadata
from pathlib import Path
from typing import Any

from packaging.requirements import Requirement

from . import __version__

SITE = "https://github.com/Rameshwor34/stepclock"
# Libraries whose terms reach further than those of the package that brings them along.
STRICT = {"x264": "GPL-2.0-or-later", "x265": "GPL-2.0-or-later"}
MODELS = {
    "vitl": ("V-JEPA 2.1, trained weights", None, "https://github.com/facebookresearch/vjepa2",
             "Meta publishes no terms for these files. Ask Meta, or use the encoder vitl2"),
    "vitl2": ("V-JEPA 2, trained weights", "MIT",
              "https://huggingface.co/facebook/vjepa2-vitl-fpc64-256", ""),
}


def wanted(raw: str, extras=("",)) -> tuple[str, frozenset[str]] | None:
    """Name and extras in a line of requirements, or None if this computer does not need it."""
    r = Requirement(raw)
    if r.marker and not any(r.marker.evaluate({"extra": e}) for e in extras):
        return None
    return r.name, frozenset({"", *r.extras})


def _plain(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _licence(about) -> str:
    """The name of the licence. Some packages paste the whole text into this field."""
    said = about.get("License-Expression") or ""
    if not said:
        said = " and ".join(c.split(" :: ")[-1] for c in about.get_all("Classifier") or []
                            if c.startswith("License ::"))
    return said or (about.get("License") or "").strip().split("\n")[0][:80] or "not stated"


def _inside(dist) -> list[str]:
    return sorted({name for name in STRICT for f in dist.files or []
                   if re.search(rf"lib{name}[-.\d]", f.name)})


def packages() -> list[dict]:
    """The packages that the program needs to run, and those that they need."""
    out: dict[str, dict] = {}
    todo, done = [("stepclock", frozenset({""}))], set()
    while todo:
        name, extras = todo.pop()
        if (_plain(name), extras) in done:
            continue
        done.add((_plain(name), extras))
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue                            # an optional one that is not here
        needs = [w for raw in dist.requires or [] if (w := wanted(raw, extras))]
        about: Any = dist.metadata
        row = out.setdefault(_plain(name), {
            "name": about["Name"], "version": dist.version, "licence": _licence(about),
            "expression": about.get("License-Expression"), "inside": _inside(dist),
            "needs": set(), "dist": dist})
        row["needs"] |= {_plain(n) for n, _ in needs}
        todo += needs
    return sorted(out.values(), key=lambda p: _plain(p["name"]))


def others() -> list[dict]:
    """What no package list shows."""
    from .features.extract import HUB
    return [*({"name": n, "licence": t, "from": where, "version": key, "tell": tell,
               "type": "machine-learning-model"} for key, (n, t, where, tell) in MODELS.items()),
            {"name": "V-JEPA code", "licence": "MIT", "version": HUB.split(":")[1],
             "type": "library", "from": "https://github.com/facebookresearch/vjepa2", "tell": ""},
            {"name": "YuNet face detector", "licence": "MIT", "version": "2023mar",
             "type": "machine-learning-model", "tell": "",
             "from": "https://github.com/opencv/opencv_zoo"},
            {"name": "Noto Sans Bengali and Devanagari", "licence": "OFL-1.1", "version": "2022",
             "type": "file", "from": "https://github.com/notofonts", "tell": ""},
            {"name": "FFmpeg program", "licence": "LGPL-2.1-or-later or GPL-2.0-or-later",
             "version": "as installed", "type": "application", "from": "https://ffmpeg.org",
             "tell": "Installed by the user and started as a program of its own"}]


def to_settle(encoder="vitl") -> list[str]:
    """Open questions before a sale, in plain words. An empty list is not legal advice either."""
    out, nvidia = [], []
    if encoder in MODELS and MODELS[encoder][1] is None:
        out.append(f"{MODELS[encoder][0]}: {MODELS[encoder][3]}.")
    for p in _brought():
        if p["inside"]:
            out.append(f"{p['name']} brings {' and '.join(p['inside'])} along, under the GPL or a "
                       "paid licence. Replace the package or ask a lawyer.")
        if "nvidia" in p["licence"].lower() or p["name"] == "cuda-toolkit":
            nvidia.append(p["name"])
        elif p["licence"] == "not stated":
            out.append(f"{p['name']}: no licence stated.")
    if nvidia:
        out.append(f"{len(nvidia)} packages belong to NVIDIA. Its terms allow passing them on only "
                   "as a part of an app. Today the user's computer fetches them itself.")
    return out


def _brought() -> list[dict]:
    return [p for p in packages() if p["name"] != "stepclock"]


def cyclonedx() -> dict:
    """The list in the CycloneDX format, version 1.6."""
    found = _brought()
    ref = {_plain(p["name"]): f"pkg:pypi/{_plain(p['name'])}@{p['version']}" for p in found}
    me = f"pkg:pypi/stepclock@{__version__}"
    more = others()
    for o in more:
        o["ref"] = f"{o['name'].replace(' ', '-').replace(',', '')}@{o['version']}".lower()
    needs = next(p for p in packages() if p["name"] == "stepclock")["needs"]
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {"component": {"type": "application", "bom-ref": me, "name": "stepclock",
                                   "version": __version__, "purl": me, "externalReferences": [
                                       {"type": "website", "url": SITE}]}},
        "components": [
            *({"type": "library", "bom-ref": ref[_plain(p["name"])], "name": p["name"],
               "version": p["version"], "purl": ref[_plain(p["name"])],
               "licenses": [{"expression": p["expression"]} if p["expression"]
                            else {"license": {"name": p["licence"]}}]} for p in found),
            *({"type": o["type"], "bom-ref": o["ref"], "name": o["name"], "version": o["version"],
               "externalReferences": [{"type": "distribution", "url": o["from"]}]}
              | ({"licenses": [{"license": {"name": o["licence"]}}]} if o["licence"] else {})
              for o in more)],
        "dependencies": [
            {"ref": me, "dependsOn": sorted({ref[n] for n in needs if n in ref}
                                            | {o["ref"] for o in more})},
            *({"ref": ref[_plain(p["name"])],
               "dependsOn": sorted({ref[n] for n in p["needs"] if n in ref})} for p in found)]}


def notices() -> str:
    """The licence texts that have to travel with the program."""
    lines = [f"Stepclock {__version__} uses the work of others. Their names and terms follow.", ""]
    lines += [f"{o['name']} ({o['from']}): {o['licence'] or 'no terms published'}"
              for o in others()]
    font = Path(__file__).parent / "fonts" / "OFL.txt"
    lines += ["", "=" * 78, "Noto Sans Bengali and Devanagari: OFL-1.1", "=" * 78,
              font.read_text(encoding="utf-8").strip()]
    for p in _brought():
        lines += ["", "=" * 78, f"{p['name']} {p['version']}: {p['licence']}", "=" * 78]
        texts = [f for f in p["dist"].files or []
                 if re.search(r"(?i)(^|/)(licen[sc]e|copying|notice)[^/]*$", str(f))
                 and f.suffix not in (".py", ".pyc")]
        for f in texts:
            path = p["dist"].locate_file(f)
            lines += [f"--- {f.name}", path.read_text(encoding="utf-8", errors="replace").strip()]
    return "\n".join(lines) + "\n"
