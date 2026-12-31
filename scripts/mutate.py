"""Do the tests notice a wrong line? Puts one small mistake at a time into a copy of the program and
runs the tests that belong to it. A mistake that no test notices survives, and is printed.

python scripts/mutate.py                          40 mistakes in timing.py, dtw.py and db.py
python scripts/mutate.py --many 200 --seed 7      others, and more of them
A survivor is not always a gap: some mistakes change nothing that anybody can see.
"""
import argparse
import ast
import copy
import os
import random
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A module, and the tests that should notice.
WATCHED = {
    "stepclock/metrics/timing.py": ["test_timing.py", "test_ordered.py", "test_step_error.py",
                                    "test_practice.py", "test_line.py"],
    "stepclock/steps/dtw.py": ["test_dtw.py", "test_models.py"],
    "stepclock/app/db.py": ["test_db.py", "test_history.py", "test_backup.py", "test_random.py",
                            "test_review.py"],
}
OTHER = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq,
         ast.NotEq: ast.Eq, ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div,
         ast.Div: ast.Mult, ast.And: ast.Or, ast.Or: ast.And, ast.In: ast.NotIn,
         ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}


def places(tree) -> list[tuple[int, str]]:
    """(number of the node, what can be wrong there)"""
    out = []
    for i, n in enumerate(ast.walk(tree)):
        if isinstance(n, ast.Compare) and type(n.ops[0]) in OTHER:
            out.append((i, "compare"))
        elif isinstance(n, ast.BinOp | ast.BoolOp) and type(n.op) in OTHER:
            out.append((i, "operator"))
        elif isinstance(n, ast.Constant) and type(n.value) in (int, float):
            out.append((i, "number"))
        elif isinstance(n, ast.If):
            out.append((i, "condition"))
    return out


def broken(tree, place) -> tuple[ast.AST, int]:
    """The same code with one mistake, and its line."""
    tree = copy.deepcopy(tree)
    i, kind = place
    n = list(ast.walk(tree))[i]
    if kind == "compare":
        n.ops[0] = OTHER[type(n.ops[0])]()
    elif kind == "operator":
        n.op = OTHER[type(n.op)]()
    elif kind == "number":
        n.value += 1
    else:
        n.test = ast.UnaryOp(ast.Not(), n.test)
    return ast.fix_missing_locations(tree), n.lineno


def survives(folder: Path, file: str, code: str, tests) -> bool:
    (folder / file).write_text(code, encoding="utf-8")
    env = os.environ | {"PYTHONPATH": str(folder), "OMP_NUM_THREADS": "1", "CI": ""}
    try:
        return subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider",
             *(f"tests/{t}" for t in tests if (folder / "tests" / t).exists())],
            cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=400).returncode == 0
    except subprocess.TimeoutExpired:
        return False                    # an endless loop is noticed too


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--many", type=int, default=40)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    p.add_argument("--only", help="a part of the name of the module")
    p.add_argument("--least", type=float, default=0, help="fail below this share, such as 0.8")
    a = p.parse_args()
    trees = {f: ast.parse((ROOT / f).read_text(encoding="utf-8")) for f in WATCHED
             if not a.only or a.only in f}
    every = [(f, place) for f, tree in trees.items() for place in places(tree)]
    picked = random.Random(a.seed).sample(every, min(a.many, len(every)))   # noqa: S311

    def one(job):
        n, (file, place) = job
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "copy"
            shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns(
                ".git", "data*", "node_modules", "weights", "build", "dist", ".venv"))
            tree, line = broken(trees[file], place)
            lived = survives(folder, file, ast.unparse(tree), WATCHED[file])
        print("." if not lived else f"\n{file}, line {line}: another {place[1]} is not noticed: "
              f"{(ROOT / file).read_text(encoding='utf-8').splitlines()[line - 1].strip()}",
              end="", flush=True)
        return lived
    with ThreadPoolExecutor(a.jobs) as pool:
        lived = sum(pool.map(one, enumerate(picked)))
    share = 1 - lived / max(1, len(picked))
    print(f"\n{len(picked) - lived} of {len(picked)} mistakes were noticed ({share:.0%})")
    return int(share < a.least)


if __name__ == "__main__":
    sys.exit(main())
