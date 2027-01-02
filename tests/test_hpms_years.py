"""Which HPMS release gives the limit or the volume: rst/hpms_years.csv, its one implementation, and the three places that use it."""
import copy, csv, functools, json, re, shutil

import pytest, yaml

from rst import attributes, convert, foresee, hpms_years, provenance, public_names, release, side_by_side
from tests.in_processes import begin_with_years
from tests.test_map import load
from tests.test_provenance import CFG, RECORD, REPO, con, done  # noqa: F401  (fixtures)

OLD, NEW, OLDER_VOLUMES = "us_fhwa_hpms_2024", "us_fhwa_hpms_2025", "us_fhwa_hpms_2024_traffic"
# id, route, from, to (km), class, limit (none: a code), type, latitude. Drawn eastwards from 5 degrees, a degree is 68.6 km here; each route has a latitude of its own
ROWS = {
    OLD: [("a", "R1", 0, 2, "local", 60, "two_way", 52), ("b", "R1", 2, 3, "local", 60, "two_way", 52), ("c", "R1", 3, 5, "local", 60, "two_way", 52),
          ("d", "R1", 0, 5, "local", 60, "non_inventory_direction", 52), ("e", "R2", 0, 4, "other_principal_arterial", 55, "two_way", 52.1),
          ("f", "NEWNAME", 0, 3, "local", 40, "two_way", 52.2), ("g", "R4", 0, 1, "other_principal_arterial", 45, "two_way", 52.3)],
    NEW: [("a", "R1", 0, 2.4, "local", 70, "two_way", 52), ("b", "R1", 3, 5, "local", 999, "two_way", 52), ("c", "R2", 0, 4, "other_principal_arterial", 35, "two_way", 52.1),
          ("d", "OLDNAME", 0, 3, "local", 45, "two_way", 52.20005), ("e", "R4", 0, 1, "local", 25, "two_way", 52.3), ("f", "R5", 0, 7, None, 25, "two_way", 52.4)]}
# The same with a volume in place of the limit. 51.9505 is 56 m north of 51.95
VOLUMES = {
    OLDER_VOLUMES: [("a", "V1", 0, 2, "local", 900, "two_way", 51.9), ("b", "V1", 4, 6, "local", 900, "two_way", 51.9), ("c", "NEWNAME", 0, 3, "local", 70, "two_way", 51.95),
                    ("d", "V4", 0, 3, "local", 390, "one_way", 51.9505), ("e", "V5", 0, 3, "local", 100, "one_way", 51.9505), ("f", "V6", 0, 3, "local", 390, "two_way", 51.9505),
                    ("g", "V1", 4, 6, "local", 900, "non_inventory_direction", 51.9)],
    NEW: [("v", "V1", 0, 4, "local", 1000, "two_way", 51.9), ("w", "V2", 0, 5, "local", 800, "two_way", 51.95)]}
RULE = """type,state,name,road_class,first_year,second_year,third_year,why
speed_limits,XX,Exland,other_principal_arterial,2024,none,none,2025 has 35 everywhere
speed_limits,XX,Exland,all others,2025,2024,2022,2025 has gaps
traffic,XX,Exland,all others,2025,2024,,2025 lacks local roads
"""
# Old a and new a are one stretch (the middle of old a, 1.0, is in 0 to 2.4). Old b is not: its middle, 2.5, is in nothing that 2025 has
PARTS = {(OLD, "a"): "other_year", (OLD, "b"): "used", (OLD, "c"): "used", (OLD, "d"): "other_year", (OLD, "e"): "used", (OLD, "f"): "renumbered", (OLD, "g"): "used",
         (NEW, "a"): "used", (NEW, "c"): "doubtful", (NEW, "d"): "used", (NEW, "e"): "other_year", (NEW, "f"): "used"}
