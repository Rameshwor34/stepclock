"""Every text that can be translated, and what is missing in each language.

python scripts/words.py             what is missing or no longer used
python scripts/words.py --write     bring the files in languages/ up to date. New texts get ""
python scripts/words.py --check de "Name of the native speaker" [text ...]
                                    move texts to the checked ones. Without a text: all of them
python scripts/words.py --sheet de check.xlsx
                                    an Excel file for the native speaker: each text, where it
                                    stands, what a short one means, and room for a better one
python scripts/words.py --read de "Name of the native speaker" check.xlsx
                                    take the file back. Rows with an x or a better text are checked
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
# What a short text means, because "Line" alone could be a line of text or a line in a factory.
NOTES = json.loads((ROOT / "scripts/notes.json").read_text(encoding="utf-8"))
WHERE = {"app/pdf.py": "printed sheet", "app/export.py": "Excel file", "cli.py": "command",
         "app/static/phone.html": "page on the phone", "app/static/phone.mjs": "page on the phone",
         "app/static/index.html": "page"}
HEAD = ["Text", "Where", "What it means", "Now", "Right? Write x", "Better"]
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


def where(files: list[str]) -> str:
    return ", ".join(sorted({WHERE.get(f, "page" if f.startswith("app/static") else "message")
                             for f in files}))


def to_sheet(language: str, keys: dict[str, list[str]], out):
    """The file that a native speaker fills in. What nobody has checked comes first."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    f = json.loads((PACKAGE / f"languages/{language}.json").read_text(encoding="utf-8"))
    book = Workbook()
    page = book.active
    page.title = language
    page.append(["Compare each text with the one beside it. Write x when it is right, or write a "
                 "better one. Leave {names} and {0} in braces as they are; you may move them."])
    page.append(HEAD)
    for k in sorted(keys, key=lambda k: (k in f["checked"], where(keys[k]), k)):
        page.append([k, where(keys[k]), NOTES.get(k, ""), f["checked"].get(k, f["machine"].get(k)),
                     "x" if k in f["checked"] else "", ""])
    for column, width in zip("ABCDEF", (60, 16, 40, 60, 10, 60)):
        page.column_dimensions[column].width = width
    for row in page.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.data_type = "s" if cell.value else cell.data_type      # a text may start with =
    for cell in page[2]:
        cell.font = Font(bold=True)
    page.freeze_panes = "A3"
    book.save(out)


def from_sheet(f: dict, keys, file) -> tuple[int, list[str]]:
    """(texts that are checked now, what has to be written again)."""
    from openpyxl import load_workbook
    n, wrong = 0, []
    for k, _, _, now, right, better, *_ in load_workbook(file).active.iter_rows(
            min_row=3, min_col=1, max_col=6, values_only=True):
        text = str(better or "").strip() or (str(now or "") if str(right or "").strip() else "")
        if not text:
            continue
        if k not in keys:
            wrong.append(f"no longer in the program: {k}")
        elif gaps(text) != gaps(k):
            wrong.append(f"other names in braces: {k}")
        else:
            f["machine"].pop(k, None)
            f["checked"][k] = text
            n += 1
    return n, wrong


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--write", action="store_true")
    p.add_argument("--check", nargs="+", metavar="LANGUAGE WHO TEXT")
    p.add_argument("--sheet", nargs=2, metavar=("LANGUAGE", "FILE"))
    p.add_argument("--read", nargs=3, metavar=("LANGUAGE", "WHO", "FILE"))
    a = p.parse_args(argv)
    keys, wrong = everything()
    if a.sheet:
        to_sheet(a.sheet[0], keys, a.sheet[1])
        print(f"{a.sheet[1]} is ready for the native speaker")
        return 0
    bad = len(wrong)
    for w in wrong:
        print("not one plain text:", w)
    for path in sorted((PACKAGE / "languages").glob("*.json")):
        f = json.loads(path.read_text(encoding="utf-8"))
        if a.check and a.check[0] == path.stem:
            who, only = a.check[1], a.check[2:] or list(f["machine"])
            f["checked"] |= {k: f["machine"].pop(k) for k in only}
            f["checked_by"] = sorted({*f["checked_by"], who})
        if a.read and a.read[0] == path.stem:
            n, again = from_sheet(f, keys, a.read[2])
            f["checked_by"] = sorted({*f["checked_by"], a.read[1]})
            print(f"{n} texts are checked by {a.read[1]}", *again, sep="\n")
        if a.write:
            f["checked"] = {k: v for k, v in f["checked"].items() if k in keys}
            f["machine"] = {k: f["machine"].get(k, "") for k in keys if k not in f["checked"]}
        if a.write or a.check or a.read:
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
