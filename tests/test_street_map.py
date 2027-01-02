"""The map of single roads: what a line says of a value, and which lines belong to a tapped road."""
import json, pathlib, shutil, subprocess, sys
import pytest

np = pytest.importorskip("numpy"); pytest.importorskip("numba"); pytest.importorskip("shapely"); pytest.importorskip("pyarrow")

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "street_map"))
import shapes  # noqa: E402

BASE = "select 'R1' as route_id, [{'ref': 'I-90'}] as routes, {'primary': 'MAIN  STREET '} as names, 2025 as year, 100.0 as length_m, 'interstate' as functional_class, null::varchar as direction, {'crosses': ''}::json as extra, {flags}::varchar[] as quality_flags, st_geomfromtext('LINESTRING({at} 42, {to} 42)') as geometry, "


def row(more, flags="[]", at=0, to=1): return BASE.replace("{flags}", flags).replace("{at}", str(at)).replace("{to}", str(to)) + more


def drawn(tmp_path, theme, *rows, source="x"):
    con = shapes.connect(); sql = " union all by name ".join(rows)
    made = shapes.write(con, sql, shapes.says(con, sql, source, theme, "US-MA"), theme, 7, tmp_path / "7.parquet")
    shapes.lay_out(con, {7: ([tmp_path / "7.parquet"], shapes.THEMES[theme], made["km"])}, tmp_path)
    return made, features(tmp_path / f"{shapes.THEMES[theme]}.geojsonl")


def features(file): return [json.loads(l) for l in file.read_text().splitlines()]


def limit(v="50", why="null", flags="[]", basis="posted", **k):
    return row(f"{v}::double as speed_limit, 'mph' as speed_limit_unit, {why}::varchar as not_in_overture_form, '{basis}' as basis, 'all' as applies_when, 'Always' as applies_text", flags, **k)


def test_a_limit_with_its_unit_name_and_road_number(tmp_path):
    made, (one,) = drawn(tmp_path, "speed_limits", limit())
    p = one["properties"]
    assert (p["s"], p["n"], p["r"], p["y"], p["c"], p["v"], p["u"]) == (7, "MAIN STREET", "I-90", 2025, 1, 50, "mph") and "v1" not in p and "x" not in p
    assert one["tippecanoe"]["minzoom"] == shapes.FROM_ZOOM[1] and made["drawn"] == 1


def test_a_filled_in_limit_says_so(tmp_path):
    _, (one,) = drawn(tmp_path, "speed_limits", limit(why="'suspected_default'", flags="['suspected_class_default']"))
    assert one["properties"]["v1"] == 1 and one["properties"]["w"] == "suspected_default"


def test_what_the_ledger_does_not_count_here_is_filled_in(tmp_path, monkeypatch):
    monkeypatch.setattr(shapes.A, "ledger", lambda: {("limits", "x"): {"US-MA": {"modelled"}, "US-NH": {"official"}}, ("surface", "x"): {"US": {"default"}}, ("volumes", "y"): {"US-MA": {"official"}}})
    _, (one,) = drawn(tmp_path, "speed_limits", limit())
    assert one["properties"]["v1"] == 1
    assert not shapes.gone("limits", "x", "US-NH") and shapes.gone("surface", "x", "US-MA") and not shapes.gone("limits", "not in it", "US-MA")
    assert not shapes.gone("volumes", "x", "US-MA", "y")


def test_not_built_or_a_ferry_is_not_drawn_and_a_road_without_a_value_is_drawn_bare(tmp_path):
    made, out = drawn(tmp_path, "speed_limits", limit("null"), limit(flags="['unbuilt']"), limit(flags="['ferry']"))
    assert made["rows"] == 3 and len(out) == 1 and "v" not in out[0]["properties"]


def test_only_neighbors_that_say_the_same_become_one_line(tmp_path):
    made, out = drawn(tmp_path, "speed_limits", limit(), limit(at=1, to=2), limit("30", at=2, to=3))
    assert made["joined"] == 2 and sorted(f["properties"]["v"] for f in out) == [30, 50]
    assert [f["geometry"]["coordinates"] for f in out if f["properties"]["v"] == 50] == [[[0, 42], [1, 42], [2, 42]]]


def test_traffic_that_was_given_to_a_group_of_roads(tmp_path):
    more = "1200 as aadt, 2024 as count_year, 'counted' as basis, null::double as aadt_single_unit, null::double as aadt_combination, null::double as heavy_share_pct"
    _, out = drawn(tmp_path, "traffic", row(more), row(more, "['given_to_group']", at=5, to=6))
    assert sorted((f["properties"]["v"], f["properties"].get("v1")) for f in out if "v1" in f["properties"]) == [(1200, 1)] and len(out) == 2