# d is the other carriageway of w, with half its volume; e has another volume and f is two-way, so they are roads of their own
VOLUME_PARTS = {(OLDER_VOLUMES, "a"): "other_year", (OLDER_VOLUMES, "b"): "used", (OLDER_VOLUMES, "c"): "renumbered", (OLDER_VOLUMES, "d"): "renumbered",
                (OLDER_VOLUMES, "e"): "used", (OLDER_VOLUMES, "f"): "used", (OLDER_VOLUMES, "g"): "other_year", (NEW, "v"): "used", (NEW, "w"): "used"}
SOURCES = list(dict.fromkeys([*ROWS, *VOLUMES]))


@pytest.fixture
def two(con, done, tmp_path, monkeypatch):
    """Both releases as finished sources of a small repository, with a rule for their one area."""
    raw, _ = done
    rule = tmp_path / "hpms_years.csv"
    rule.write_text(RULE)
    monkeypatch.setattr(hpms_years, "FILE", rule)
    monkeypatch.setattr(provenance, "commit", lambda _: "abc")
    repo, data = tmp_path / "repo", tmp_path / "data"
    for d in ("pipelines", "sources", "areas", "rst"):
        (repo / d).mkdir(parents=True)
    (repo / "areas/road_totals.csv").write_text("country,name,continent\nXX,Exland,Europe\n")
    for n in ("README.md", "release_fields.md", "release_readme.md", "release_readme_hpms.md", "release_readme_hpms_volumes.md", "release_readme_hpms_fills.md"):
        (repo / "rst" / n).write_text((REPO / "rst" / n).read_text())
    (repo / "sources/a.yaml").write_text(yaml.safe_dump([RECORD | {"id": i} for i in SOURCES]))
    for i in SOURCES:
        rows = [(*r[:6], "", *r[6:]) for r in ROWS.get(i, [])] + [(*r[:5], "", *r[5:]) for r in VOLUMES.get(i, [])]
        cfg = copy.deepcopy(CFG) | {"id": i, "flags": {"non_inventory_direction": "type = 'non_inventory_direction'"}}
        cfg["columns"] |= {"route_id": "route", "route_from": "lo::double", "route_to": "hi::double", "functional_class": "class", "road_type": "type", "length_source_m": "(hi::double - lo::double) * 1000"}
        limits = cfg["tables"]["speed_limits"] | {"where": "speed is not null", "no_value_codes": {"999": "code_no_legal_limit"}, "basis": "'unknown'"}
        volumes = {"where": "vol is not null", "unit": "vehicles/day", "value": "vol", "basis": "'unknown'", "valid_range": [1, 500000], "flags": {"given_to_group": "vol = '800'"}}
        cfg["tables"] = {k: v for k, v, there in (("speed_limits", limits, i in ROWS), ("traffic", volumes, i in VOLUMES)) if there}
        (repo / f"pipelines/{i}.yaml").write_text(yaml.safe_dump(cfg))
        shutil.copytree(raw, data / "raw" / i)
        (data / "raw" / i / "XX/a.csv").write_text("id,route,lo,hi,class,speed,vol,type,wkt\n" + "".join(
            f'{n},{r},{a},{b},{c or ""},{v},{q},{t},"LINESTRING ({5 + a / 68.6} {y}, {5 + b / 68.6} {y})"\n' for n, r, a, b, c, v, q, t, y in rows))
        out, rec = data / "out" / i, RECORD | {"id": i}
        convert.convert(cfg, data / "raw" / i, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, rec, repo, data / "raw" / i, a))
        (out / "stats.json").write_text(json.dumps({"total": {t: {"rows_all": 2, "ok_rows": 2, "ok_km": 2.2, "flags": {}} for t in cfg["tables"]}, "problems": [], "by_area": {"XX": {t: {} for t in cfg["tables"]}}}))
        provenance.describe(cfg, rec, [rec], repo, data / "raw" / i, out)
    return repo, data


