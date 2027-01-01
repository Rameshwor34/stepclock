"""For the complete package: adds the checksums of wheels that were built on this computer.

    python packaging/windows/add_built.py build/installer

A few packages come only as source. pip compared the source with program.lock and made a wheel from
it, and nobody has published the checksum of that wheel. Without it the first start refuses it.
"""
import hashlib
import re
import sys
from pathlib import Path


def add(folder) -> list[str]:
    """Changes program.lock in this folder, never the one of the project. Returns what was built."""
    lock = Path(folder) / "program.lock"
    lines, built = lock.read_text(encoding="utf-8").splitlines(), []
    for wheel in sorted((Path(folder) / "wheels").glob("*.whl")):
        name, version = wheel.name.split("-")[:2]
        name = re.sub(r"[-_.]+", "-", name).lower()
        at = next((i for i, x in enumerate(lines) if x.startswith(f"{name}==")), None)
        if at is None:                      # PyTorch has a list of its own
            continue
        if re.split(r"[\s;\\]", lines[at])[0] != f"{name}=={version}":
            raise ValueError(f"{wheel.name} is not the version of program.lock")
        end = at + 1
        while end < len(lines) and lines[end].startswith("    --hash="):
            end += 1
        line = f"    --hash=sha256:{hashlib.sha256(wheel.read_bytes()).hexdigest()}"
        if not any(x.startswith(line) for x in lines[at + 1:end]):
            lines.insert(at + 1, line + " \\")
            built.append(name)
    lock.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return built


if __name__ == "__main__":
    print("Built here:", ", ".join(add(sys.argv[1])) or "nothing")