def test_width_as_the_agency_writes_it_and_lanes(tmp_path):
    _, (one,) = drawn(tmp_path, "road_attributes", row("2 as lane_count, 'asphalt' as surface, 6.7056 as carriageway_width_m, '22' as carriageway_width_original, 'ft' as carriageway_width_unit"))
    p = one["properties"]
    assert (p["l"], p["f"], p["w"], p["u"], p["h"]) == (2, "asphalt", 22, "ft", "carriageway") and "l1" not in p


def test_without_the_folder_of_the_edition_it_stops(monkeypatch):
    monkeypatch.delenv("RST_DATA", raising=False)
    with pytest.raises(SystemExit): shapes.main("US-MA")


# ---- once.py: lines of two tables on one road
def together(tmp_path, *tables):
    """tables: (theme, km, rows). What the files for tippecanoe hold then: {layer: features}."""
    con, given = shapes.connect(), {}
    for n, (theme, km, *rows) in enumerate(tables):
        sql = " union all by name ".join(rows); shapes.write(con, sql, shapes.says(con, sql, "x", theme, "US-MA"), theme, n, tmp_path / f"{n}.parquet"); given[n] = ([tmp_path / f"{n}.parquet"], shapes.THEMES[theme], km)
    shapes.lay_out(con, given, tmp_path)
    return {f.stem: features(f) for f in tmp_path.glob("*.geojsonl") if f.stat().st_size}


def at(north, west=0.0, east=0.01, **k):
    """A limit on a road that runs east, some meters north of latitude 42."""
    return limit(**k).replace("LINESTRING(0 42, 1 42)", f"LINESTRING({west} {42 + north / 111195:.8f}, {east} {42 + north / 111195:.8f})")


def z(features_): return sorted((f["properties"]["s"], f["properties"].get("z", ""), round(f["geometry"]["coordinates"][-1][0] - f["geometry"]["coordinates"][0][0], 4)) for f in features_)


def test_of_two_agencies_on_one_road_the_longer_table_is_drawn_and_both_stay(tmp_path):
    out = together(tmp_path, ("speed_limits", 100, at(0)), ("speed_limits", 900, at(6, v="30")))["limit"]
    assert z(out) == [(0, "lvtsnwum", 0.01), (1, "", 0.01)] and sorted(f["properties"]["v"] for f in out) == [30, 50]


def test_the_line_with_a_value_is_drawn_for_its_kind_whatever_the_length(tmp_path):
    out = z(together(tmp_path, ("speed_limits", 100, at(0)), ("speed_limits", 900, at(6, v="null")))["limit"])
    assert out == [(0, "vtsnwm", 0.01), (1, "lu", 0.01)]


def test_a_street_farther_off_and_one_that_crosses_are_drawn(tmp_path):
    crossing = at(0).replace("LINESTRING(0.0 42.00000000, 0.01 42.00000000)", "LINESTRING(0.005 41.995, 0.005 42.005)"); assert "41.995" in crossing
    assert all(not x[1] for x in z(together(tmp_path, ("speed_limits", 100, at(0)), ("speed_limits", 900, at(25)))["limit"]))
    assert all(not x[1] for x in z(together(tmp_path, ("speed_limits", 100, crossing), ("speed_limits", 900, at(0)))["limit"]))


def test_a_line_is_cut_where_the_other_one_ends(tmp_path):
    out = z(together(tmp_path, ("speed_limits", 100, at(0)), ("speed_limits", 900, at(5, east=0.004)))["limit"])
    assert [x[:2] for x in out] == [(0, ""), (0, "lvtsnwum"), (1, "")] and abs(out[0][2] + out[1][2] - 0.01) < 1e-4 and abs(out[1][2] - 0.004) < 0.0004


def test_a_share_alike_source_stops_the_map(tmp_path, monkeypatch):
    import join
    rec = lambda i, spdx, says: {"id": i, "license": {"spdx": spdx, "share_alike": says}}
    monkeypatch.setattr(shapes, "configs", lambda: [(None, None, [rec("a", "CC-BY-4.0", "no"), rec("b", "ODbL-1.0", "yes"), rec("c", "CC-BY-SA-4.0", "no")])])
    monkeypatch.setattr(shapes, "numbers", lambda: {(i, "traffic"): n for n, i in enumerate("abc")})
    def lines(*ids): (tmp_path / "lines/XX").mkdir(parents=True, exist_ok=True); (tmp_path / "lines/XX/sources.json").write_text(json.dumps([{"number": "abc".index(i), "id": i, "theme": "traffic", "drawn": n} for i, n in ids]))
    lines(("a", 1), ("b", 0)); assert join.drawn(tmp_path, ["XX"])[0] == {("a", "traffic")}  # b has nothing to draw
    lines(("a", 1), ("b", 2), ("c", 2))  # c: the list of licenses knows better than the record
    with pytest.raises(SystemExit, match="share-alike sources do not go on the map: b, c"): join.drawn(tmp_path, ["XX"])


