"""What can be checked about the installer without Windows. GitHub installs it for real."""
import ast
import re
import tomllib
from fnmatch import fnmatch
from pathlib import Path

import pytest

from stepclock.cli import parser

FOLDER = Path("packaging/windows")


def text(name):
    return (FOLDER / name).read_text(encoding="utf-8")


def test_the_example_job_in_the_package_is_the_one_in_the_repository():
    assert Path("stepclock/made_up_box.yaml").read_bytes() == Path(
        "configs/jobs/made_up_box.yaml").read_bytes()


def test_everything_the_installed_scripts_use_is_copied_by_the_build():
    copied = text("build.ps1")
    for name in ("start.cmd", "first_start.ps1", "stepclock.ico", "requirements.txt",
                 "constraints.txt", "version.txt", "uv.exe"):
        assert name in copied, name
    used = set(re.findall(r'\$App "([^"*]+)"', text("first_start.ps1")))
    assert used == {"uv.exe", "version.txt", "requirements.txt", "constraints.txt"}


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
    import importlib.util
    assert r'start "" env\Scripts\pythonw.exe -m stepclock.app.desktop' in text("start.cmd")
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
    first = text("first_start.ps1")
    assert f'"{cuda}"' in first
    pinned = re.search(r"^torch==\S+", Path("requirements.txt").read_text(), re.M)[0]
    assert pinned in setup and pinned in first


def test_the_uninstaller_leaves_the_study_alone():
    gone = text("stepclock.iss").split("[UninstallDelete]")[1].split("[Messages]")[0]
    assert re.findall(r'Name: "([^"]+)"', gone) == [
        rf"{{localappdata}}\Stepclock\{made}" for made in ("env", "python", "cache")]
    assert "PrivilegesRequired=lowest" in text("stepclock.iss")


def test_every_file_that_the_installer_script_names_is_there():
    icon = re.search(r"^SetupIconFile=(.+)$", text("stepclock.iss"), re.M)[1]
    assert (FOLDER / icon.replace("\\", "/")).resolve().is_file()
