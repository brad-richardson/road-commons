"""Files a person downloads, whose name and inner folder carry a date."""
import json, zipfile

import pytest

from rst import convert, fetch, recode


def cfg(folder):
    return {"id": "xx", "areas": {"XX": None}, "fetch": {"method": "file", "by_hand": "https://example.org/page", "files": {"DATA.zip": f"file://{folder}/*DATA.zip"}}}


def test_the_file_is_found_and_its_page_recorded(tmp_path):
    raw = tmp_path / "raw folder"
    raw.mkdir()
    with pytest.raises(SystemExit, match="0 files match .*example.org/page"):
        fetch.file_area(cfg(raw), raw, "XX")
    with zipfile.ZipFile(raw / "[2026-07-16]DATA.zip", "w") as z:
        z.writestr("[2026-07-16]DATA/LINK.shp", "a")
        z.writestr("[2026-07-16]DATA/BIGLINK.shp", "b")
    (raw / "._[2026-07-16]DATA.zip").write_text("left by macOS")
    s = fetch.file_area(cfg(raw), raw, "XX")
    record = s["files"]["DATA.zip"]
    assert s["done"] and (record["url"], record["name_at_publisher"], record["modified"]) == ("https://example.org/page", "[2026-07-16]DATA.zip", None)
    assert "raw folder" not in json.dumps(s)
    folder = raw / "XX"
    assert convert.place("{in:DATA.zip:link.shp} {dir}", cfg(raw), "XX", folder) == f"/vsizip/{folder}/DATA.zip/[2026-07-16]DATA/LINK.shp {folder}"
    with pytest.raises(ValueError, match="0 files called NODE.shp"):
        convert.place("{in:DATA.zip:NODE.shp}", cfg(raw), "XX", folder)
    with pytest.raises(ValueError, match="2 files called"):
        convert.place("{in:DATA.zip:*.shp}", cfg(raw), "XX", folder)


def test_the_only_file_of_a_kind_is_found_by_its_ending(tmp_path):
    with zipfile.ZipFile(tmp_path / "rosen.zip", "w") as z:
        z.writestr("路線/路線図.SHP", "a")
        z.writestr("路線/路線図.shp.xml", "b")
    assert convert.inside(tmp_path / "rosen.zip", "*.shp") == f"/vsizip/{tmp_path}/rosen.zip/路線/路線図.SHP"


def test_files_from_two_pages(tmp_path):
    for name in "ab":
        (tmp_path / f"{name}_2024.csv").write_text(name)
    c = cfg(tmp_path)
    c["fetch"] |= {"by_hand": {n: f"https://example.org/{n}" for n in "ab"}, "files": {n: f"file://{tmp_path}/{n}_*.csv" for n in "ab"}}
    s = fetch.file_area(c, tmp_path, "XX")
    assert [s["files"][n]["url"] for n in "ab"] == ["https://example.org/a", "https://example.org/b"]


def test_two_editions_are_refused(tmp_path):
    for day in "12":
        (tmp_path / f"{day}DATA.zip").write_bytes(b"x")
    with pytest.raises(SystemExit, match="2 files match"):
        fetch.file_area(cfg(tmp_path), tmp_path, "XX")


def test_text_in_an_encoding_gdal_does_not_know():
    con, name = convert.connect(), "삼은5길"
    as_latin = name.encode("cp949").decode("latin-1")
    con.execute("create temp view raw as select * from (values (1, ?, 'x'), (2, ?, 'y'), (3, null, 'z'), (4, 'A1', null)) t(id, name, other)".replace("?", "'{}'").format(as_latin, as_latin[:-1]))
    recode.prepare(con, {"recode": {"encoding": "cp949", "columns": ["name", "other"]}}, "XX", None)
    assert con.execute("select * from raw order by id").fetchall() == [(1, name, "x"), (2, "삼은5", "y"), (3, None, "z"), (4, "A1", None)]
    with pytest.raises(UnicodeDecodeError):
        recode.decoded("\xff\xff" + as_latin, "cp949")
