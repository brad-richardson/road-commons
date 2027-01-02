"""Tables in a PDF that holds its text as letters and prints one row a line. For a config with `converter: rst.pdf_lines` and
  pdf_lines: {file: table.pdf, row: '(?P<road>RJ-\\d+) (?P<km>[\\d,]+)', every: '\\d,\\d\\d'}
`row` is a pattern for a whole line; its named groups become the text columns of the view `raw`, next to `page` and `line` (counted from 1 in the file, rows only). Every line in which `every` is
found has to be a row, otherwise the conversion stops: a row that a new edition writes in another way is not lost in silence. Scans, and tables whose text comes out in disorder, are for rst/orders.py."""
import pathlib, re

import pypdf

from . import checked


def rows(texts, row, every):
    """The rows of the pages' texts as dictionaries."""
    row, every, out = re.compile(row), re.compile(every), []
    for page, text in enumerate(texts, 1):
        for line in text.split("\n"):
            if m := row.fullmatch(line.strip()):
                out.append({"page": page, "line": len(out) + 1} | m.groupdict())
            elif every.search(line):
                raise ValueError(f"page {page}: a line that is not read as a row: {line.strip()[:200]}")
    if not out:
        raise ValueError("no line is read as a row")
    return out


def prepare(con, cfg, area, folder):
    p = cfg["pdf_lines"]
    found = rows([page.extract_text() for page in pypdf.PdfReader(pathlib.Path(folder) / p["file"]).pages], p["row"], p["every"])
    names = [checked.quoted(n, f"{cfg.get('id')}: a name in the pattern of pdf_lines") for n in found[0]]
    con.execute(f"create or replace temp table pdf_rows ({', '.join(f'{n} ' + ('int' if n.strip(chr(34)) in ('page', 'line') else 'varchar') for n in names)})")
    con.executemany(f"insert into pdf_rows values ({', '.join('?' * len(names))})", [list(r.values()) for r in found])
    con.execute(f"create or replace temp view raw as select *, '{checked.inner(area)}' as area from pdf_rows")