def test_when_a_road_without_a_class_shows(tmp_path):
    bare = lambda **k: limit(**k).replace("'interstate' as functional_class, ", ""); numbered, plain = drawn(tmp_path, "speed_limits", bare())[1][0], drawn(tmp_path, "speed_limits", bare().replace("[{'ref': 'I-90'}]", "[]::struct(ref varchar)[]"))[1][0]
    assert (numbered["properties"]["c"], plain["properties"]["c"]) == (3, 5) and shapes.place_of("FR-ARA") == "FR" and shapes.place_of("US-MA") == "US-MA"


def test_the_agencies_own_words_say_which_roads_show_from_afar(tmp_path):
    of = lambda source, word, theme="speed_limits", more=None: drawn(tmp_path, theme, (more or limit()).replace("'interstate' as functional_class", f"'{word}' as functional_class, 'M' as functional_class_original"), source=source)[1][0]
    c = lambda *a, **k: of(*a, **k)["properties"]["c"]
    assert [c("fr_ign_bdtopo_attributes", f"importance_{i}") for i in range(1, 7)] == [1, 2, 3, 4, 5, 5] and c("x", "importance_1") == 5  # only in the table that the row names
    assert of("de_by_basis_dlm", "autobahn")["tippecanoe"]["minzoom"] == 7 and (c("de_by_basis_dlm", "bundesstrasse"), c("de_by_basis_dlm", "motorway")) == (2, 1) and c("us_city", "autobahn") == 5
    assert c("uk_nh_pams_network_lanes", "") == 1  # by the agency's own word
    pl = lambda ref: c("pl_mkis_noise_major_roads_2020", "", more=limit().replace("I-90", ref)); assert [pl(r) for r in ("A4", "S8e", "DK 7", "94", "DW 713", "713")] == [1, 1, 2, 2, 3, 3]
    assert "importance" not in json.dumps(of("fr_ign_bdtopo_attributes", "importance_1"))  # the word itself is not told


def test_the_list_of_classes_names_tables_that_exist():
    import fnmatch
    names = {f.stem for f in (ROOT / "pipelines").glob("*.yaml")}
    for r in shapes.classes(): assert r["kind"] in "12345" and r["says"] and fnmatch.filter(names, r["source"]), r
    assert not any(fnmatch.fnmatch(n, r["source"]) for n in names if n.startswith("us_") for r in shapes.classes())  # the words of CLASS are theirs


def waters_of(tmp_path, monkeypatch, ocean, *others, road=1):
    """{zoom: (sea, shore)} of one cell from 0 to 2 degrees. ocean: a box; others: (subtype, box); road: km for each km2."""
    monkeypatch.setenv("COVERAGE_MAP", str(tmp_path)); monkeypatch.setenv("STREET_MAP", str(tmp_path)); import ground, shapely; monkeypatch.setattr(ground, "SRC", tmp_path); monkeypatch.setattr(ground, "roads", lambda: np.full((1024, 1024), road)); con = ground.connect(1); (tmp_path / "waters").mkdir()
    row_ = lambda sub, b: f"select '{sub}' as subtype, 1::float as km2, ST_GeomFromText(ST_AsText(ST_MakeEnvelope({b[0]}, {b[1]}, {b[2]}, {b[3]}))) as geometry, {{'xmin': {b[0]}::double, 'ymin': {b[1]}::double, 'xmax': {b[2]}::double, 'ymax': {b[3]}::double}} as bbox"
    con.execute(f"copy ({row_('ocean', ocean)}) to '{tmp_path}/ocean.parquet' (format parquet)"); con.execute(f"copy ({' union all '.join(row_(*o) for o in others)}) to '{tmp_path}/waters/00.parquet' (format parquet)")
    files = ground.row((0, 0, 2, 0, 2, tmp_path)); read = lambda f: [shapely.from_geojson(json.dumps(json.loads(l)["geometry"])) for l in f.read_text().splitlines()]
    return ground.SEEN, {z: (shapely.union_all(read(files["sea", z]) + (own := read(files["lakes", z]))), shapely.union_all(read(files["coast", z]) + [shapely.boundary(g) for g in own])) for z in ground.SEEN}, shapely.Point


