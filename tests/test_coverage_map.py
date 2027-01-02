"""The plain test of place and direction behind the coverage map."""
import pathlib, sys
import pytest

np = pytest.importorskip("numpy"); pytest.importorskip("numba")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "coverage_map"))
import geo

LAT = 52.0
EAST, NORTH = 1 / (111320 * np.cos(np.radians(LAT))), 1 / 111195  # degrees in a metre


def line(*points):
    """Lines given in metres from one place."""
    return np.array([(5 + x * EAST, LAT + y * NORTH) for x, y in points])


def walk(c): return geo.walk(c, np.array([0, len(c)]), 50.0, 12.0)


def ask(road, ours, radii=(15.0, 25.0, 40.0), bits=1):
    X, Y, D, M, K, total = walk(road)
    P, b = geo.pieces(ours, np.array([0, len(ours)]), np.array([bits], np.uint16), 1000.0)
    return geo.near(X, Y, D, P, b, np.array(radii), 43)


def test_a_point_for_every_50_m_and_no_metre_lost():
    X, Y, D, M, K, total = walk(line((0, 0), (510, 0), (510, 500)))
    assert len(X) == 20 and abs(M.sum() - total[0]) < 0.01 and abs(total[0] - 1010) < 3


def test_distance():
    road = line((0, 0), (1000, 0))
    for away, answer in ((0, [1, 1, 1]), (20, [0, 1, 1]), (35, [0, 0, 1]), (60, [0, 0, 0])):
        assert (ask(road, line((-100, away), (1100, away))) == answer).all(), away
        assert (ask(road, line((1100, -away), (-100, -away))) == answer).all(), away  # drawn the other way round


def test_a_crossing_road_does_not_count():
    assert not ask(line((0, 0), (1000, 0)), line((475, -500), (475, 500))).any()


def test_a_small_turn_either_way():
    for deg in range(0, 180, 5):
        for off, answer in ((-4, True), (4, True), (-25, True), (25, True), (-40, False), (40, False)):
            a, b = np.radians(deg), np.radians(deg + off); road = line((-20 * np.cos(a), -20 * np.sin(a)), (20 * np.cos(a), 20 * np.sin(a)))
            assert ask(road, line((-90 * np.cos(b), -90 * np.sin(b)), (90 * np.cos(b), 90 * np.sin(b)))).all() == answer, (deg, off)


def test_a_long_straight_line_and_all_bits():
    a = ask(line((20000, 10), (20500, 10)), line((-30000, 0), (60000, 0)), bits=5)
    assert (a == 5).all()


def test_nothing_near():
    P = np.empty((0, 4), np.uint32); X, Y, D, *_ = walk(line((0, 0), (100, 0)))
    assert not geo.near(X, Y, D, P, np.empty(0, np.uint16), np.array([25.0]), 43).any()


def test_the_levels_add_up_and_the_tile_reads_back():
    pytest.importorskip("duckdb"); pytest.importorskip("shapely"); pytest.importorskip("pmtiles"); decode = pytest.importorskip("mapbox_vector_tile").decode
    import pyramid
    n = len(pyramid.FIELDS); x, y, v = np.array([100, 101, 103]), np.array([7, 7, 7]), np.arange(3 * n).reshape(3, n)
    X, Y, V = pyramid.add_up(x, y, v, 1)
    assert X.tolist() == [50, 51] and Y.tolist() == [3, 3] and (V.sum(axis=0) == v.sum(axis=0)).all()
    seen = decode(pyramid.layer(X & 127, Y & 127, V.astype(np.int64)), default_options={"y_coord_down": True})["squares"]
    assert [f["properties"].get("vm", 0) for f in seen["features"]] == V[:, pyramid.FIELDS.index("vm")].tolist()
    ring = seen["features"][0]["geometry"]["coordinates"][0]; assert sorted({tuple(p) for p in ring}) == [(50 * 32, 96), (50 * 32, 128), (51 * 32, 96), (51 * 32, 128)]


def test_a_border_is_what_two_polygons_share():
    shapely = pytest.importorskip("shapely"); pytest.importorskip("duckdb"); pytest.importorskip("pmtiles")
    import pyramid
    assert pyramid.shared(np.array([shapely.box(0, 0, 1, 1), shapely.box(1, 0, 2, 1)])).length == 1


