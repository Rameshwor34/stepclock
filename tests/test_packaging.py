"""What can be checked about the installer without Windows. GitHub installs it for real."""
import ast
import hashlib
import importlib.util
import re
import tomllib
import zipfile
from fnmatch import fnmatch
from pathlib import Path

import pytest

from stepclock.cli import parser

FOLDER = Path("packaging/windows")


def module(path):
    spec = importlib.util.spec_from_file_location(Path(path).stem, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def first_start():
    return module(FOLDER / "first_start.py")


lock = module("scripts/lock.py")


def text(name):
    return (FOLDER / name).read_text(encoding="utf-8")


def test_the_example_job_in_the_package_is_the_one_in_the_repository():
    assert Path("stepclock/made_up_box.yaml").read_bytes() == Path(
        "configs/jobs/made_up_box.yaml").read_bytes()


def test_everything_the_installed_scripts_use_is_copied_by_the_build():
    copied = text("build.ps1")
    for name in ("start.cmd", "first_start.py", "stepclock.ico", "program.lock", "version.txt",
                 "uv.exe"):
        assert name in copied, name
    used = set(re.findall(r'APP / "([^"*]+)"', text("first_start.py")))
    assert used == {"uv.exe", "version.txt", "program.lock", "wheels"}
    assert {"uv.exe", "first_start.py", "home.txt", "wheels", "python"} == set(
        re.findall(r"%~dp0([\w.]+)", text("start.cmd")))


def test_the_installed_program_never_starts_powershell():
    """Managed computers often forbid scripts of PowerShell, also with a switch."""
    for name in ("start.cmd", "first_start.py"):
        code = "\n".join(x for x in text(name).splitlines() if not x.startswith(("rem", "#")))
        assert "powershell" not in code.split('"""')[-1].lower()
    assert "powershell" not in text("stepclock.iss").lower()


def test_the_container_gets_every_file_of_the_program():
    """.dockerignore names what may come in. The languages and their fonts were forgotten."""
    let_in = [r[1:].rstrip("/") for r in Path(".dockerignore").read_text().split() if r[0] == "!"]
    files = [f.as_posix() for f in Path("stepclock").rglob("*")
             if f.is_file() and f.suffix != ".pyc" and "egg-info" not in str(f)]
    assert len(files) > 60
    assert not [f for f in files if not any(fnmatch(f, r.replace("**/", "*")) for r in let_in)]


def test_the_installed_program_gets_every_package_that_the_tests_ran_with():
    """The installer takes the list in pyproject.toml. The window was missing there."""
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]

    def names(lines):
        return {re.match(r"[\w-]+", x)[0].lower().replace("_", "-") for x in lines
                if x[:1].isalpha()}
    tested = names(Path("requirements.txt").read_text(encoding="utf-8").splitlines())
    more = project["optional-dependencies"]
    extra = names(more["dev"] + more["data"])
    assert tested - extra == names(project["dependencies"])


def test_no_started_program_shares_the_input_of_stepclock():
    """On Windows a program stops for good if it gets an input from which another thread reads.
    git did, and learning never ended."""
    shared = []
    for f in Path("stepclock").rglob("*.py"):
        shared += [f"{f.name}, line {node.lineno}"
                   for node in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and getattr(node.func.value, "id", "") == "subprocess"
                   and not {"stdin", "input"} & {k.arg for k in node.keywords}]
    assert not shared


def test_the_installed_program_starts_in_its_own_window():
    first = first_start()
    assert '"-m", "stepclock.app.desktop"' in text("first_start.py") and first.open_program
    assert importlib.util.find_spec("stepclock.app.desktop")


@pytest.mark.parametrize("script", ["try_installer.ps1"])
def test_the_scripts_give_commands_that_exist(script):
    calls = re.findall(r'(?:stepclock\.exe|\$program|\$program ")\s*"?((?:app|demo)[^"\n]*)',
                       text(script))
    assert calls
    for line in calls:
        parser().parse_args(line.split())


