"""The download of what the map shows (website/public/view-download.js), played by Node on small tables: the rows it saves are those that DuckDB finds in the same view."""
import json, pathlib, shutil, subprocess

import duckdb, pytest

PUBLIC = pathlib.Path(__file__).resolve().parents[1] / "website/public"
PLAY = """
const [module, home, kinds, box] = process.argv.slice(2), fs = await import("node:fs"), asked = [];
globalThis.fetch = async (url, { headers = {} } = {}) => {  // the folder as a site that gives parts of files
  const file = home + new URL(url).pathname, m = /^bytes=(\\d+)-(\\d+)$/.exec(headers.Range || ""); asked.push([new URL(url).pathname, m ? m[2] - m[1] + 1 : 0]);
  if (!fs.existsSync(file)) return new Response("", { status: 404 });
  const all = fs.readFileSync(file);
  return m ? new Response(all.subarray(+m[1], +m[2] + 1), { status: 206 }) : new Response(all, { status: 200 });
};
const { plan, read, FOR, KINDS, named } = await import(module), p = await plan("http://site/combined.json", JSON.parse(kinds), JSON.parse(box)), r = p.rows ? await read(p) : { text: "null" };
console.log(JSON.stringify({ rows: p.rows, groups: p.groups.length, file: JSON.parse(r.text), asked, FOR, kinds: Object.keys(KINDS), names: Object.values(FOR).map(named) }));
"""
OWN = {"speed_limits": "40 + n % 3 * 10 as speed_limit, 'km/h' as speed_limit_unit, 'posted' as basis, null::varchar as applies_when",
       "traffic": "n * 100 as aadt, 'vehicles' as aadt_unit, null::double as aadt_single_unit_trucks, null::double as aadt_combination_trucks, null::double as heavy_share_pct, 2025 as count_year, 'counted' as basis",
       "road_attributes": "2 as lane_count, null::int as lane_count_forward, null::int as lane_count_backward, if(n % 2 = 0, 'asphalt', null) as surface, 'Asfalt' as surface_original, null::varchar as access_control, null::varchar as median, "
                          "null::double as lane_width_m, null::double as carriageway_width_m, null::double as paved_width_m, null::double as road_width_m, null::double as iri_m_per_km"}
