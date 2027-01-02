"""Rows of a table that a PDF holds as text."""
import duckdb, pytest

from rst import pdf_lines

ROW = r"(?P<road>RJ ?- ?\d+) (?P<place>.*) (?P<km>[\d.]+,\d\d)"


def test_rows_are_read_and_numbered_over_the_pages():
    got = pdf_lines.rows(["HEAD\nRJ - 071 A ( B ) 1.014,10 ", "RJ -117 C 3,20\nfoot"], ROW, r"\d,\d\d")
    assert got == [{"page": 1, "line": 1, "road": "RJ - 071", "place": "A ( B )", "km": "1.014,10"}, {"page": 2, "line": 2, "road": "RJ -117", "place": "C", "km": "3,20"}]


def test_a_line_that_is_missed_stops_it():
    with pytest.raises(ValueError, match="page 1: a line that is not read as a row: ACESSO 3,20"):
        pdf_lines.rows(["RJ - 071 A 1,10\nACESSO 3,20"], ROW, r"\d,\d\d")
    with pytest.raises(ValueError, match="no line is read"):
        pdf_lines.rows(["a scan"], ROW, r"\d,\d\d")


def test_the_view(monkeypatch, tmp_path):
    page = type("P", (), {"extract_text": lambda self: "RJ - 071 A 1,10"})()
    monkeypatch.setattr(pdf_lines.pypdf, "PdfReader", lambda path: type("R", (), {"pages": [page]})())
    con = duckdb.connect()
    pdf_lines.prepare(con, {"id": "xx", "pdf_lines": {"file": "t.pdf", "row": ROW, "every": r"\d,\d\d"}}, "BR", tmp_path)
    assert con.execute("from raw").fetchall() == [(1, 1, "RJ - 071", "A", "1,10", "BR")]
