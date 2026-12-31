"""An Excel file whose formulas carry their results.

openpyxl writes formulas without results. Excel works them out when it opens the file, but a phone,
a mail preview or another program that only reads shows empty cells. The results are known here,
because the page shows the same numbers. So they are written beside the formulas.
"""
import re
import zipfile
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook

CELL = re.compile(rb'<c r="([A-Z]+\d+)"([^>]*)><f>(.*?)</f><v ?/?>(?:</v>)?</c>', re.S)


class Book(Workbook):
    def __init__(self):
        super().__init__()
        self.known: dict[tuple[object, str], float | str] = {}

    def put(self, ws, row: int, column: int, formula, result=None, form: str | None = None):
        """A cell. result: what its formula gives, or "" where it shows nothing."""
        cell = ws.cell(row, column, formula)
        if isinstance(formula, str) and formula.startswith("="):
            self.known[ws, cell.coordinate] = "" if result is None else result
        if form:
            cell.number_format = form
        return cell

    def save(self, filename):
        raw = BytesIO()
        super().save(raw)
        parts = {f"xl/worksheets/sheet{n}.xml": ws for n, ws in enumerate(self.worksheets, 1)}
        out = BytesIO()
        with zipfile.ZipFile(raw) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
            for item in old.infolist():
                data = old.read(item)
                if item.filename in parts:
                    data = self._with_results(data, parts[item.filename])
                new.writestr(item, data)
        if hasattr(filename, "write"):
            filename.write(out.getvalue())
        else:
            with open(filename, "wb") as f:
                f.write(out.getvalue())

    def _with_results(self, data: bytes, ws) -> bytes:
        def one(m):
            value = self.known.get((ws, m[1].decode()))
            if value is None:
                return m[0]
            attributes = re.sub(rb' t="\w+"', b"", m[2])
            if isinstance(value, str):
                attributes, text = attributes + b' t="str"', escape(value)
            else:
                text = repr(float(value))
            return (b'<c r="' + m[1] + b'"' + attributes + b"><f>" + m[3] + b"</f><v>"
                    + text.encode() + b"</v></c>")
        return CELL.sub(one, data)