def test_the_rule_is_complete():
    rules, configs = hpms_years.rules(), {y: provenance.config(REPO / f"pipelines/{s}.yaml") for y, s in hpms_years.SOURCES["speed_limits"].items()}
    of = {y: {r["state"] for r in rules if y in (r["first_year"], r["second_year"], r["third_year"])} for y in configs}
    assert of["2024"] == set(configs["2024"]["areas"]) and of["2022"] == set(configs["2022"]["areas"]) and of["2024"] | of["2022"] <= set(configs["2025"]["areas"])  # a new state in 2024 or 2022 needs a rule
    assert len({(r["state"], r["road_class"]) for r in rules}) == len(rules) and {r["state"] for r in rules if r["road_class"] == "all others"} == {r["state"] for r in rules}
    classes = set(re.findall(r"then '(\w+)'", configs["2025"]["columns"]["functional_class"]))
    assert {r["road_class"] for r in rules} - {"all others"} <= classes and all(r["name"] and r["why"] for r in rules)
    assert all(r["first_year"] in configs and r["second_year"] in {*configs, "none"} - {r["first_year"]} and r["third_year"] in ("none" if r["second_year"] == "none" else "", "2022") for r in rules)
    use = {(r["state"], r["road_class"]): (r["first_year"], r["second_year"], r["third_year"]) for r in rules}
    assert [k for k, v in use.items() if v == ("2024", "none", "none")] == [("US-MO", "all others"), ("US-ME", "all others"), ("US-WI", "other_principal_arterial"), ("US-WI", "other_freeway_expressway")]
    assert {v for k, v in use.items() if k[0] not in ("US-MO", "US-ME") and k not in (("US-WI", "other_principal_arterial"), ("US-WI", "other_freeway_expressway"))} == {("2025", "2024", ""), ("2025", "2022", ""), ("2025", "2024", "2022")}
    assert all(use[s, "all others"][:2] == ("2025", "2024") for s in configs["2024"]["areas"] if s not in ("US-MO", "US-ME"))  # the later year goes first


def test_the_rule_for_attributes_is_complete():
    rules, configs = hpms_years.rules("road_attributes"), {y: provenance.config(REPO / f"pipelines/{s}.yaml") for y, s in hpms_years.ATTRIBUTES.items()}
    assert len({r["state"] for r in rules}) == len(rules) and {r["road_class"] for r in rules} == {"all others"} and all(r["name"] and r["why"] and r["first_year"] == "2025" for r in rules)
    for y in ("2024", "2022"):
        assert {r["state"] for r in rules if y in (r["second_year"], r["third_year"])} == set(configs[y]["areas"])
    assert all(r["third_year"] < r["second_year"] for r in rules) and sorted(sum(hpms_years.GROUPS.values(), [])) == sorted(attributes.ATTRIBUTES)


def test_the_rule_for_volumes_is_complete():
    rules, older = hpms_years.rules("traffic"), provenance.config(REPO / f"pipelines/{OLDER_VOLUMES}.yaml")
    assert [r["state"] for r in rules] == list(older["areas"]) and all(r["name"] and r["why"] for r in rules)  # a new state in 2024 needs a rule
    assert {(r["road_class"], r["first_year"], r["second_year"]) for r in rules} == {("all others", "2025", "2024")} and hpms_years.wrong(OLDER_VOLUMES, theme="traffic") == []
    assert {r["type"] for r in csv.DictReader(hpms_years.FILE.open())} == {*hpms_years.SOURCES, "road_attributes"}


def test_each_stretch_comes_from_one_year(con, two):
    _, data = two
    hpms_years.rows_to_use(con, [data / "out" / s / "speed_limits/XX.parquet" for s in ROWS])
    hpms_years.rows_to_use(con, [data / "out" / s / "traffic/XX.parquet" for s in VOLUMES], "traffic")
    for theme, parts in (("speed_limits", PARTS), ("traffic", VOLUME_PARTS)):
        assert {(s, i): p for s, i, p in con.execute(f"select source_id, source_record_id, part from hpms_use_{theme}").fetchall()} == parts