def test_the_value_of_the_nearest_piece():
    X, Y, D, *_ = walk(line((0, 0), (1000, 0))); a = [line((-100, y), (1100, y)) for y in (20, -8, 30)] + [line((500, -300), (500, 300))]
    P = np.concatenate([geo.pieces(c, np.array([0, 2]), np.array([1], np.uint16), 1000.0)[0] for c in a[:3]]); value = np.repeat(np.array([50, 80, 30], np.uint8), len(P) // 3)
    ask = lambda r, p=P, v=value: (lambda i: np.where(i < 0, 0, v[i]))(geo.nearest(X, Y, D, p, v, np.full(len(X), r), 43))
    assert (ask(25.0) == 80).all() and (ask(5.0) == 0).all() and (ask(40.0, P[value != 80], value[value != 80]) == 50).all()
    cross = geo.pieces(a[3], np.array([0, 2]), np.array([1], np.uint16), 1000.0)[0]; assert not ask(40.0, cross, np.full(len(cross), 9, np.uint8)).any()


def test_which_limits_of_overture_count_where():
    pa = pytest.importorskip("pyarrow"); pytest.importorskip("shapely"); import overture_limits as O
    limit = lambda v, unit="km/h", between=None, changing=None, **when: {"max_speed": v and {"value": v, "unit": unit}, "is_max_speed_variable": changing, "when": when or None, "between": between}
    source = lambda name, between=None, prop="": {"property": prop, "dataset": name, "between": between}
    when = pa.struct([("during", pa.string()), ("heading", pa.string()), *[(k, pa.list_(pa.string())) for k in ("using", "recognized", "mode")], ("vehicle", pa.list_(pa.struct([("dimension", pa.string())])))])
    kind = pa.list_(pa.struct([("max_speed", pa.struct([("value", pa.int32()), ("unit", pa.string())])), ("is_max_speed_variable", pa.bool_()), ("when", when), ("between", pa.list_(pa.float64()))]))
    rows = [[limit(50, between=[0.0, 0.5]), limit(30, between=[0.5, 1.0], mode=["hgv"])], None, [limit(30, "mph"), limit(20, "mph", during="Mo-Fr"), limit(45, "mph", heading="backward")], [limit(None, changing=True)], [limit(40, heading="forward", between=[0.25, 1.0])]]
    t = pa.table({"speed_limits": pa.array(rows, kind), "sources": [[source("OpenStreetMap"), source("OpenStreetMap", prop="/routes")], [source("TomTom")], [source("OpenStreetMap", [0.0, 0.5]), source("TomTom", [0.5, 1.0])], [source("OpenStreetMap")], [source("Else")]]})
    ahead, back, origin = O.at_points(t, np.repeat(np.arange(5), 4), 20)
    assert ahead.reshape(5, 4).tolist() == [[50, 50, 0, 0], [0] * 4, [48] * 4, [255] * 4, [0, 40, 40, 40]] and back.reshape(5, 4).tolist() == [[50, 50, 0, 0], [0] * 4, [72] * 4, [255] * 4, [0] * 4]
    assert origin.reshape(5, 4).tolist() == [[1] * 4, [2] * 4, [1, 1, 2, 2], [1] * 4, [4] * 4]


def test_the_four_classes_and_the_filled_in_values():
    pytest.importorskip("duckdb"); pytest.importorskip("pyarrow"); import overture_compare as C
    u8 = lambda *v: np.array(v, np.uint8); ours, ahead, back, origin = u8(50, 50, 0, 0, 0, 0, 50), u8(50, 0, 80, 0, 80, 0, 30), u8(30, 0, 80, 0, 0, 0, 0), u8(1, 1, 1, 1, 1, 2, 2)
    got = {k: v.tolist() for k, v in zip(C.COLUMNS, C.classes(np.array([1, 0, 0, 1, 1, 0, 0], bool), ours, ahead, back, origin, np.array([0] * 7)).astype(int).T)}
    assert got == {"all": [1] * 7, "both": [1, 0, 0, 0, 0, 0, 0], "ours": [0, 1, 0, 0, 0, 0, 1], "theirs": [0, 0, 1, 0, 1, 0, 0], "filled_theirs": [0, 0, 0, 0, 1, 0, 0], "filled": [0, 0, 0, 1, 0, 0, 0], "unclear": [0, 0, 0, 0, 0, 0, 1], "one_way": [0, 0, 0, 0, 1, 0, 0], "differ": [1, 0, 0, 0, 0, 0, 0], "by_way": [0] * 7}
    assert C.compared(u8(50, 0, 255, 80, 80, 80, 60), u8(50, 40, 0, 45, 45, 45, 255), np.array([0, 0, 0, 0, 1, -1, 0])).tolist() == [50, 40, 0, 0, 80, 45, 60]


def test_which_way_a_road_was_drawn():
    pytest.importorskip("duckdb"); pytest.importorskip("pyarrow"); import overture_compare as C
    roads = [line((0, 0), (400, 0)), line((400, 0), (400, 220)), line((900, 900), (930, 900)), line((400, 300), (0, 300))]; off = np.r_[0, np.cumsum([len(r) for r in roads])]
    X, Y, D, M, K, _ = geo.walk(np.concatenate(roads), off, 50.0, 12.0); dm = np.rint(M * 10).astype(np.uint16); way = C.sense(X, Y, np.zeros(len(X), np.uint8), dm, np.arange(len(X)))
    assert (C.same_way(way, np.tile([1.0, 0.0], (len(X), 1))) == np.array([1, 0, 0, -1])[K]).all() and (C.same_way(way, np.tile([0.0, -1.0], (len(X), 1))) == np.array([0, 1, 0, 0])[K]).all()


def test_the_colors_follow_the_numbers():
    pytest.importorskip("duckdb"); pytest.importorskip("shapely"); pytest.importorskip("pmtiles"); import pyramid as P
    rows = [dict(a=1000), dict(a=1000, la=9), dict(a=1000, la=10), dict(a=1000, la=300, lx=5), dict(a=1000, la=600), dict(a=1000, lx=1), dict(a=1000, m=100, sm=100, sa=100)]
    w = P.codes(np.array([[r.get(f, 0) for f in P.FIELDS] for r in rows])); of = lambda i, l, main=0: int(w[i]) >> 6 * P.SHOWN.index(l) + 3 * main & 7
    assert [of(i, "l") for i in range(7)] == [1, 2, 3, 5, 6, 7, 1] and [of(i, "l", 1) for i in range(7)] == [0] * 6 + [1] and (of(6, "s"), of(6, "s", 1), of(6, "v")) == (4, 6, 1)


def test_a_road_with_several_attributes_counts_once():
    pytest.importorskip("pyarrow"); import match as M
    bits = lambda *b: sum(1 << i for i in b); hit = np.array([0, bits(0), bits(0, 1, 2, 6), bits(1, 7), bits(1, 8), bits(4), bits(10)], np.uint16)  # nothing, a limit, three kinds and a filled-in limit, only filled-in ones, one of each, only trucks, only a width
    got = M.with_any(hit); assert got.dtype == np.uint16 and M.BITS == M.ANY + 2 <= 16
    assert [(int(g) >> M.ANY & 1, int(g) >> M.ANY + 1 & 1) for g in got] == [(0, 0), (1, 0), (1, 0), (0, 1), (1, 0), (1, 0), (1, 0)]
    assert (got & (1 << M.ANY) - 1).tolist() == [0, bits(0), bits(0, 2, 6), bits(1, 7), bits(1, 8), bits(4), bits(10)]  # a filled-in value beside a real one of the same kind goes, as before


def test_tiles_of_colors_and_numbers_read_back():
    pytest.importorskip("duckdb"); pytest.importorskip("shapely"); pytest.importorskip("pmtiles"); import gzip, re, pyramid as P
    n = len(P.FIELDS); x, y = np.array([1000, 5, 1001, 31]), np.array([40, 0, 40, 33]); v = np.arange(4 * n).reshape(4, n) * 12345.0; tiles = {}
    P.colors(tiles, 3, x, y, v); P.numbers(tiles, 7, x, y, v); V = P.whole(v)
    assert sorted(tiles) == [(3 + P.COLORS_AT, 0, 0), (3 + P.COLORS_AT, 1, 0), (7 + P.NUMBERS_AT, 0, 0), (7 + P.NUMBERS_AT, 0, 1), (7 + P.NUMBERS_AT, 31, 1)]
    b = gzip.decompress(tiles[3 + P.COLORS_AT, 1, 0]); w = np.frombuffer(b[:4 * 512 * 512], "<u4").reshape(512, 512); assert (w[40, [488, 489]] == P.codes(V[[0, 2]])).all() and (w > 0).sum() == 2
    u = np.frombuffer(b[4 * 512 * 512:], np.uint8).reshape(512, 512); assert (u[40, [488, 489]] == P.codes(V[[0, 2]], [P.ANY])).all() and (u > 0).sum() == 2 and u.max() < 64  # any data, in bytes of its own
    b = gzip.decompress(tiles[7 + P.NUMBERS_AT, 31, 1]); assert np.flatnonzero(np.unpackbits(np.frombuffer(b[:128], np.uint8))).tolist() == [8 * 32 + 8, 8 * 32 + 9]
    got, i = [], 128
    while i < len(b):
        k = s = 0
        while b[i] > 127: k |= (b[i] & 127) << s; s += 7; i += 1
        got.append(k | b[i] << s); i += 1
    assert got == V[[0, 2]].T.ravel().tolist()
    page = (pathlib.Path(P.__file__).parent / "page/coverage-map.js").read_text(encoding="utf-8")
    assert re.search(r"const FINEST = (\d+), FINE = (\d+), SMALL = (\d+), COLORS_AT = (\d+), NUMBERS_AT = (\d+);", page).groups() == tuple(map(str, (P.FINEST, P.FINE, P.SMALL, P.COLORS_AT, P.NUMBERS_AT)))
    letters = lambda rx: re.findall(r'"(\w)"', re.search(rx, page)[1]); assert letters(r"FIELDS = \[(.*?)\]\.flatMap") == ["a", "m", *P.LETTER.values()] and letters(r"CODED = \[(.*?)\]") == P.SHOWN and 6 * len(P.SHOWN) + 2 == int(re.search(r"ANY = (\d+);", page)[1])
    assert P.LETTER["any"] == P.ANY == list(P.LETTER.values())[-1]  # an older module reads the numbers before it as ever


def test_the_places_of_squares():
    pytest.importorskip("duckdb"); pytest.importorskip("shapely"); pytest.importorskip("pmtiles"); import gzip, pyramid as P
    names = ["CA", "US", "US-MN"]; x, y = np.array([513, 514, 516, 513, 700]), np.array([7, 7, 7, 8, 8]); at = lambda i, *p: [(int(x[i]) << 20 | int(y[i])) << 10 | names.index(n) for n in p]
    own = np.unique(np.array(at(0, "CA") + at(1, "CA", "US", "US-MN") + at(2, "US", "US-MN") + at(4, "CA"))); tiles = {}; P.places(tiles, 3, x, y, own, names); assert list(tiles) == [(3 + P.COLORS_AT, 1 + 8, 0)]
    b = gzip.decompress(tiles[3 + P.COLORS_AT, 9, 0]); w = np.frombuffer(b[:2 * 512 * 512], "<u2").reshape(512, 512); lines = b[2 * 512 * 512:].decode().split("\n")
    assert [lines[w[j & 511, i & 511]] for i, j in zip(x, y)] == ["CA", "CA US US-MN", "US US-MN", "", "CA"] and lines[w[7, 3]] == "CA US US-MN"  # a square without a road repeats the one before it
    tiles = {}; P.colors(tiles, 5, x, y, np.ones((5, len(P.FIELDS)))); P.numbers(tiles, 2, x, y, np.ones((5, len(P.FIELDS)))); assert max(k[0] for k in tiles if k[1] < 32 and len(gzip.decompress(tiles[k])) == 5 * 512 * 512) < min(k[0] for k in tiles if len(gzip.decompress(tiles[k])) < 4 * 512 * 512)  # no two kinds at one address


def test_squares_that_a_border_runs_through():
    pytest.importorskip("duckdb"); pytest.importorskip("pyarrow"); shapely = pytest.importorskip("shapely"); pytest.importorskip("pmtiles"); import borders as B
    k = B.crossed(shapely.linestrings([[(-.1, 45.01), (.1, 45.01)]])); x, y = k >> 14, k & 16383
    assert len(set(y.tolist())) == 1 and x.tolist() == list(range(int((-.1 + 180) / 360 * 2**14), int((.1 + 180) / 360 * 2**14) + 1))


def test_road_attributes_real_and_filled_in(tmp_path, monkeypatch):
    duckdb = pytest.importorskip("duckdb"); pytest.importorskip("shapely")
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parent.parent / "coverage_map")); monkeypatch.delitem(sys.modules, "attributes", raising=False); import attributes as A  # rst/ has a module of this name too
    con = duckdb.connect()
    try: con.execute("load spatial")
    except duckdb.Error: pytest.skip("needs the spatial extension")
    f = tmp_path / "US-XX.parquet"
    con.execute(f"""copy (select 'US-XX' area, 1000.0 length_m, l lanes, o lanes_one_direction, null::smallint lanes_forward, s surface, null::double carriageway_width_m, w paved_width_m, flags, ST_GeomFromText('LINESTRING(0 0, 0.01 0)') geometry
        from (values (2, null, 'asphalt', 7.0, []::varchar[]), (2, null, 'other', null, ['lanes_one_value']), (2, 1, null, null, ['lanes_one_value']), (null, null, 'gravel', 7.0, ['surface_suspected_default', 'paved_width_one_value']), (2, null, 'asphalt', null, ['non_inventory_direction']), (null, null, null, null, [])) t(l, o, s, w, flags)) to '{f}'""")
    monkeypatch.setattr(A, "ledger", lambda: {(n, "x"): {"US": {"mixed", "default"}} for n in ("lanes", "surface", "width")})
    monkeypatch.setattr(A.lines, "files", lambda source, table: [str(f)]); assert A.rows(con, "x", "road_attributes", None)
    bit = lambda *names: sum(1 << A.ATTRIBUTES[n][k] for n, k in names); assert sorted(r[0] for r in con.execute("select bits from rows").fetchall()) == sorted([bit(("lanes", 0), ("surface", 0), ("width", 0)), bit(("lanes", 1)), bit(("lanes", 0)), bit(("surface", 1), ("width", 1))])