def test_the_torch_of_the_installer_is_the_one_of_the_setup_script():
    setup = Path("scripts/setup_windows.ps1").read_text(encoding="utf-8")
    cuda = re.search(r'\$Cuda = "(cu\d+)"', setup)[1]
    first = first_start()
    assert first.CUDA == cuda == lock.BUILDS[1]
    assert first.TORCH == tuple(f"{k}=={v}" for k, v in lock.TORCH.items())
    pinned = re.search(r"^torch==\S+", Path("requirements.txt").read_text(), re.M)[0]
    assert pinned == first.TORCH[0]
    for name in (setup, text("build.ps1"), Path(".github/workflows/tests.yml").read_text(),
                 Path("Dockerfile").read_text()):
        assert " ".join(first.TORCH) in name


def test_the_uninstaller_leaves_the_study_alone():
    gone = text("stepclock.iss").split("[UninstallDelete]")[1].split("[Messages]")[0]
    assert re.findall(r'Name: "([^"]+)"', gone) == [
        *(rf"{{code:Home}}\{made}" for made in ("env", "python", "cache", "ffmpeg")),
        r"{app}\home.txt"]
    code = text("stepclock.iss").split("[Code]")[1]
    assert "MB_DEFBUTTON2" in code and "'DELETESTUDIES'" in code       # No is the usual answer
    assert "if not Studies then Exit;" in code.split("RegDeleteKey")[1].split("Gone(")[0]
    assert "PrivilegesRequired=lowest" in text("stepclock.iss")


def test_every_file_that_the_installer_script_names_is_there():
    icon = re.search(r"^SetupIconFile=(.+)$", text("stepclock.iss"), re.M)[1]
    assert (FOLDER / icon.replace("\\", "/")).resolve().is_file()


# ---- the lists with checksums ----
def packages(name):
    """{package: (version, marks, checksums)}"""
    out = {}
    for part in re.split(r"\n(?=[a-z])", Path(name).read_text(encoding="utf-8")):
        if m := re.match(r"([\w.-]+)==(\S+)", part):
            out[lock.name(m[1])] = (m[2], re.findall(r"sha256:([0-9a-f]{64})\b", part))
    return out


def test_every_package_has_a_checksum_and_the_version_that_was_tested():
    all_, installed = packages("requirements.lock"), packages(FOLDER / "program.lock")
    want = {lock.name(x): re.search(r"==(\S+)", x)[1] for x in lock.wanted()}
    assert {k: v for k, (v, _) in all_.items()} == want
    assert all(sums for _, sums in all_.values()) and len(all_) > 60
    assert {k for k in all_ if k not in installed} == lock.TESTS
    assert all(all_[k] == installed[k] for k in installed)


def test_the_installer_takes_no_folder_that_holds_the_files_of_somebody():
    """The first start empties env in this folder, and removing the program deletes env, python and
    cache. try_installer.ps1 tries it with the real installer."""
    code = text("stepclock.iss").split("[Code]")[1]
    ask = code.split("function NextButtonClick")[1].split("\nend;")[0]
    assert "Ours(" in ask and "Result := False" in ask
    assert "SaveStringToFile(Home('') + Mark" in code.split("procedure CurStepChanged")[1]
    tried = text("try_installer.ps1")
    assert "a folder with other files is refused" in tried and "nothing in it was touched" in tried


def test_no_package_is_missing_in_the_list_of_the_installer():
    """pip and uv get --no-deps there, so nothing else would notice."""
    from importlib.metadata import requires

    from packaging.requirements import Requirement
    there = set(packages(FOLDER / "program.lock")) | set(lock.TORCH)
    todo = [Requirement(r) for r in tomllib.loads(Path("pyproject.toml").read_text(
        encoding="utf-8"))["project"]["dependencies"]]
    seen = set()
    while todo:
        r = todo.pop()
        name = lock.name(r.name)
        if name in seen or r.marker and not r.marker.evaluate({"extra": ""}):
            continue
        seen.add(name)
        assert name in there or name.startswith(("nvidia-", "cuda-", "triton")), name
        if name != "pywebview":                 # only on Windows
            todo += [Requirement(x) for x in requires(name) or []]
    assert len(seen) > 30