def test_the_release_counts_a_stretch_once(con, two, tmp_path, monkeypatch):
    repo, data = two
    (repo / "rst/hosting.yaml").write_text("base: https://data.roads.test\n")
    release.build(tmp_path / "rel", "2026-12", repo, data, report="https://roads.test/report")
    home = tmp_path / "rel/2026-12"
    index = {(r["theme"], r["id"]): r for r in public_names.read(home / "index.csv")}
    assert set(index) == {("speed_limits", OLD), ("speed_limits", NEW), ("traffic", OLDER_VOLUMES), ("traffic", NEW)}
    km = lambda s, part, rows=ROWS, parts=PARTS: sum(b - a for i, _, a, b, _, v, *_ in rows[s] if v != 999 and parts[s, i] in part)
    assert [float(index["traffic", OLDER_VOLUMES][k]) for k in ("km", "km_doubtful", "km_left_out")] == pytest.approx([18, 0, 10], abs=0.1)
    for s, r in ((s, index["speed_limits", s]) for s in ROWS):
        assert float(r["km_doubtful"]) == pytest.approx(km(s, ["doubtful"]), abs=0.1) and float(r["km_left_out"]) == pytest.approx(km(s, ["other_year", "renumbered"]), abs=0.1)
    why = dict(con.execute(f"select sources[1].record_id, not_in_overture_form from read_parquet('{home.parent / index['speed_limits', NEW]['path']}')").fetchall())
    assert why == {"a": None, "b": None, "c": "doubtful", "d": None, "e": None, "f": None}  # the rule says that 2025 is wrong for c, and no flag does; b has no limit
    text = (home / "README.md").read_text()
    total = km(OLD, ["used"]) + km(NEW, ["used"])
    volumes = sum(km(s, ["used"], VOLUMES, VOLUME_PARTS) for s in VOLUMES)
    assert volumes == 2 + 3 + 3 + 4 + 5 and f"| **All** | 3 | {total:,.0f} | {volumes - 5:,.0f} | 5 |" in text  # w stands apart
    text = (home / "FIELDS.md").read_text()
    assert "{{" not in text and "3 km of limits then come from both years" in text and "6 km of rows lie on a road that 2025 has" in text
    assert "Exland's limits on `other_principal_arterial` in `us_fhwa_hpms_2025`: 2025 has 35 everywhere\n" in text
    assert [(n, f) for n, _, f in release.check(home) if f and "country" not in n] == []
    (repo / "rst/hosting.yaml").write_text(f"base: {tmp_path / 'here'}\n")
    release.build(tmp_path / "here", "2026-12", repo, data)
    limits, volumes = (q for page in ("README.md", "FIELDS.md") for q in re.findall(r"```sql\n(.+?)```", (tmp_path / "here/2026-12" / page).read_text(), re.S) if "hpms_years.csv" in q)
    assert sorted(r[4] for r in con.execute(volumes).fetchall()) == [70, 100, 390, 390, 800, 900, 1000]  # c and d as well, which only their position gives away
    assert sorted(r[4] for r in con.execute(limits).fetchall()) == [25, 40, 45, 45, 55, 60, 60, 70]  # what is used, and f, which only its position gives away


