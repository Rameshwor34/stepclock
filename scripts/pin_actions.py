"""Writes the commit of each action into the workflows, with its version behind it.

A tag such as v6 can be moved to other code. A commit cannot. Dependabot raises both together.
python scripts/pin_actions.py            asks GitHub for the commits and changes the files
python scripts/pin_actions.py --check    only says which actions have no commit
"""
import re
import subprocess
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / ".github" / "workflows"
USES = re.compile(r"(uses: )([\w.-]+/[\w.-]+)((?:/[\w.-]+)*)@(v[\d.]+)(?=\s)")


def commit_of(repo: str, tag: str) -> str:
    """The commit behind a tag. A tag with a message of its own lists the commit with ^{}."""
    said = subprocess.run(["git", "ls-remote", f"https://github.com/{repo}", f"refs/tags/{tag}",
                           f"refs/tags/{tag}^{{}}"], capture_output=True, text=True, check=True,
                          stdin=subprocess.DEVNULL).stdout.split()
    found = [c for c, name in zip(said[::2], said[1::2]) if name.endswith("^{}")] or said[:1]
    if not found or not re.fullmatch(r"[0-9a-f]{40}", found[0]):
        raise ValueError(f"{repo} has no tag {tag}")
    return found[0]


def pinned(text: str, find=commit_of) -> str:
    return USES.sub(lambda m: f"{m[1]}{m[2]}{m[3]}@{find(m[2], m[4])}  # {m[4]}", text)


def main() -> int:
    left = 0
    for file in sorted(FOLDER.glob("*.yml")):
        text = file.read_text(encoding="utf-8")
        if "--check" in sys.argv:
            for m in USES.finditer(text):
                print(f"{file.name}: {m[2]}{m[3]}@{m[4]}")
                left += 1
        elif (new := pinned(text)) != text:
            file.write_text(new, encoding="utf-8", newline="\n")
            print(f"{file.name}: pinned")
    return int(left > 0)


if __name__ == "__main__":
    sys.exit(main())