VIEW = [10.3, 59.0, 10.30045, 59.5]  # of 6,144 lines in three groups of rows, those from 3000 to 3004 touch it: all in the second group
IN = range(3000, 3005)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    if not shutil.which("node"): pytest.skip("no Node here")
    home, con, tables = tmp_path_factory.mktemp("site"), duckdb.connect(), []
    con.execute("load spatial")
    for kind, own in OWN.items():
        (home / f"type={kind}").mkdir()
        rows = f"""select 'no_test_' || if(n < 4000, 'a', 'b') as dataset, 'Agency' as publisher, 'CC0-1.0' as license, 'https://l' as license_url, 'Agency' as attribution, {{'primary': if(n = 3000, null, 'Street ' || n)}} as names,
            [{{'ref': 'E' || n}}] as routes, 'local' as functional_class, 'both' as direction, 2025 as year, if(n = 3001, ['may_be_general_limit'], []::varchar[]) as quality_flags, '{kind}' || n as row_key, 'h' || n as geometry_hash,
            'f.gpkg' as source_file, {own}, ST_GeomFromText('LINESTRING(' || (10 + n / 10000) || ' 59.1, ' || (10.00008 + n / 10000) || ' 59.2)') as geometry,
            {{'xmin': 10 + n / 10000, 'ymin': 59.1, 'xmax': 10.00008 + n / 10000, 'ymax': 59.2}} as bbox from range(0, 6144) t(n)"""
        con.execute(f"copy ({rows}) to '{home}/type={kind}/00.parquet' (format parquet, compression zstd, row_group_size 2048)")
        tables.append({"type": kind, "files": [{"url": f"http://site/type={kind}/00.parquet", "path": f"type={kind}/00.parquet", "box": [10.0, 59.1, 10.6144, 59.2], "bytes": (home / f"type={kind}/00.parquet").stat().st_size}]})
    (home / "combined.json").write_text(json.dumps({"release": "2027-01-01.0", "collection": "Road Commons", "columns": "http://site/FIELDS.md", "sources": "http://site/SOURCES.csv", "no_warranty": "As is.", "tables": tables}))
    (home / "SOURCES.csv").write_text('dataset,title,publisher,license_name,license_url,attribution,conditions,info_page\nno_test_a,"Roads, all",Agency,CC0,https://l,"Agency, the",,https://i\nno_test_b,B,Agency,CC0,https://l,Agency,,https://i\n')
    (home / "play.mjs").write_text(PLAY)

    def play(kinds, box=VIEW):
        done = subprocess.run(["node", str(home / "play.mjs"), str(PUBLIC / "view-download.js"), str(home), json.dumps(kinds), json.dumps(box)], capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stderr[-2000:]
        return json.loads(done.stdout)
    return home, con, play


def test_it_saves_the_rows_of_the_view_and_no_others(site):
    home, con, play = site
    for kind in OWN:
        got = play([kind])
        there = con.execute(f"select row_key from '{home}/type={kind}/00.parquet' where bbox.xmin <= {VIEW[2]} and bbox.xmax >= {VIEW[0]} and bbox.ymin <= {VIEW[3]} and bbox.ymax >= {VIEW[1]} order by 1").fetchall()
        assert [f["properties"]["row_key"] for f in sorted(got["file"]["features"], key=lambda f: f["properties"]["row_key"])] == [k for k, in there] == [f"{kind}{n}" for n in IN] and got["rows"] == 5
        groups, = con.execute(f"select count(distinct row_group_id) from parquet_metadata('{home}/type={kind}/00.parquet')").fetchone()
        assert groups == 3 and got["groups"] == 1 and not [a for a in got["asked"] if a[0].endswith(".parquet") and not a[1]]  # one group of three is read, and a file is never asked for whole


def test_the_file_says_whose_data_it_is_and_leaves_empty_values_out(site):
    _, _, play = site
    file = play(["speed_limits"])["file"]
    assert file["release"] == "2027-01-01.0" and file["view"] == VIEW and file["no_warranty"] == "As is." and "twice" in file["rows"] and "quality_flags" in file["rows"]
    assert file["sources"] == [{"dataset": "no_test_a", "title": "Roads, all", "publisher": "Agency", "license": "CC0", "license_url": "https://l", "credit": "Agency, the", "info_page": "https://i"}]
    first, second, *_ = sorted(file["features"], key=lambda f: f["properties"]["row_key"])
    assert first["properties"] == {"type": "speed_limits", "road_number": "E3000", "dataset": "no_test_a", "publisher": "Agency", "license": "CC0-1.0", "license_url": "https://l", "attribution": "Agency", "functional_class": "local", "direction": "both",
                                 "year": 2025, "row_key": "speed_limits3000", "geometry_hash": "h3000", "source_file": "f.gpkg", "speed_limit": 40, "speed_limit_unit": "km/h", "basis": "posted"}
    assert second["properties"]["road_name"] == "Street 3001" and second["properties"]["quality_flags"] == "may_be_general_limit" and first["geometry"]["type"] == "LineString" and first["geometry"]["coordinates"] == [pytest.approx([10.3, 59.1]), pytest.approx([10.30008, 59.2])]


def test_any_data_is_all_kinds_in_one_file_and_nothing_is_nothing(site):
    _, _, play = site
    got = play(list(OWN))
    kinds = [f["properties"]["type"] for f in got["file"]["features"]]
    assert {k: kinds.count(k) for k in OWN} == dict.fromkeys(OWN, 5) and got["file"]["name"] == "road_commons_all" and got["kinds"] == list(OWN)
    assert play(["traffic"], [20, 59, 21, 60]) == got | {"rows": 0, "groups": 0, "file": None, "asked": [["/combined.json", 0]]}
    assert got["FOR"] == {"l": ["speed_limits"], "v": ["traffic"], "t": ["traffic"], "s": ["road_attributes"], "n": ["road_attributes"], "u": list(OWN)} and got["names"] == ["speed limits", "traffic volumes", "traffic volumes", "road attributes", "road attributes", "all data"]