def test_modeled_volumes_in_a_file_with_counts_are_not_real_ones(tmp_path, monkeypatch):
    """Massachusetts: COVERAGE.md counts a part of the file, so the source is real as a whole, and the rows have to say it."""
    duckdb = pytest.importorskip("duckdb"); pytest.importorskip("shapely")
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parent.parent / "coverage_map")); monkeypatch.delitem(sys.modules, "attributes", raising=False); import attributes as A
    con = duckdb.connect()
    try: con.execute("load spatial")
    except duckdb.Error: pytest.skip("needs the spatial extension")
    f = tmp_path / "US-XX.parquet"
    con.execute(f"""copy (select 'US-XX' area, 1000.0 length_m, v aadt, basis, flags, ST_GeomFromText('LINESTRING(0 0, 0.01 0)') geometry
        from (values (5000, 'counted', []::varchar[]), (1154, 'estimated', ['estimate_without_count', 'few_distinct_values']), (900, 'estimated', ['estimate_from_count'])) t(v, basis, flags)) to '{f}' (format parquet)""")
    monkeypatch.setattr(A.lines, "files", lambda source, table: [str(f)]); assert A.rows(con, "x", "traffic", None)
    real, filled = (1 << b for b in A.ATTRIBUTES["volumes"]); assert sorted(b for b, in con.execute("select bits from rows").fetchall()) == sorted([real, filled, real])