def test_a_harbor_is_one_water_with_the_ocean(tmp_path, monkeypatch):
    _, got, at = waters_of(tmp_path, monkeypatch, (0.5, 0.2, 0.9, 0.8), ("water", (0.3, 0.4, 0.5, 0.5)), ("lake", (1.99, 1, 2.01, 1.1)))
    for sea, coast in got.values():
        assert sea.contains(at(0.4, 0.45)) and sea.contains(at(0.7, 0.5)) and coast.distance(at(0.5, 0.45)) > 0.04 and coast.distance(at(0.3, 0.45)) < 1e-4  # no line across the mouth of the harbor
        assert coast.distance(at(1.99, 1.05)) < 1e-4 and coast.distance(at(2, 1.05)) > 0.009  # nor where a cell ends within a lake


def test_rivers_show_by_their_width_and_lakes_by_their_size(tmp_path, monkeypatch):
    m = 1 / 111195  # degrees of a meter
    seen, got, at = waters_of(tmp_path, monkeypatch, (1.5, 1.5, 1.9, 1.9), ("river", (0.1, 0.1, 0.13, 0.1 + 120 * m)), ("river", (0.13, 0.1, 0.132, 0.1 + 120 * m)), ("river", (0.132, 0.1, 0.17, 0.1 + 70 * m)), ("river", (0.1, 0.3, 0.2, 0.3 + 10 * m)), ("river", (0.1, 0.7, 0.2, 0.7 + 70 * m)), ("lake", (0.5, 0.5, 0.5 + 1500 * m, 0.5 + 1500 * m)))
    for z, (least, narrow) in seen.items():
        sea, coast = got[z]; assert sea.contains(at(0.11, 0.1 + 60 * m)) == sea.contains(at(0.131, 0.1 + 60 * m)) == (narrow < 120), z  # a short piece shows with the long one beside it
        assert sea.contains(at(0.15, 0.1 + 35 * m)) == (narrow < 120) and sea.contains(at(0.15, 0.7 + 35 * m)) == (narrow < 70)  # and a narrower one only beside it
        assert sea.contains(at(0.501, 0.501)) == (least < 2.2) and not sea.contains(at(0.15, 0.3 + 5 * m))
        if narrow < 120: assert coast.distance(at(0.13, 0.1 + 60 * m)) > 50 * m  # and no line between them


def test_islands_do_not_make_a_river_narrower():
    import ground, shapely
    m = 1 / 111200; river = shapely.box(0, 0, 5000 * m, 200 * m); piers = [shapely.box(x * m, 50 * m, (x + 100) * m, 90 * m) for x in range(100, 4900, 300)]; (a, b), wide = ground.across(np.array([river, shapely.difference(river, shapely.union_all(piers))], object), np.zeros(2))
    assert abs(a - 1) < 0.01 and abs(b - 0.936) < 0.01 and abs(wide[0] - 200) < 1 and 180 < wide[1] < 200
    assert abs(ground.across(np.array([river], object), np.array([60.0]))[1][0] - 200) < 1  # lengths along the river are halved there, its width from south to north is not


def test_in_nearly_empty_country_only_large_waters_show(tmp_path, monkeypatch):
    _, got, at = waters_of(tmp_path, monkeypatch, (1.5, 1.5, 1.9, 1.9), ("river", (0.1, 0.1, 0.13, 0.101)), ("lake", (0.5, 0.5, 0.513, 0.513)), ("lake", (0.7, 0.5, 0.75, 0.55)), road=0.01)
    assert not any(sea.contains(at(0.506, 0.506)) or sea.contains(at(0.11, 0.1005)) for sea, _ in got.values()) and all(sea.contains(at(0.72, 0.52)) for sea, _ in got.values())  # 2 km2, 110 m across, 31 km2


def test_how_much_road_is_around_a_place(tmp_path, monkeypatch):
    monkeypatch.setenv("COVERAGE_MAP", str(tmp_path)); monkeypatch.setenv("STREET_MAP", str(tmp_path)); import ground; monkeypatch.setattr(ground, "SRC", tmp_path / "overture_outlines"); (tmp_path / "tiles14/world").mkdir(parents=True)
    ground.connect(1).execute(f"copy (select 8200 as x, 8190 as y, 5000000 as dm) to '{tmp_path}/tiles14/world/0.parquet' (format parquet)"); ground.roads.cache_clear()  # 500 km in the square of zoom 10 at 0.18 east, 0.18 north
    try: assert ground.lonely(np.array([0.1, 0.4, 0.8, 0.1]), np.array([0.1, 0.1, 0.1, -40])).tolist() == [False, True, True, True] and 0.03 < ground.roads()[513, 511] < 0.05  # 0.33 km for each km2 there, 0.036 beside it
    finally: ground.roads.cache_clear()