@pytest.mark.parametrize("n", [1, 3])
def test_what_is_foreseen_of_hpms_is_what_the_build_makes(con, two, tmp_path, n):
    """Which rows of a year count is known only when the tables of all years were looked at, and that comes first here too."""
    repo, data = two
    (repo / "rst/hosting.yaml").write_text("base: https://data.roads.test\n")
    rel = tmp_path / "rel"
    shared, wrong = release.setting(rel, "2026-12", repo, data, {}, None)
    with side_by_side.Workers(functools.partial(begin_with_years, hpms_years.FILE), ({k: v for k, v in shared.items() if k != "cat"},), n) as work:
        go, goes, _ = release.going(work, release.sources_of(repo, shared["cat"], data))
        found = foresee.looked(work, shared, go, release.pieces_of(go, goes))
        assert [f["wrong"] for f in found] == [None] * 3 and foresee.looked(work, shared, go, release.pieces_of(go, goes)) == json.loads(json.dumps(found, default=str))
    release.build(rel, "2026-12", repo, data, "x")
    shown = lambda rows: sorted([str(r[k] if r[k] is not None else "") for k in ("path", "rows", "km", "km_once", "km_doubtful", "km_left_out", "fingerprint")] for r in rows)
    assert shown(r for f in found for r in f["index"]) == shown(public_names.read(rel / "2026-12/index.csv"))


def test_the_map_draws_a_stretch_once(con, two, tmp_path, monkeypatch):
    repo, data = two
    lines = load("lines")
    monkeypatch.setattr(lines, "DATA", data / "out"), monkeypatch.setattr(lines, "MAP", tmp_path / "map")
    monkeypatch.setattr(lines.hpms_years, "FILE", hpms_years.FILE)
    cat = provenance.catalogue(repo)
    assert lines.hpms_rows(con, cat) and not lines.hpms_rows(con, {k: v | {"license": v["license"] | {"hold": "x"}} for k, v in cat.items()})
    kinds = {s: lines.build(con, s, "limits", "speed_limits", lines.hpms_rows(con, cat)) for s in ROWS}
    for s in VOLUMES:
        lines.build(con, s, "volumes", "traffic", lines.hpms_rows(con, cat, "traffic"))
    assert {s: sorted(v for v, in con.execute(f"select v from '{tmp_path}/map/geometry/volumes/{s}.parquet'").fetchall()) for s in VOLUMES} == {OLDER_VOLUMES: [100, 390, 900], NEW: [800, 1000]}
    assert dict(con.execute(f"select v, kind from '{tmp_path}/map/geometry/volumes/{NEW}.parquet'").fetchall()) == {800: 4, 1000: 2}  # 800 was given to a group
    assert kinds[OLD]["rows"] == 4 and set(kinds[OLD]["km_by_kind"]) == {2}
    assert kinds[NEW]["rows"] == 3 and set(kinds[NEW]["km_by_kind"]) == {2}
    drawn = {s: sorted(v for v, in con.execute(f"select v from '{tmp_path}/map/geometry/limits/{s}.parquet'").fetchall()) for s in ROWS}
    assert drawn == {OLD: [45, 55, 60, 60], NEW: [25, 45, 70]}  # not the 35 of 2025, which is wrong: a click on that road shows 55 alone


def test_one_year_alone_still_counts():
    row = {"continent": "asia", "country": "xx", "state": "01", "theme": "speed_limits", "km_once": None, "box": None}
    both = [row | {"source": NEW, "km": 10, "km_doubtful": 4, "km_left_out": 0}, row | {"source": OLD, "km": 9, "km_doubtful": 0, "km_left_out": 5}]
    assert release.road_km(both, "speed_limits") == {"asia": 10} and release.road_km(both[:1], "speed_limits") == {"asia": 6}
    assert release.road_km([*both, row | {"source": "city", "km": 9, "km_doubtful": 0}], "speed_limits") == {"asia": 10}  # may lie on the same roads


def test_a_class_that_is_left_out_is_not_named_twice(tmp_path):
    (tmp_path / "rst").mkdir()
    entry = {"source": NEW, "area": "US-WI", "theme": "speed_limits", "name": "x", "reason": "y"}
    rule = {"type": "speed_limits", "state": "US-WI", "road_class": "other_principal_arterial"}
    says = lambda **more: ((tmp_path / "rst/release_known.yaml").write_text(yaml.safe_dump({"leave_out": [entry | more]})), release.left_out(tmp_path, NEW, rule))[1]
    assert says() and says(rows="functional_class in ('other_principal_arterial', 'x')")
    assert not says(rows="functional_class = 'local'") and not says(area="US-MO") and not says(theme="traffic")