def test_each_file_of_a_collection_is_judged_as_in_the_ledger(tmp_path, monkeypatch):
    """The World Bank's files stand under one source: Mauritania's three values on 12 roads count, Angola's assumed ones do not. Of Piedmont's model the ledger has only the next year."""
    duckdb = pytest.importorskip("duckdb"); pytest.importorskip("shapely")
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parent.parent / "coverage_map")); monkeypatch.delitem(sys.modules, "attributes", raising=False); import attributes as A
    con = duckdb.connect()
    try: con.execute("load spatial")
    except duckdb.Error: pytest.skip("needs the spatial extension")
    f = tmp_path / "XX.parquet"
    con.execute(f"""copy (select i || '_wb_aicd_roads' source_id, upper(i) area, 1000.0 length_m, 320 aadt, 'estimated' basis, flags, ST_GeomFromText('LINESTRING(0 0, 0.01 0)') geometry
        from (values ('mr', ['few_distinct_values']), ('ao', []::varchar[]), ('ke', [])) t(i, flags)) to '{f}' (format parquet)""")
    monkeypatch.setattr(A.lines, "files", lambda source, table: [str(f)]); assert A.rows(con, "africa_wb_aicd_roads", "traffic", None)
    real, filled = (1 << b for b in A.ATTRIBUTES["volumes"]); assert dict(con.execute("select area, bits from rows").fetchall()) == {"MR": real, "KE": real, "AO": filled}
    assert A.not_real("volumes", "it_piemonte_svr_2024", []) == "true"


