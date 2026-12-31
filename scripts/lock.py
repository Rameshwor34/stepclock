"""Writes the lists of packages with their checksums. A file that somebody swapped is then refused.

python scripts/lock.py            requirements.lock for all systems, and program.lock
                                  for the installer. Everything but PyTorch
python scripts/lock.py --torch    torch-cpu.lock and torch-cu132.lock for Windows. PyTorch keeps
                                  its files on its own address, which not every network allows
Needs uv: https://docs.astral.sh/uv
"""
import argparse
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TORCH = {"torch": "2.16.0", "torchvision": "0.29.2"}
BUILDS = ("cpu", "cu132")
# Only the tests need these, so nobody who installs the program gets them.
TESTS = {"pytest", "pytest-cov", "mypy", "types-pyyaml", "ruff", "pypdf", "coverage", "iniconfig",
         "pluggy", "pygments", "mypy-extensions", "pathspec", "ast-serialize", "librt",
         "hypothesis", "sortedcontainers"}
HEAD = """# Every package at the version that was tested, with the checksum of each file.
# Install with: pip install --no-deps --require-hashes -r requirements.lock
# Made by scripts/lock.py from requirements.txt and constraints.txt. Do not change it by hand.
"""


def wanted() -> list[str]:
    """The packages of both lists without PyTorch itself."""
    lines = [x.strip() for name in ("requirements.txt", "constraints.txt")
             for x in (ROOT / name).read_text(encoding="utf-8").splitlines()]
    return [x for x in lines if x and x[0] != "#" and not re.match(r"torch(vision)?==", x)]


def name(line: str) -> str:
    return re.split(r"[=<>\s;]", line)[0].lower().replace("_", "-")


def compiled(lines, *more) -> str:
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "in.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return subprocess.run(
            ["uv", "pip", "compile", "in.txt", "--no-deps", "--generate-hashes", "--no-header",
             "--no-annotate", "--quiet", *more], cwd=d, capture_output=True, text=True, check=True,
            stdin=subprocess.DEVNULL).stdout


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--torch", action="store_true")
    if p.parse_args().torch:
        for build in BUILDS:
            text = compiled([f"{k}=={v}" for k, v in TORCH.items()], "--python-version", "3.13",
                            "--python-platform", "x86_64-pc-windows-msvc",
                            "--index-url", f"https://download.pytorch.org/whl/{build}")
            (ROOT / f"torch-{build}.lock").write_text(text, encoding="utf-8", newline="\n")
            print(f"torch-{build}.lock")
        return
    for file, lines in (("requirements.lock", wanted()), ("packaging/windows/program.lock", [
            x for x in wanted() if name(x) not in TESTS])):
        text = compiled(lines, "--universal", "--python-version", "3.12")
        (ROOT / file).write_text(HEAD + text, encoding="utf-8", newline="\n")
        print(f"{file}: {len(re.findall(r'^[a-z]', text, re.M))} packages")


if __name__ == "__main__":
    main()
