"""Every text that can be translated, and what is missing in each language.

python scripts/words.py             what is missing or no longer used
python scripts/words.py --write     bring the files in languages/ up to date. New texts get ""
python scripts/words.py --check de "Name of the native speaker" [text ...]
                                    move texts to the checked ones. Without a text: all of them
"""
import argparse
import ast
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from string import Formatter

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "stepclock"
PAGES = ("index.html", "phone.html")
# Words that are the same everywhere, and examples of what to type.
NAMES = {"Stepclock", "pack_shirt", "raw/video.mp4"}
SHOWN = ("placeholder", "title", "aria-label", "alt")
EMPTY = {"input", "img", "br", "meta", "link", "hr"}


def in_python(text: str) -> tuple[list[str], list[str]]:
    """(texts, lines where say() gets something else than one plain text)."""
    found, wrong = [], []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "say":
            first = node.args[0] if len(node.args) == 1 else None
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                found.append(first.value)
            else:
                wrong.append(f"line {node.lineno}")
    return found, wrong


def unmarked(text: str) -> list[str]:
    """Messages without a gap that a file raises as they are. words.why() translates them."""
    return [n.exc.args[0].value for n in ast.walk(ast.parse(text))
            if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args
            and isinstance(n.exc.args[0], ast.Constant)]


def in_script(text: str) -> tuple[list[str], list[str]]:
    """The texts in t("...") of a page script."""
    found, wrong = [], []
    for m in re.finditer(r'(?<![\w.$])t\(\s*("(?:[^"\\\n]|\\.)*")?', text):
        if m[1]:
            found.append(json.loads(m[1]))
        else:
            wrong.append(f"line {text.count(chr(10), 0, m.start()) + 1}")
    return found, wrong


def worth(key: str) -> bool:
    """Is there a word in it, and not only a key of the keyboard or a number?"""
    return key not in NAMES and bool(re.search(r"[^\W\d_]{2}", re.sub(r"\{\w+\}", "", key)))


class _Page(HTMLParser):
    """The same rule as translatePage() in words.mjs: an element with words of its own is one
    text, and the elements inside it are {0}, {1} and so on."""
    def __init__(self):
        super().__init__()
        self.open: list[dict] = [{"tag": "", "text": "", "own": False, "inside": 0}]
        self.found: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.found += [" ".join(v.split()) for k, v in attrs if k in SHOWN and v]
        outer = self.open[-1]
        outer["text"] += f"{{{outer['inside']}}}"
        outer["inside"] += 1
        if tag not in EMPTY:
            self.open.append({"tag": tag, "text": "", "own": False, "inside": 0})

    def handle_data(self, data):
        self.open[-1]["text"] += data
        self.open[-1]["own"] |= bool(data.strip())

    def handle_endtag(self, tag):
        if tag in EMPTY:
            return
        e = self.open.pop()
        if e["tag"] != tag:
            raise ValueError(f"<{e['tag']}> is closed by </{tag}>")
        if e["own"] and tag not in ("script", "style"):
            self.found.append(" ".join(e["text"].split()))


def in_page(text: str) -> list[str]:
    page = _Page()
    page.feed(text)
    return [k for k in page.found if worth(k)]


def everything() -> tuple[dict[str, list[str]], list[str]]:
    """({text: files}, what cannot be translated because of how it is written)."""
    found: dict[str, list[str]] = {}
    wrong: list[str] = []

    def add(file, keys, bad=()):
        name = file.relative_to(PACKAGE).as_posix()
        wrong.extend(f"{name}, {b}" for b in bad)
        for k in keys:
            if name not in found.setdefault(k, []):
                found[k].append(name)
    for f in sorted(PACKAGE.rglob("*.py")):
        text = f.read_text(encoding="utf-8")
        add(f, *in_python(text))
        if f.name == "blur.py":
            add(f, unmarked(text))
    static = PACKAGE / "app" / "static"
    for f in sorted(set(static.glob("*.mjs")) - {static / "words.mjs"}):
        add(f, *in_script(f.read_text(encoding="utf-8")))
    for name in PAGES:
        add(static / name, in_page((static / name).read_text(encoding="utf-8")))
    return found, wrong


def gaps(text: str) -> list[str]:
    """The names in braces with how they are written, in alphabetical order."""
    return sorted(f"{name}:{spec}" for _, name, spec, _ in Formatter().parse(text)
                  if name is not None)


def compare(file: dict, keys) -> dict[str, list[str]]:
    have = {**file["machine"], **file["checked"]}
    return {"missing": [k for k in keys if not have.get(k, "").strip()],
            "unused": [k for k in have if k not in keys],
            "other gaps": [k for k in keys if have.get(k) and gaps(k) != gaps(have[k])],
            "twice": sorted(file["machine"].keys() & file["checked"].keys())}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--write", action="store_true")
    p.add_argument("--check", nargs="+", metavar="LANGUAGE WHO TEXT")
    a = p.parse_args(argv)
    keys, wrong = everything()
    bad = len(wrong)
    for w in wrong:
        print("not one plain text:", w)
    for path in sorted((PACKAGE / "languages").glob("*.json")):
        f = json.loads(path.read_text(encoding="utf-8"))
        if a.check and a.check[0] == path.stem:
            who, only = a.check[1], a.check[2:] or list(f["machine"])
            f["checked"] |= {k: f["machine"].pop(k) for k in only}
            f["checked_by"] = sorted({*f["checked_by"], who})
        if a.write:
            f["checked"] = {k: v for k, v in f["checked"].items() if k in keys}
            f["machine"] = {k: f["machine"].get(k, "") for k in keys if k not in f["checked"]}
        if a.write or a.check:
            path.write_text(json.dumps(f, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for what, texts in compare(f, keys).items():
            bad += len(texts)
            for t in texts:
                print(f"{path.stem}, {what}: {t}")
        print(f"{path.stem}: {len(f['checked'])} checked by a native speaker, "
              f"{len(f['machine'])} by a machine only")
    print(f"{len(keys)} texts")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