def simple(con, path, source, rows, columns):
    """A table as in out/ with only what the rule reads. rows: id, route, from, to (km), latitude, then the values of `columns`. A degree is 68.6 km here, as above."""
    values = ", ".join(f"('{i}', {'null' if r is None else repr(r)}, {a}, {b}, 'LINESTRING ({5 + a / 68.6} {y}, {5 + b / 68.6} {y})', {', '.join(map(str, v))})" for i, r, a, b, y, *v in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"""copy (select '{source}' source_id, source_record_id, 'XX' area, route_id, route_from, route_to, 'local' functional_class, 'two_way' road_type, {source[13:17]} as "year", {', '.join(columns)}, ST_GeomFromText(w) geometry
        from (values {values}) t(source_record_id, route_id, route_from, route_to, w, {', '.join(columns)})) to '{path}' (format parquet)""")
    return path


def test_a_third_year_fills_what_two_leave(con, tmp_path, monkeypatch):
    monkeypatch.setattr(hpms_years, "FILE", tmp_path / "rule.csv")
    hpms_years.FILE.write_text(RULE)
    tables = [simple(con, tmp_path / s / "XX.parquet", s, rows, ["speed_limit", "flags"]) for s, rows in {
        NEW: [("a", "R1", 0, 2, 52, 30, "[]::varchar[]"), ("b", "R9", 0, 3, 52.3, 45, "[]::varchar[]")],
        OLD: [("a", "R1", 2, 4, 52, 35, "[]::varchar[]")],
        "us_fhwa_hpms_2022": [("a", "R1", 0, 1.9, 52, 55, "[]::varchar[]"), ("b", "R1", 2, 4, 52, 55, "[]::varchar[]"), ("c", "R1", 4, 6, 52, 40, "[]::varchar[]"), ("d", "R1", 4, 6, 52, 40, "['non_inventory_direction']"),
                              ("e", "OTHER", 0, 3, 52.30005, 55, "[]::varchar[]"), ("f", "CROSSES", 0, 0.05, 52.0001, 25, "[]::varchar[]"), ("g", "ALONE", 0, 9, 52.2, 60, "[]::varchar[]")]}.items()]
    hpms_years.rows_to_use(con, tables)
    parts = dict(con.execute("select source_record_id, part from hpms_use_speed_limits where source_id = 'us_fhwa_hpms_2022'").fetchall())
    assert parts == {"a": "other_year", "b": "other_year", "c": "used", "d": "other_year", "e": "renumbered", "f": "renumbered", "g": "used"}
    hpms_years.only_new(con, tables[2], "speed_limits", tmp_path / "new.parquet")
    assert con.execute(f"select source_record_id, speed_limit, year from read_parquet('{tmp_path}/new.parquet')").fetchall() == [("c", 40, 2022), ("g", 60, 2022)]