def test_what_is_kept_of_overtures_waters(monkeypatch):
    pa = pytest.importorskip("pyarrow"); import waters
    box = lambda side: {"xmin": 0.0, "ymin": 0.0, "xmax": side, "ymax": side}; rows = [("lake", "lake", None, 0.01), ("lake", "lake", True, 0.01), ("lake", "lake", False, 1e-5), ("human_made", "swimming_pool", None, 0.01), ("physical", "bay", None, 1.0), ("river", "river", None, 0.01), ("river", None, None, 0.01)]
    t = pa.table({"subtype": [r[0] for r in rows], "class": [r[1] for r in rows], "is_intermittent": pa.array([r[2] for r in rows], pa.bool_()), "bbox": [box(r[3]) for r in rows]}); assert waters.wanted(t)[0].tolist() == [True, False, False, False, False, True, False]


# ---- streets.js: a road runs north, x meters east of the tap
def found(all_, reach=10):
    if not shutil.which("node"): pytest.skip("needs node")
    code = f"import {{ belong }} from {json.dumps((ROOT / 'coverage_map/page/streets.js').as_uri())}; const b = belong({json.dumps(all_)}, {reach}); console.log(JSON.stringify(b && b.found.map((f) => f.says.v)));"
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", code], check=True, capture_output=True, text=True).stdout)


def road(x, agency, v, layer="limit", path=None, **says):
    return {"layer": layer, "from": agency, "says": {"v": v, "c": 4, **says}, "paths": [path or [[x, -200], [x, 200]]]}


def test_all_agencies_on_the_road_and_what_differs_stays():
    assert found([road(0, "A", 25), road(1, "B", 35)]) == [25, 35]
    assert found([road(12, "A", 25), road(12, "B", 35)]) is None  # the finger covers no road


def test_another_agencys_line_a_little_off_belongs():
    assert found([road(0, "A", 25), road(15, "B", 35)]) == [25, 35]
    assert found([road(0, "A", 25), road(30, "B", 35)]) == [25]
    assert found([road(0, "A", 25, c=1), road(30, "B", 35)]) == [25, 35]  # motorways are wide


def test_a_crossing_road_does_not_belong():
    assert found([road(0, "A", 25), road(0, "B", 35, path=[[-200, 5], [200, 5]])]) == [25]


def test_the_line_of_the_street_beside_is_not_taken():
    assert found([road(0, "A", 25), road(18, "A", 30), road(18, "B", 35)]) == [25]


def test_traffic_of_a_ramp_is_not_that_of_the_motorway_and_the_other_way_round():
    main_, ramp = {"c": 1, "r": "I-95"}, {"c": 1}
    all_ = [road(0, "M", 55, **main_, d="forward"), road(0, "F", None, "road", **main_), road(-8, "F", 21180, "volume", **ramp), road(-8, "M", 1, "road", **ramp), road(19, "F", 171952, "volume", **main_), road(19, "M", 60, **main_, d="forward")]
    assert [v for v in found(all_, 4) if v] == [55, 171952]  # the count of both carriageways lies on the other one; its own limit there stays there
    beside = [{**x, "paths": [[[a + 8, b] for a, b in p] for p in x["paths"]]} for x in all_]
    assert found(beside, 4) == [21180, 1]


def test_both_directions_of_one_agency_and_only_the_stretch_that_goes_on():
    assert found([road(0, "A", 25, d="forward"), road(0, "A", 35, d="backward")]) == [25, 35]
    assert found([road(0, "A", 25, path=[[0, -200], [0, -1]]), road(0, "A", 35, path=[[0, -1], [0, 200]])]) == [35]


def test_a_count_at_a_bridge():
    spot = {"layer": "volume", "from": "B", "says": {"v": 900}, "spot": [9, 3]}
    assert found([road(0, "A", 25), spot]) == [25, 900] and found([{**spot, "spot": [40, 0]}]) is None


# ---- tiles of all places in a few files
def tile(*roads):
    encode = pytest.importorskip("mapbox_vector_tile").encode
    return encode([{"name": layer, "features": [{"geometry": f"LINESTRING({x} 0, {x} 100)", "properties": says} for x, says in fs]} for layer, fs in roads])


