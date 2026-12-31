"""The part of the changelog that belongs to one version, for the page of its release.

python scripts/release_notes.py v0.2.0 notes.md
Stops when the tag, the version in the code and the changelog do not agree.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOW = """
### Check what you downloaded

`SHA256SUMS.txt` holds the checksum of every file. In PowerShell: `Get-FileHash <file>`.
Where a file comes from: `gh attestation verify <file> --repo Rameshwor34/stepclock`.
What is inside, with licences: `THIRD_PARTY.txt`, and `stepclock.cdx.json` for programs.
The files carry no paid certificate, so Windows warns at the first start.
"""


def notes(tag: str, changelog: str, version: str) -> str:
    if tag != f"v{version}":
        raise ValueError(f"the tag is {tag}, and the code says {version}")
    parts = re.split(r"^## ", changelog, flags=re.M)
    mine = next((p for p in parts if p.startswith(version)), None)
    if mine is None:
        raise ValueError(f"the changelog has no part for {version}")
    head, _, text = mine.partition("\n")
    if "not released" in head or not re.search(r"\d{4}$", head.strip()):
        raise ValueError(f"write the day of the release into the changelog: ## {head.strip()}")
    return text.strip() + "\n" + HOW


def main(tag: str, out: str) -> int:
    version = re.search(r'__version__ = "([^"]+)"',
                        (ROOT / "stepclock/__init__.py").read_text(encoding="utf-8"))
    try:
        text = notes(tag, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
                     version[1] if version else "")
    except ValueError as e:
        print(f"No release: {e}")
        return 1
    Path(out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