def test_what_counts_as_real_follows_the_ledger(tmp_path, monkeypatch):
    """By source, area and kind: a source that the ledger has in an area only as filled in or a class does not count there; one that it does not have for a kind is not drawn; ways beside the road say nothing about it."""
    duckdb = pytest.importorskip("duckdb"); pytest.importorskip("shapely")
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parent.parent / "coverage_map")); monkeypatch.delitem(sys.modules, "attributes", raising=False); import attributes as A
    con = duckdb.connect()
    try: con.execute("load spatial")
    except duckdb.Error: pytest.skip("needs the spatial extension")
    def bits(table, columns, values, area="US-XX", source="x"):
        f = tmp_path / f"{area}.parquet"; con.execute(f"copy (select '{area}' area, 1000.0 length_m, *, ST_GeomFromText('LINESTRING(0 0, 0.01 0)') geometry from (values {values}) t({columns})) to '{f}'")
        monkeypatch.setattr(A.lines, "files", lambda source, table: [str(f)]); A.rows(con, source, table, None); return sorted(b for b, in con.execute("select bits from rows").fetchall())
    bit = lambda name, k: 1 << A.ATTRIBUTES[name][k]
    led = {("width", "x"): {"US-XX": {"class"}, "US-YY": {"mixed"}}, ("surface", "x"): {"US": {"track"}}, ("limits", "x"): {"US-XX": {"default"}, "US-YY": {"set"}}}; monkeypatch.setattr(A, "ledger", lambda: led)
    road = ("carriageway_width_m, surface, lanes, functional_class, flags, extra", "(7.0, 'asphalt', 2, 'local', []::varchar[], '{}'), (7.0, 'asphalt', 2, 'walking_and_cycling', [], '{}'), (null, null, null, 'local', [], '{\"width_class\": \"3.5 to 7 m\"}')")
    assert bits("road_attributes", *road) == [bit("width", 1)] * 2 and bits("road_attributes", *road, "US-YY") == [bit("width", 0), bit("width", 1)]  # no lanes, as the ledger has none; no surface, as it is on tracks only
    limit = ("speed_limit_kmh, speed_limit, speed_limit_unit, basis, flags, extra", "(50, 50, 'km/h', 'posted', []::varchar[], '{\"width_m\": \"6\", \"lanes\": \"2\"}'), (60, 60, 'km/h', 'posted', [], '{\"width_m\": \"7\"}')")
    assert bits("speed_limits", *limit) == [bit("limits", 1) | bit("width", 1)] * 2 and bits("speed_limits", *limit, "US-YY") == [bit("limits", 0) | bit("width", 0)] * 2
    assert A.classes("limits", "x", "US") == {"default", "set"} and A.classes("limits", "x", "US-ZZ") == {"default", "set"} and A.classes("lanes", "x", "US-XX") == set()  # a file for the whole country; a state without a line; not in the ledger