def test_numbers_of_sources_never_change(tmp_path, monkeypatch):
    """The tiles of a place are kept from release to release. With numbers made anew from each list, 122 kept places would have named the wrong agency on 2026-12-28."""
    import join
    (tmp_path / "n.csv").write_text("number,id,theme\n0,b,traffic\n1,gone,traffic\n"); monkeypatch.setattr(shapes, "NUMBERS", tmp_path / "n.csv"); ask = shapes.numbers.__wrapped__
    monkeypatch.setattr(shapes, "taken", lambda: {("b", "traffic")}); assert ask() == {("b", "traffic"): 0, ("gone", "traffic"): 1}  # a source that left keeps its number
    monkeypatch.setattr(shapes, "taken", lambda: {("b", "traffic"), ("a", "traffic")})
    with pytest.raises(SystemExit, match="at its end, never in between:\n2,a,traffic"): ask()
    (tmp_path / "n.csv").write_text("number,id,theme\n0,b,traffic\n2,a,traffic\n")
    with pytest.raises(SystemExit, match="do not run from 0 on"): ask()
    (tmp_path / "lines/XX").mkdir(parents=True); (tmp_path / "lines/XX/sources.json").write_text(json.dumps([{"number": 7, "id": "b", "theme": "traffic", "drawn": 1}])); monkeypatch.setattr(shapes, "numbers", lambda: {("b", "traffic"): 0})
    with pytest.raises(SystemExit, match="wrong agency; make them again: XX"): join.drawn(tmp_path, ["XX"])


def test_a_tile_of_two_places_has_the_roads_of_both():
    pytest.importorskip("pmtiles"); import join, mapbox_vector_tile
    a, b = tile(("limit", [(1, {"s": 1, "v": 50}), (2, {"s": 1, "v": 30, "n": "A"})])), tile(("limit", [(3, {"v": 50, "s": 2, "n": "B"})]), ("road", [(4, {"s": 2, "l": 2.5})]))
    got = mapbox_vector_tile.decode(join.joined([a, b])); says = lambda l: [(f["geometry"]["coordinates"][0][0], f["properties"]) for f in got[l]["features"]]
    assert says("limit") == [(1, {"s": 1, "v": 50}), (2, {"s": 1, "v": 30, "n": "A"}), (3, {"v": 50, "s": 2, "n": "B"})] and says("road") == [(4, {"s": 2, "l": 2.5})] and got["limit"]["extent"] == 4096


def shelved(tmp_path, *places, largest=None):
    """Files of join.py for places, each a {(z, x, y): tile}, and what they hold."""
    join = pytest.importorskip("pmtiles") and __import__("join"); import gzip; from pmtiles.writer import Writer; from pmtiles.reader import MmapSource, all_tiles
    for i, p in enumerate(places):
        with open(tmp_path / f"{i}.pmtiles", "wb") as f:
            w = Writer(f); [w.write_tile(n, gzip.compress(d)) for n, d in sorted((join.zxy_to_tileid(*at), d) for at, d in p.items())]
            w.finalize({"tile_type": join.TileType.MVT, "tile_compression": join.Compression.GZIP, "min_zoom": 7, "max_zoom": 14, "min_lon_e7": 0, "min_lat_e7": 0, "max_lon_e7": 10, "max_lat_e7": 10, "center_zoom": 7, "center_lon_e7": 0, "center_lat_e7": 0}, {})
    told = join.write([tmp_path / f"{i}.pmtiles" for i in range(len(places))], tmp_path, "roads", largest); return told, [dict(all_tiles(MmapSource(open(tmp_path / f["name"], "rb")))) for f in told]


def test_files_are_cut_at_squares_of_zoom_7_and_the_browser_asks_the_right_one(tmp_path):
    a = {(z, x << z - 7, 45 << z - 7): tile(("road", [(x, {"s": z})])) for x in (60, 61, 90) for z in (7, 9, 14)}; b = {(9, 61 << 2, 45 << 2): tile(("road", [(9, {"s": 99})]))}
    told, held = shelved(tmp_path, a, b, largest=1); assert len(told) == 3 and told[0]["from"] == 0 and sorted(at for h in held for at in h) == sorted(a)  # each tile once, each square of zoom 7 whole
    assert all(len({(x >> z - 7, y >> z - 7) for z, x, y in h}) == 1 for h in held)
    if not shutil.which("node"): pytest.skip("needs node")
    page = ROOT / "coverage_map/page/streets.js"; lib = ROOT / "website/public/coverage/lib/pmtiles.js"; at = [(*k, i) for i, h in enumerate(held) for k in h]
    code = f'''import {{ readFileSync }} from "node:fs"; import {{ createRequire }} from "node:module"; import vm from "node:vm"; vm.runInThisContext(readFileSync({json.dumps(str(lib))}, "utf8") + ";globalThis.pmtiles = pmtiles;");
      const {{ shelf }} = await import({json.dumps(page.as_uri())}); const files = {json.dumps(told)}; let opened = 0; const get = shelf(files, 7, (f) => (opened++, {{ getZxy: () => files.indexOf(f) }}));
      console.log(JSON.stringify([{json.dumps(at)}.every(([z, x, y, i]) => get(z, x, y) === i), opened]));'''
    assert json.loads(subprocess.run(["node", "--input-type=module", "-e", code], check=True, capture_output=True, text=True).stdout) == [True, 3]


