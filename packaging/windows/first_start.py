"""Makes Stepclock ready on this computer, then opens it: the packages, PyTorch and ffmpeg.

start.cmd runs this at every start with the private Python that uv.exe gets. It does nothing when
this version is ready. Nothing is installed for other users, and nothing outside the folder of
Stepclock is changed, except ffmpeg if you allow it. No PowerShell, because many firms forbid it.

  --cpu       without a graphics card
  --quiet     ask nothing
  --prepare   get everything ready and do not open the program
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

TORCH = ("torch==2.16.0", "torchvision==0.29.2")
CUDA = "cu132"                  # the same choice as in scripts/setup_windows.ps1
# The version that the tests ran with. A newer one is taken only when winget has it no longer.
FFMPEG = "9.0.1"
APP = Path(__file__).resolve().parent
WHEELS = APP / "wheels"         # only in the package for computers without internet


def home() -> Path:
    """Where Python, the packages and the studies go. The installer can name another folder."""
    return Path(os.environ["STEPCLOCK_HOME"])


def step(text: str):
    print(f"\n== {text}", flush=True)


def run(what: str, *command):
    code = subprocess.call([str(c) for c in command], stdin=subprocess.DEVNULL)
    if code:
        raise RuntimeError(f"{what} failed (code {code})")


def ready_text() -> str:
    """The checksum too, so that a newer build with the same version number is not skipped."""
    wheel = next(APP.glob("stepclock-*.whl"))
    version = (APP / "version.txt").read_text(encoding="utf-8").strip()
    return f"{version} {hashlib.sha256(wheel.read_bytes()).hexdigest()}"


def behind_a_proxy():
    """uv reads these words. Python knows the settings of Windows, uv does not. The certificates
    of the firm come from Windows too."""
    os.environ.setdefault("UV_SYSTEM_CERTS", "true")
    for kind, address in urllib.request.getproxies().items():
        if kind in ("http", "https"):
            os.environ.setdefault(f"{kind.upper()}_PROXY", address)


def packages(python: Path, cpu: bool):
    uv = APP / "uv.exe"
    if not python.exists():
        step("1 of 4  A private Python")
        run("Getting Python", uv, "venv", home() / "env", "--clear", "--python", sys.executable)
    card = not cpu and shutil.which("nvidia-smi")
    build = CUDA if card else "cpu"
    pip = [uv, "pip", "install", "--python", python]
    step("2 of 4  PyTorch, the largest part")
    # With checksums where the build wrote them down. The address of PyTorch is the only one that
    # has the version for a graphics card.
    lock = APP / f"torch-{build}.lock"
    if WHEELS.is_dir() and not lock.exists():       # this package holds one of the two
        lock = next(APP.glob("torch-*.lock"), lock)
    wanted = ["--no-deps", "--require-hashes", "-r", lock] if lock.exists() else list(TORCH)
    source = (["--no-index", "--find-links", WHEELS] if WHEELS.is_dir() else
              ["--index-url", f"https://download.pytorch.org/whl/{build}"])
    run("Getting PyTorch", *pip, *wanted, *source)
    step("3 of 4  Stepclock and the other packages")
    offline = ["--no-index", "--find-links", WHEELS] if WHEELS.is_dir() else []
    run("Getting the packages", *pip, "--no-deps", "--require-hashes",
        "-r", APP / "program.lock", *offline)
    run("Installing Stepclock", *pip, "--no-deps", "--reinstall-package", "stepclock",
        next(APP.glob("stepclock-*.whl")), *offline)


def path_of_windows():
    """A program that was installed a moment ago is on the path of new windows only."""
    if sys.platform != "win32":
        return
    import winreg
    more = []
    for root, key in ((winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                more.append(winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            continue
    os.environ["PATH"] = os.pathsep.join([*more, os.environ["PATH"]])


def ffmpeg_folder() -> Path | None:
    """ffmpeg from a zip that lay next to the installer, for computers without internet."""
    return next((f.parent for f in sorted((home() / "ffmpeg").rglob("ffmpeg.exe"))), None)


def find_ffmpeg() -> bool:
    if folder := ffmpeg_folder():
        os.environ["PATH"] = os.pathsep.join([str(folder), os.environ["PATH"]])
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def get_ffmpeg(quiet: bool):
    for file in sorted(APP.glob("ffmpeg*.zip"))[-1:]:
        with zipfile.ZipFile(file) as z:
            for name in z.namelist():
                # Only the two programs, by their own names, so that no path in the zip counts.
                if Path(name).name in ("ffmpeg.exe", "ffprobe.exe"):
                    (home() / "ffmpeg").mkdir(parents=True, exist_ok=True)
                    (home() / "ffmpeg" / Path(name).name).write_bytes(z.read(name))
    if find_ffmpeg():
        return
    step("4 of 4  ffmpeg, which reads the videos")
    if not quiet and shutil.which("winget"):
        print("ffmpeg is a free program by others. Windows can install it for you with winget.")
        if input("Install it now? (y/n) ").strip().lower() == "y":
            order = ["winget", "install", "--id", "Gyan.FFmpeg.Essentials", "-e", "--source",
                     "winget"]
            if subprocess.call([*order, "--version", FFMPEG]):
                subprocess.call(order)
            path_of_windows()
    if not find_ffmpeg():
        print("Without ffmpeg no video can be read. Later: open This computer on the page.")


def get_ready(cpu: bool, quiet: bool):
    done = home() / "env" / "ready.txt"
    want = ready_text()
    if done.exists() and done.read_text(encoding="utf-8").strip() == want:
        find_ffmpeg() or path_of_windows()
        return
    print(f"Stepclock {want.split()[0]} gets ready. This happens once.")
    if not WHEELS.is_dir():
        print("It needs the internet. With an NVIDIA card it gets about 3 GB. If it stops, start "
              "Stepclock again.")
    behind_a_proxy()
    done.unlink(missing_ok=True)
    packages(python_of("python.exe"), cpu)
    get_ffmpeg(quiet)
    # What a broken download left is only useful until here. The complete package leaves a second
    # copy of everything there. Not with "uv cache clean": uv runs this file and holds the lock
    # that it waits for.
    shutil.rmtree(home() / "cache", ignore_errors=True)
    done.write_text(want, encoding="utf-8")


def python_of(name: str) -> Path:
    return home() / "env" / "Scripts" / name


def open_program():
    os.environ["TORCH_HOME"] = str(home() / "model-code")
    subprocess.Popen([str(python_of("pythonw.exe")), "-m", "stepclock.app.desktop"], cwd=home(),
                     stdin=subprocess.DEVNULL)


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    for name in ("cpu", "quiet", "prepare"):
        p.add_argument(f"--{name}", action="store_true")
    a = p.parse_args(argv)
    home().mkdir(parents=True, exist_ok=True)
    try:
        get_ready(a.cpu, a.quiet)
        if not a.prepare:
            open_program()
    except (RuntimeError, OSError, StopIteration, zipfile.BadZipFile) as e:
        print(f"\n{e}\nCheck the internet connection and the free space (15 GB), then start "
              "Stepclock again.\nIn a firm, see docs/WINDOWS.md about a proxy.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