def test_the_ledger_and_the_map_agree_on_what_is_known(monkeypatch):
    """Finland's widths stand under one id with flags and under another without: only the first is drawn. The class of a width is no width (Piedmont)."""
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parent.parent / "coverage_map")); monkeypatch.delitem(sys.modules, "attributes", raising=False); pytest.importorskip("duckdb"); import attributes as A
    assert A.road_data("fi_digiroad_nopeusrajoitus", ["FI-01.parquet"], "width", "true", "false") == "0" != A.road_data("fi_digiroad_attributes", ["FI-01.parquet"], "width", "true", "false")
    assert "area in ('ZA')" in A.road_data("africa_wb_aicd_road_attributes", ["ZA.parquet", "KE.parquet"], "surface", "true", "false")
    assert A.classes("width", "it_piemonte_svr_2024", "IT-21") == {"class"} and A.road_data("cz_cuzk_zabaged_roads", ["CZ.parquet"], "surface", "true", "false") == "0"
    for theme, source in A.NOT_COUNTED: assert A.classes(theme, source, "") >= {"modelled"}, source  # it is there because the ledger tells two kinds of rows apart


def test_a_likely_general_limit_is_not_drawn_as_a_real_one(monkeypatch):
    """Sweden: 560,000 km have the value of a general limit and name no order. COVERAGE.md counts them as defaults, and so must the map."""
    import duckdb
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parent.parent / "map")); import lines
    kind = lambda basis, flags: duckdb.connect().execute(f"select {lines.kind('x')} from (select 'SE.parquet' filename, {flags!r}::varchar[] flags, {basis!r} basis)").fetchone()[0]
    assert kind("unknown", ["general_limit_likely"]) == 3 and kind("statutory_default", []) == 3
    assert {kind("posted", [f]) for f in ("source_error_likely", "outdated_likely", "publisher_doubts_value", "default_doubtful")} == {6}  # a release leaves them empty too
    assert kind("unknown", ["differs_from_general_limit"]) == 2 and kind("posted", []) == 1