# ---- the first start, with programs that only write down what they were asked ----
@pytest.fixture
def start(tmp_path, monkeypatch):
    m = first_start()
    app, home = tmp_path / "app", tmp_path / "home"
    app.mkdir()
    (app / "stepclock-0.2.0-py3-none-any.whl").write_bytes(b"wheel")
    (app / "version.txt").write_text("0.2.0\n")
    m.APP, m.WHEELS, m.asked, m.have = app, app / "wheels", [], {"ffmpeg", "ffprobe"}
    monkeypatch.setenv("STEPCLOCK_HOME", str(home))
    monkeypatch.setenv("PATH", "")
    for name in ("UV_SYSTEM_CERTS", "HTTPS_PROXY", "HTTP_PROXY", "TORCH_HOME"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv(name, "")            # so that it is put back afterwards
        monkeypatch.delenv(name)

    def call(command, **k):
        m.asked.append([Path(c).name if "uv.exe" in c else str(c) for c in command])
        if "venv" in command:
            (home / "env").mkdir(parents=True, exist_ok=True)
        return 0
    monkeypatch.setattr(m.subprocess, "call", call)
    monkeypatch.setattr(m.subprocess, "Popen", lambda c, **k: m.asked.append(["open", k["cwd"]]))
    monkeypatch.setattr(m.shutil, "which", lambda name: name if name in m.have else None)
    monkeypatch.setattr(m.urllib.request, "getproxies", dict)
    return m


def test_the_first_start_gets_everything_and_the_second_only_opens(start):
    (start.home() / "cache" / "half").mkdir(parents=True)
    assert start.main(["--quiet"]) == 0
    # uv runs this file and holds its cache. "uv cache clean" from in here waits five minutes.
    assert not (start.home() / "cache").exists()
    venv, torch, packs, program, opened = start.asked
    assert venv[:2] == ["uv.exe", "venv"] and "https://download.pytorch.org/whl/cpu" in torch
    assert "--require-hashes" in packs and "--no-deps" in packs
    assert "stepclock" in program and opened[0] == "open"
    start.asked.clear()
    assert start.main([]) == 0 and [a[0] for a in start.asked] == ["open"]
    (start.APP / "stepclock-0.2.0-py3-none-any.whl").write_bytes(b"newer build")
    start.asked.clear()
    assert start.main(["--quiet", "--prepare"]) == 0
    assert len(start.asked) == 4 and ["open", start.home()] not in start.asked


def test_the_graphics_card_decides_which_pytorch_comes(start):
    start.have.add("nvidia-smi")
    start.main(["--quiet"])
    assert any(f"https://download.pytorch.org/whl/{start.CUDA}" in a for a in start.asked)
    start.asked.clear()
    (start.home() / "env" / "ready.txt").unlink()
    start.main(["--quiet", "--cpu"])
    assert any("https://download.pytorch.org/whl/cpu" in a for a in start.asked)


def test_the_complete_package_never_asks_the_internet(start):
    start.WHEELS.mkdir()
    (start.APP / "torch-cu132.lock").write_text("torch==2.16.0 --hash=sha256:0")
    (start.home() / "cache" / "archive-v0").mkdir(parents=True)
    assert start.main(["--quiet"]) == 0
    assert not (start.home() / "cache").exists()        # a second copy of every package
    installs = [a for a in start.asked if a[:3] == ["uv.exe", "pip", "install"]]
    assert len(installs) == 3 and all("--no-index" in a for a in installs)
    assert not any("https:" in word for a in start.asked for word in map(str, a))
    assert "--require-hashes" in installs[0]


def test_a_start_that_failed_says_so_and_tries_again_next_time(start, monkeypatch, capsys):
    monkeypatch.setattr(start.subprocess, "call", lambda c, **k: 1)
    assert start.main(["--quiet"]) == 1
    assert "Getting Python failed" in capsys.readouterr().out
    assert not (start.home() / "env" / "ready.txt").exists()


def test_the_proxy_and_the_certificates_of_the_firm_are_used(start, monkeypatch):
    monkeypatch.setattr(start.urllib.request, "getproxies",
                        lambda: {"https": "http://proxy:8080", "ftp": "x"})
    start.main(["--quiet"])
    assert start.os.environ["HTTPS_PROXY"] == "http://proxy:8080"
    assert start.os.environ["UV_SYSTEM_CERTS"] == "true"
    monkeypatch.setenv("HTTPS_PROXY", "http://mine:1")          # what somebody set stays
    start.behind_a_proxy()
    assert start.os.environ["HTTPS_PROXY"] == "http://mine:1"


def test_ffmpeg_from_a_zip_next_to_the_installer(start):
    start.have.clear()
    with zipfile.ZipFile(start.APP / "ffmpeg-9.zip", "w") as z:
        z.writestr("ffmpeg-9/bin/ffmpeg.exe", "one")
        z.writestr("../../ffprobe.exe", "two")                  # a path that leads outside
        z.writestr("ffmpeg-9/bin/ffplay.exe", "three")
    start.main(["--quiet"])
    assert sorted(f.name for f in start.home().rglob("ff*.exe")) == ["ffmpeg.exe", "ffprobe.exe"]
    assert not list(start.home().parent.parent.glob("ffprobe.exe"))
    assert str(start.home() / "ffmpeg") in start.os.environ["PATH"]


def test_nothing_is_asked_in_a_quiet_start_and_a_missing_ffmpeg_is_no_end(start, monkeypatch):
    start.have = {"winget"}
    monkeypatch.setattr("builtins.input", lambda text: pytest.fail("it asked"))
    assert start.main(["--quiet"]) == 0
    assert not any("winget" in a for a in start.asked)
    monkeypatch.setattr("builtins.input", lambda text: "y")
    start.get_ffmpeg(quiet=False)
    order = next(a for a in start.asked if a[0] == "winget")
    assert order[-2:] == ["--version", start.FFMPEG]


def test_a_build_says_its_commit_and_a_release_does_not():
    build = text("build.ps1")
    assert "stepclock\\commit.txt" in build and '"" } else { git rev-parse' in build
    assert '"commit.txt"' in Path("pyproject.toml").read_text()


def test_the_checksum_of_uv_is_checked_before_it_is_used():
    build = text("build.ps1")
    assert build.index("another checksum") < build.index("Expand-Archive")
    assert len(re.search(r'-ne "([0-9A-F]+)"', build)[1]) == len(hashlib.sha256().hexdigest())


def test_a_package_that_was_built_here_is_in_the_list_of_the_complete_package(tmp_path):
    """Some packages come only as source. Their wheel is made here, so nobody published its sum."""
    (tmp_path / "wheels").mkdir()
    for file, inside in (("proxy_tools-0.1.0-py3-none-any.whl", b"built"),
                         ("click-8.0-py3-none-any.whl", b"fetched"),
                         ("torch-2.16.0+cpu-cp313-cp313-win_amd64.whl", b"has a list of its own")):
        (tmp_path / "wheels" / file).write_bytes(inside)
    sums = {x: hashlib.sha256(x).hexdigest() for x in (b"built", b"fetched")}
    lock = tmp_path / "program.lock"
    before = (f"# a note\nclick==8.0 \\\n    --hash=sha256:{sums[b'fetched']}\n"
              "proxy-tools==0.1.0 ; sys_platform == 'win32' \\\n    --hash=sha256:source\n")
    lock.write_text(before, encoding="utf-8")
    add = module(FOLDER / "add_built.py").add
    assert add(tmp_path) == ["proxy-tools"]
    after = lock.read_text(encoding="utf-8")
    assert after == before.replace("'win32' \\\n", "'win32' \\\n"
                                   f"    --hash=sha256:{sums[b'built']} \\\n")
    assert add(tmp_path) == [] and lock.read_text(encoding="utf-8") == after
    (tmp_path / "wheels" / "click-9.0-py3-none-any.whl").write_bytes(b"another version")
    with pytest.raises(ValueError, match="click"):
        add(tmp_path)
    assert "add_built.py" in text("build.ps1")
