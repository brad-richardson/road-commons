"""Streets of Mexico's census of 2020: two sides of a street, one row. The real config, on a small town of our own."""
import csv, io, json, pathlib, zipfile

import pytest

from rst import convert, provenance

REPO = pathlib.Path(__file__).resolve().parent.parent
shapefile = pytest.importorskip("shapefile")
KEY = dict(ENT="06", MUN="001", LOC="0001", AGEB="0010", MZA="001")


def layer(z, name, fields, rows):
    part = {e: io.BytesIO() for e in ("shp", "shx", "dbf")}
    with shapefile.Writer(**part, shapeType=shapefile.POLYLINE, encoding="latin-1") as w:
        for f in fields: w.field(f, "N" if f in ("CVEFT", "TIPOSEN") else "C", 60)
        for values, line in rows: w.line([line]); w.record(*values)
    for e, b in part.items(): z.writestr(f"conjunto_de_datos/{name}.{e}", b.getvalue())


@pytest.fixture
def streets(tmp_path):
    """streets({segment: (kind of street, way, y of its line)}, [(front, segment, answer, other fields of the survey, y)]) -> {segment: row}. A line runs 100 m along y."""
    def run(axes, fronts):
        raw = tmp_path / "raw/MX-COL"; raw.mkdir(parents=True)
        at = lambda y: [(2300000, 700000 + y), (2300100, 700000 + y)]
        place = lambda town: ["06", "001", town]
        town = lambda s: s.split("/")[0] if "/" in s else "0001"
        seg = lambda s: s.split("/")[-1].zfill(5)
        with zipfile.ZipFile(raw / "mapa.zip", "w") as z:
            layer(z, "06e", ["CVE_ENT", "CVE_MUN", "CVE_LOC", "CVEVIAL", "CVESEG", "NOMVIAL", "TIPOVIAL", "TIPOSEN", "AMBITO"],
                  [([*place(town(s)), "00001", seg(s), "Niños Héroes", kind, way, "Urbana"], at(y)) for s, (kind, way, y) in axes.items()])
            layer(z, "06fm", ["CVE_ENT", "CVE_MUN", "CVE_LOC", "CVE_AGEB", "CVE_MZA", "CVEFT", "CVEVIAL", "CVESEG"],
                  [([*place(town(s)), "0010", "001", n, "00001", seg(s)], at(y)) for n, s, _, _, y in fronts])
        text = io.StringIO(); w = csv.DictWriter(text, [*KEY, "CVEFT", "NOMVIAL", "ESVIALIDAD", "CLASEVIA", "RECUCALLE", "RESTRICAUTO"]); w.writeheader()
        for n, s, answer, other, _ in fronts: w.writerow(KEY | dict(LOC=town(s), CVEFT=f"0{n}", NOMVIAL="Niños, Héroes", ESVIALIDAD=1, CLASEVIA=1, RECUCALLE=answer, RESTRICAUTO=3) | other)
        with zipfile.ZipFile(raw / "entorno.zip", "w") as z: z.writestr("TR_VIALIDAD_EU_06.csv", text.getvalue().encode("latin-1"))
        (raw / "state.json").write_text(json.dumps({"done": True, "source_modified": None, "files": {"mapa.zip": {}, "entorno.zip": {}}}))
        (tmp_path / "tmp").mkdir()
        convert.convert(provenance.config(REPO / "pipelines/mx_inegi_entorno_urbano_2020.yaml"), tmp_path / "raw", tmp_path / "out", ["MX-COL"], tmp_path / "tmp")
        r = convert.connect().execute(f"select source_record_id, surface, surface_original, list_contains(flags, 'surface_sides_disagree') as differ, extra->>'block_fronts' as fronts, road_name, direction, length_m from read_parquet('{tmp_path}/out/road_attributes/MX-COL.parquet')")
        names = [d[0] for d in r.description]
        return {v[0]: dict(zip(names, v)) for v in r.fetchall()}
    return run


def test_both_sides_make_one_row(streets):
    r = streets({"1": ("Calle", 2, 0), "2": ("Calle", 1, 100), "3": ("Calle", 2, 200), "4": ("Calle", 2, 300)},
                [(1, "1", 3, {}, 5), (2, "1", 3, {}, -5), (3, "2", 1, {}, 105), (4, "2", 2, {}, 95), (5, "3", 1, {}, 205), (6, "3", 3, {}, 195), (7, "4", 2, {}, 305)])
    got = {k[-1]: (v["surface"], v["surface_original"], v["differ"], v["fronts"], v["direction"]) for k, v in r.items()}
    assert got == {"1": ("unpaved", "3", False, "2", "both"), "2": ("paved", "1;2", True, "2", "unknown"), "3": (None, "1;3", True, "2", "both"), "4": ("paving_stones", "2", False, "1", "both")}
    assert {v["road_name"] for v in r.values()} == {"Niños Héroes"} and all(99 < v["length_m"] < 101 for v in r.values())


def test_what_has_no_say(streets):
    """A footway, a front that is no street, one without an answer, one whose key names an axis far away; and an axis for walking only."""
    r = streets({"1": ("Calle", 2, 0), "2": ("Andador", 2, 100), "3": ("Calle", 3, 200), "4": ("Calle", 2, 300)},
                [(1, "1", 1, {}, 5), (2, "1", 3, {"CLASEVIA": 2}, -5), (3, "1", 3, {"ESVIALIDAD": 2}, 5), (4, "1", 9, {}, 5), (5, "1", 3, {}, 60), (6, "2", 1, {}, 105), (7, "3", 1, {}, 205), (8, "4", 9, {}, 305)])
    assert {k: (v["surface_original"], v["fronts"]) for k, v in r.items()} == {"060010001-00001-00001": ("1", "1")}


def test_a_street_between_two_towns_is_one_street(streets):
    r = streets({"0002/7": ("Calle", 2, 0), "0001/1": ("Calle", 2, 0)}, [(1, "0002/7", 3, {}, 5), (2, "0001/1", 1, {}, -5)])
    assert {k: (v["surface_original"], v["fronts"]) for k, v in r.items()} == {"060010001-00001-00001": ("1;3", "2")}