def test_the_general_limit_of_a_state_counts_as_the_switch_has_it(monkeypatch):
    """The flag may_be_general_limit: never real in HPMS 2022, as in the ledger; in HPMS 2025 and 2024 real beside it, until LIVE says left_out."""
    import duckdb
    monkeypatch.syspath_prepend(str(pathlib.Path(__file__).resolve().parent.parent / "map")); import lines
    from rst import general_limits as G
    kinds = lambda: [duckdb.connect().execute(f"select {lines.kind(s)} from (select 'US-NC.parquet' filename, ['may_be_general_limit'] flags, 'unknown' basis)").fetchone()[0] for s in ("us_fhwa_hpms_2025", "us_fhwa_hpms_2024", "us_fhwa_hpms_2022", "us_sd_sioux_falls_streets")]
    for live, want in (("beside", [2, 2, 3, 3]), ("left_out", [3, 3, 3, 3])):
        G.counts.cache_clear(); monkeypatch.setattr(G, "LIVE", live); assert kinds() == want
    G.counts.cache_clear()


def test_the_lines_of_all_sources_in_one_file_sorted_by_place(tmp_path):
    """Cut into slices on the way, they are the same as sorted in one go, also where all lie in one square."""
    strokes = pytest.importorskip("strokes")
    rng, parts, all_ = np.random.default_rng(1), [], []
    for i, n in enumerate((900, 1, 400)):
        at = rng.integers(0, 6 if i else 1, (n, 2)) * 2**29 + rng.integers(0, 2**21, (n, 2)); xy = np.column_stack([at, at + 900]).astype(np.uint32); bits = rng.integers(0, 4096, n).astype(np.uint16)
        np.savez(tmp_path / f"{i}.npz", xy=xy, bits=bits); parts.append((tmp_path / f"{i}.npz", n)); all_.append((xy, bits))
    xy, bits = (np.concatenate(x) for x in zip(*all_)); key = strokes.key(xy); order = np.argsort(key, kind="stable")
    assert strokes.join(tmp_path, parts, 4) == 1301
    assert [np.array_equal(np.load(tmp_path / f"{n}.npy"), a[order]) for n, a in (("key", key), ("xy", xy), ("bits", bits))] == [True] * 3
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bits.npy", "key.npy", "xy.npy"]


def test_one_road_through_an_empty_country_is_little_and_a_small_island_is_not():
    pytest.importorskip("duckdb"); pytest.importorskip("shapely"); pytest.importorskip("pmtiles"); import outlines
    km, land = np.zeros((16, 16)), np.full((16, 16), 400.0)
    km[4] = 20; km[4, 8] = 60  # one road, and a village on it
    even, coarse = outlines.emptiness(km, land)
    assert (even[4, 1:15] == 3).all() and coarse.shape == (8, 8) and (coarse[2, 1:7] == 3).all()  # the village does not break the road up
    km[:] = 100; assert not outlines.emptiness(km, land)[0].any()
    km[:], land[:] = 0, 0; km[8, 8], land[8, 8] = 30, 40  # an island: little road, but little land too
    assert outlines.emptiness(km, land)[0][8, 8] == 0
