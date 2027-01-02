"""The road register of Flanders: its SQL on a made-up shapefile with the fields of the publisher's catalogue. Sections are cut where a value changes, unknown stays empty, and each stretch is there once."""
import pathlib, sys, zipfile

import pytest

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from rst import attributes, convert, provenance

shapefile = pytest.importorskip("shapefile")
SECTION = dict(LSTRNM="Kerkstraat", RSTRNM="Kerkstraat", WEGCAT="-9", LBLWEGCAT="niet van toepassing", LBLMORF="weg", LBLTGBEP="openbare weg", LBLBEHEER="Stad", METHODE=2)


def table(folder, name, fields, rows, lines=None):
    with shapefile.Writer(str(folder / name), shapeType=shapefile.POLYLINE if lines else shapefile.NULL) as w:
        for f in fields: w.field(f, *(("C", 80) if f in SECTION and f != "METHODE" or f in ("BEGINTIJD", "IDENT2", "EUNUMMER") else ("N", 15, 3)))
        for i, r in enumerate(rows):
            w.line([lines[i]]) if lines else w.null()
            w.record(*[r[f] for f in fields])


@pytest.fixture
def raw(tmp_path):
    made, folder = tmp_path / "made", tmp_path / "raw"
    made.mkdir(), folder.mkdir()
    x, y = 150000.0, 170000.0
    ids = [(1, 4, 103, 1), (2, 4, 114, 1), (3, 2, 103, 1), (4, 4, 101, 1), (5, 4, 103, 4), (6, 4, 125, 1)]  # section, status, form, access
    table(made, "Wegsegment", ["WS_OIDN", "STATUS", "MORF", "TGBEP", *SECTION], [SECTION | dict(WS_OIDN=i, STATUS=s, MORF=m, TGBEP=t) for i, s, m, t in ids], [[[x, y + 50 * i], [x + 100, y + 50 * i]] for i, *_ in ids])
    at = lambda i, f, t, **k: dict(WS_OIDN=i, VANPOS=f, TOTPOS=t, BEGINTIJD="20140220T143532", **k)
    where = ["WS_OIDN", "VANPOS", "TOTPOS", "BEGINTIJD"]
    table(made, "AttWegbreedte", [*where, "BREEDTE"], [at(1, 0, 40, BREEDTE=5), at(1, 40, 100.2, BREEDTE=7), at(2, 0, 100, BREEDTE=2), at(3, 0, 100, BREEDTE=5), at(4, 0, 100, BREEDTE=11), at(5, 0, 100, BREEDTE=-8), at(6, 0, 100, BREEDTE=-8)])
    table(made, "AttWegverharding", [*where, "TYPE"], [at(1, 0, 60, TYPE=1), at(1, 60, 100, TYPE=2), at(4, 0, 100, TYPE=1), at(5, 0, 100, TYPE=-8), at(6, 0, 100, TYPE=2)])
    table(made, "AttRijstroken", [*where, "AANTAL", "RICHTING"], [at(1, 0, 100, AANTAL=2, RICHTING=3), at(4, 0, 100, AANTAL=3, RICHTING=1), at(5, 0, 100, AANTAL=-8, RICHTING=3), at(6, 0, 100, AANTAL=1, RICHTING=3)])
    table(made, "AttNationweg", ["WS_OIDN", "IDENT2"], [dict(WS_OIDN=4, IDENT2="A12")])
    table(made, "AttEuropweg", ["WS_OIDN", "EUNUMMER"], [dict(WS_OIDN=4, EUNUMMER="E19")])
    with zipfile.ZipFile(folder / "wegenregister.zip", "w") as z:
        for f in sorted(made.iterdir()): z.write(f, f"Wegenregister/Shapefile/{f.name}")
    return folder


def test_cut_where_a_value_changes(raw, tmp_path):
    cfg = provenance.config(ROOT / "pipelines/be_vlg_wegenregister.yaml")
    con = convert.connect(cfg)
    con.execute(f"create view raw as select 'BE-VLG' as area, * from ({convert.place(cfg['read'], cfg, 'BE-VLG', raw)})")
    out = tmp_path / "BE-VLG.parquet"
    attributes.write(con, cfg, "BE-VLG", "road_attributes", cfg["tables"]["road_attributes"], out, None)
    got = con.execute(f"select source_record_id, surface, carriageway_width_m, lanes, lanes_forward, road_ref, round(length_m), functional_class, extra->>'lanes_code', extra->>'entered', flags from read_parquet('{out}') order by 1").fetchall()
    assert got == [("1:0.0-40.0", "paved", 5, 2, None, None, 40, None, None, '2014-02-20', []), ("1:40.0-60.0", "paved", 7, 2, None, None, 20, None, None, '2014-02-20', []),
                   ("1:60.0-100.0", "gravel", 7, 2, None, None, 40, None, None, '2014-02-20', []), ("4:0.0-100.0", "paved", 11, None, 3, "A12", 100, "motorway", None, '2014-02-20', []),
                   ("6:0.0-100.0", "unpaved", None, None, None, None, 100, None, '1', '2014-02-20', [])]
    # Not there: a cycle path (2), a road being planned (3), and one of which nothing is known (5)