def test_a_road_can_have_its_surface_from_one_year_and_its_lanes_from_another(con, tmp_path, monkeypatch):
    monkeypatch.setattr(hpms_years, "FILE", tmp_path / "rule.csv")
    hpms_years.FILE.write_text(RULE + "road_attributes,XX,Exland,all others,2025,2024,2022,2025 has gaps\n")
    names = {c: t for c, t in attributes.columns().items()}
    given = ("lanes", "lanes_one_direction", "surface", "surface_original", "median", "median_width_m", "median_width_original")
    row = lambda *v, flags="[]::varchar[]": [*(f"cast({v[given.index(c)] if c in given else 'null'} as {t})" for c, t in names.items()), flags]
    n = "null"
    y25, y24, y22 = hpms_years.ATTRIBUTES["2025"], hpms_years.ATTRIBUTES["2024"], hpms_years.ATTRIBUTES["2022"]
    tables = [simple(con, tmp_path / s / "XX.parquet", s, rows, [*names, "flags"]) for s, rows in {
        y25: [("a", "R1", 0, 2, 52, *row(2, n, n, n, n, n, n))],
        y24: [("a", "R1", 0, 2, 52, *row(4, n, "'gravel'", "'6'", n, n, n, flags="['lanes_one_value', 'lane_count_total_of_both_sides', 'surface_one_value', 'length_mismatch']")), ("b", "R1", 0, 2, 52, *row(4, n, n, n, n, n, n))],
        y22: [("a", "NEWNAME", 0, 2, 52.00005, *row(n, 1, "'dirt'", "'7'", "'curbed'", 3, "'10'", flags="['surface_one_value', 'median_one_value', 'median_width_out_of_range', 'lanes_one_direction_one_value']")),
              ("b", "R2", 0, 2, 52.2, *row(3, n, "'dirt'", "'7'", n, n, n))]}.items()]
    hpms_years.rows_to_use(con, tables, "road_attributes")
    parts = {(s[13:17], i): (p, sorted(t)) for s, i, p, t in con.execute("select source_id, source_record_id, part, taken from hpms_use_road_attributes").fetchall()}
    assert parts == {("2025", "a"): ("used", []), ("2024", "a"): ("used", ["lanes"]), ("2024", "b"): ("other_year", ["lanes"]), ("2022", "a"): ("used", ["lanes", "surface"]), ("2022", "b"): ("used", [])}
    for t in tables[1:]:
        hpms_years.only_new(con, t, "road_attributes", t.with_name("new.parquet"))
    got = con.execute(f"select year, source_record_id, {', '.join(given)}, flags from read_parquet({[str(t.with_name('new.parquet')) for t in tables[1:]]}) order by 1, 2").fetchall()
    assert got == [(2022, "a", None, None, None, None, "curbed", 3.0, "10", ["median_one_value", "median_width_out_of_range"]), (2022, "b", 3, None, "dirt", "7", None, None, None, []),
                   (2024, "a", None, None, "gravel", "6", None, None, None, ["surface_one_value", "length_mismatch"])]


def test_an_edition_says_nothing_of_years_that_it_lacks():
    old = list(csv.DictReader(hpms_years.of_edition({OLD, NEW, OLDER_VOLUMES, hpms_years.ATTRIBUTES["2025"]}).splitlines()))
    assert {r["state"] for r in old if r["type"] == "speed_limits"} == set(provenance.config(REPO / f"pipelines/{OLD}.yaml")["areas"]) and {r["type"] for r in old} == set(hpms_years.SOURCES)
    assert not any("2022" in (r["second_year"], r["third_year"]) for r in old)
    every = {s for years in (*hpms_years.SOURCES.values(), hpms_years.ATTRIBUTES) for s in years.values()}
    assert hpms_years.of_edition(every) == hpms_years.FILE.read_text()


def test_tables_from_before_a_new_attribute_can_be_used():
    """A table that was converted before an attribute came in has no column for it."""
    assert "road_width_m" not in hpms_years.has({"lanes", "surface"}) and hpms_years.has({"lanes", "surface"}).count("if(coalesce(") == 2


def test_a_line_in_several_parts_is_compared_by_its_longest(con):  # noqa: F811
    """HPMS 2016 has MULTILINESTRINGs. A rule that asks for a LINESTRING alone would leave each of its rows in, beside those of 2025."""
    spine = lambda text: con.execute(f"select ST_AsText({hpms_years.SPINE}) from (select '{text}'::geometry as geometry)").fetchone()[0]
    assert spine("MULTILINESTRING ((0 0, 1 0), (2 0, 5 0))") == "LINESTRING (2 0, 5 0)" and spine("LINESTRING (0 0, 1 0)") == "LINESTRING (0 0, 1 0)"