def test_the_release_takes_only_whole_files_for_the_whole_world(tmp_path):
    sys.path.insert(0, str(ROOT / "website")); pytest.importorskip("yaml"); pytest.importorskip("pmtiles"); map_files = pytest.importorskip("map_files"); import hashlib
    from pmtiles.writer import Writer; from pmtiles.tile import Compression, TileType
    def one(name, body, **notes):
        with open(tmp_path / name, "wb") as f:
            w = Writer(f); w.write_tile(0, body); w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, **{k: 0 for k in ("min_zoom", "max_zoom", "min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7", "center_zoom", "center_lon_e7", "center_lat_e7")}}, notes)
        b = (tmp_path / name).read_bytes(); return {"name": name, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
    told = {"files": [one("roads-1.pmtiles", b"one")], "ground": {"files": [one("ground-3.pmtiles", b"three")], "box": [-180, -85, 180, 85]}, "every": True, "sources": [{"id": "a"}, None, {"id": "b"}]}
    write = lambda **k: (tmp_path / "streets.json").write_text(json.dumps(told | k)); write(); got = map_files.streets_in(tmp_path)
    assert [f["name"] for f in got["files"]] == ["roads-1.pmtiles", "ground-3.pmtiles"] and got["sources"] == ["a", "b"] and got["name"] == f"streets-{got['sha256'][:12]}.json"
    write(every=False); assert map_files.streets_in(tmp_path, part=True)
    with pytest.raises(SystemExit, match="only a part of the world"): map_files.streets_in(tmp_path)
    write(files=[one("roads-1.pmtiles", b"one", generator_options="tippecanoe -o /somewhere/x.pmtiles")])  # the command names folders of this computer
    with pytest.raises(SystemExit, match="folders of this computer: roads-1"): map_files.streets_in(tmp_path)
    one("roads-1.pmtiles", b"one"); write(); assert map_files.streets_in(tmp_path)
    b = bytearray((tmp_path / "roads-1.pmtiles").read_bytes()); b[-1] ^= 1; (tmp_path / "roads-1.pmtiles").write_bytes(b)
    with pytest.raises(SystemExit, match="roads-1"): map_files.streets_in(tmp_path)


def test_a_table_without_shapes_is_named_and_left_out(tmp_path, monkeypatch):
    monkeypatch.setenv("STREET_MAP", str(tmp_path)); monkeypatch.setenv("RST_DATA", str(tmp_path)); (record := next(iter(shapes.numbers())))
    (tmp_path / "out/x/traffic").mkdir(parents=True); (tmp_path / "out/x/traffic/HR.parquet").write_bytes(b""); (tmp_path / "list.csv").write_text("source,take,reason\nx,yes,\n"); monkeypatch.setattr(shapes, "LIST", tmp_path / "list.csv")
    monkeypatch.setattr(shapes, "tables", lambda *a: [("x", {"id": record[0]}, record[1], "(select 1 as year union all select 2)")])
    shapes.main("HR"); (one,) = json.loads((tmp_path / "lines/HR/sources.json").read_text()); assert (one["rows"], one["drawn"], one["no_shapes"]) == (2, 0, True) and not [*(tmp_path / "lines/HR").glob("*.geojsonl")]


def test_the_tables_of_a_place_follow_the_rules_of_the_release(tmp_path, monkeypatch):
    con, folder = shapes.connect(), tmp_path / "out"
    for i in ("mine", "theirs", "alike"):
        (folder / i / "traffic").mkdir(parents=True); con.execute(f"copy (select '{i}' as source_id, unnest([1, 2]) as n) to '{folder / i / 'traffic/HR.parquet'}'")
    said = lambda i, **k: {"id": i, "license": {"redistribute": "share_alike" if i == "alike" else "yes"}} | k
    all_ = [said("mine", superseded_by=[{"id": "theirs", "keep": "n = 2", "why": "x"}, {"id": "alike", "keep": "false", "why": "x"}]), said("theirs"), said("alike")]
    monkeypatch.setattr(shapes, "configs", lambda: [({"id": r["id"], "areas": ["HR"], "tables": ["traffic"]}, lambda area, r=r: r, [r]) for r in all_])
    monkeypatch.setattr(shapes.release.overture_form, "select", lambda con, src, *a: src)
    rows = {i: sorted(n for n, in con.execute(f"select n from {sql}").fetchall()) for i, _, _, sql in shapes.tables(con, "HR", tmp_path, dict.fromkeys(("mine", "theirs", "alike")), tmp_path)}
    assert rows == {"mine": [2], "theirs": [1, 2]}  # share-alike stays out, and its rule does not count then


def test_squares_only_go_everywhere_when_no_place_is_missing(tmp_path, monkeypatch):
    pytest.importorskip("pmtiles"); import join
    monkeypatch.setenv("RST_DATA", str(tmp_path)); monkeypatch.setattr(join.every, "places_of", lambda data: {"NL": 9, "US-RI": 2})
    for n in ("NL.json", "NL.open.pmtiles", "US-RI.open.pmtiles"): (tmp_path / n).write_text("{}")
    assert join.asked_or_all((), tmp_path) == (["NL"], ["US-RI"])  # a file without a note may be half written
    (tmp_path / "US-RI.json").write_text("{}"); assert join.asked_or_all((), tmp_path) == (["NL", "US-RI"], []); assert join.asked_or_all(("NL",), tmp_path) == (["NL"], [])


def test_pieces_that_say_the_same_become_one_line_and_nothing_is_lost():
    encode, decode = pytest.importorskip("mapbox_vector_tile").encode, __import__("mapbox_vector_tile").decode; pytest.importorskip("pmtiles"); import collections, lighter, random
    line = lambda c, **p: {"geometry": {"type": "LineString", "coordinates": c}, "properties": p}; up = {"default_options": {"y_coord_down": True}}
    make = lambda *f: encode([{"name": "limit", "features": list(f)}], default_options={"y_coord_down": True}); of = lambda t: [(f["geometry"]["coordinates"], f["properties"]) for f in decode(t, **up)["limit"]["features"]]
    run = lambda *f, much=0: of(lighter.lighter(make(*f), much)[0])
    assert run(line([[0, 0], [9, 0]], v=50), line([[9, 0], [20, 5]], v=50)) == [([[0, 0], [9, 0], [20, 5]], {"v": 50})]
    assert run(line([[9, 0], [20, 5]], v=50), line([[0, 0], [9, 0]], v=50)) == [([[0, 0], [9, 0], [20, 5]], {"v": 50})]  # in whatever order
    assert len(run(line([[0, 0], [9, 0]], v=50), line([[9, 0], [20, 5]], v=30))) == 2  # another value
    assert len(run(line([[0, 0], [9, 0]], v=50), line([[20, 5], [9, 0]], v=50))) == 2  # the other direction
    assert len(run(line([[0, 0], [9, 0]], v=50), line([[9, 0], [20, 5]], v=50), line([[9, 0], [20, -5]], v=50))) == 3  # a fork
    ring = [line([[0, 0], [9, 0]], v=1), line([[9, 0], [9, 9]], v=1), line([[9, 9], [0, 0]], v=1)]; (got,) = run(*ring); assert len(got[0]) == 4 and got[0][0] == got[0][-1]
    assert run(line([[0, 0], [50, 3], [100, 0]], v=1), much=8)[0][0] == [[0, 0], [100, 0]] and len(run(line([[0, 0], [50, 30], [100, 0]], v=1), much=8)[0][0]) == 3
    assert len(run(line([[0, 0], [3, 0], [3, 3], [0, 0]], v=1), much=8)[0][0]) == 4  # a small ring does not vanish
    random.seed(3); spot = {"geometry": {"type": "Point", "coordinates": [7, 7]}, "properties": {"v": 9}}
    def pieces(t): return collections.Counter((str(sorted(p.items())), str(a), str(b)) for c, p in of(t) if isinstance(c[0], list) for part in (c if isinstance(c[0][0], list) else [c]) for a, b in zip(part, part[1:]))
    for _ in range(200):
        dot = lambda: [random.randrange(4) * 1000, random.randrange(4) * 1000]
        some = [line(random.sample([[x * 1000, y * 1000] for x in range(4) for y in range(4)], random.randrange(2, 5)), v=random.randrange(2), n="ä" * random.randrange(2)) for _ in range(random.randrange(1, 14))]
        if random.random() < .5: some.append({"geometry": {"type": "MultiLineString", "coordinates": [[dot(), [5, 5], dot()], [[7, 9], dot()]]}, "properties": {"v": 1, "n": ""}})
        t = make(*some, spot); got, went, came = lighter.lighter(t, 0); assert pieces(got) == pieces(t) and came <= went and of(got)[-1] == ([7, 7], {"v": 9}) and len(got) <= len(t)
