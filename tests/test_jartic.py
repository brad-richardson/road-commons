import csv, io, json, pathlib, zipfile

import pytest, yaml

from rst import convert, fetch, jartic, validate

REPO = pathlib.Path(__file__).resolve().parent.parent
CONDITIONS = [f"{side}{name}{n}{end}" for n in range(1, 6) for side, hours, name, end in (
    ("対象", "", "期間", "_開始"), ("対象", "", "期間", "_終了"), ("規制", "", "時間", "_開始"), ("規制", "", "時間", "_終了"), ("規制", "", "曜日コード", ""),
    ("除外", "", "期間", "_開始"), ("除外", "", "期間", "_終了"), ("除外", "", "時間", "_開始"), ("除外", "", "時間", "_終了"), ("除外", "", "曜日コード", ""))]
VEHICLES = [f"{side}車両コード{n}_{c}" for n in range(1, 6) for side in ("対象", "除外") for c in "ABCD"]
HEADER = ["ユニークキー", "共通規制種別コード", "点・線・面コード", "規制場所の経度緯度", "速度", "県別規制種別名称", "意思決定番号", "枝番号", "意思決定日(新規)",
          "意思決定改正日", "データ更新日", "規制条件", "除外区間及び区域", "距離・延長", "面積", "片側・両側コード", "道路種別コード",
          "ゾーン30・ゾーン30プラス指定コード", "面規制の外周道路有無コード", "警察署コード", "最高速度可変区分コード", *CONDITIONS, *VEHICLES]
LINE = "139.0 35.0;139.01 35.0"  # about 911 m
SQUARE = "139.0 35.0;139.01 35.0;139.01 35.01;139.0 35.01"


def row(key, code="112", shape="2", points=LINE, speed="40", **more):
    return {**dict.fromkeys(HEADER, ""), "ユニークキー": key, "共通規制種別コード": code, "点・線・面コード": shape, "規制場所の経度緯度": points,
            "速度": speed, **more}


@pytest.fixture
def converted(tmp_path):
    con = convert.connect(tmp_path)
    cfg = yaml.safe_load((REPO / "pipelines/jp_jartic_traffic_regulations.yaml").read_text())

    def run(rows, area="JP-31"):
        folder = tmp_path / "raw" / area
        folder.mkdir(parents=True, exist_ok=True)
        text = io.StringIO()
        w = csv.DictWriter(text, HEADER, lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows)
        with zipfile.ZipFile(folder / "typeD_x.zip", "w") as z:
            z.writestr("typeD_x/", b"")
            z.writestr("typeD_x/警察_202610_k_2.1.csv", text.getvalue().encode("cp932"))
        convert.convert_area(con, cfg, area, folder, tmp_path, {})
        out = []
        for t in ("speed_limits", "speed_limit_areas"):
            if not con.execute(f"select count(*) from read_parquet('{tmp_path}/{t}/{area}.parquet')").fetchone()[0]:
                out.append({})  # DuckDB leaves the geometry type out of a file without rows
                continue
            rel = con.execute(f"select * replace (ST_AsText(geometry) as geometry) from read_parquet('{tmp_path}/{t}/{area}.parquet')")
            names = [d[0] for d in rel.description]
            out.append({r[1]: dict(zip(names, r)) for r in rel.fetchall()})
        return out
    return run


def test_only_maximum_speeds_and_zones_apart_from_lines(converted):
    lines, areas = converted([row("a"), row("stop", code="63", shape="1", points="139 35", speed=""), row("low", code="49"),
                              row("z", code="114", shape="3", points=SQUARE + ";139.0 35.0", speed="30", **{"ゾーン30・ゾーン30プラス指定コード": "1"}),
                              row("ring", shape="3", points=SQUARE)])
    assert set(lines) == {"a"} and set(areas) == {"z", "ring"}
    a, z = lines["a"], areas["z"]
    assert (a["speed_limit"], a["basis"], a["flags"], a["applies_when"]) == (40, "posted", [], None)
    assert a["length_m"] == pytest.approx(912, abs=2)
    assert z["length_m"] is None and z["geometry"].startswith("POLYGON") and json.loads(z["extra"])["zone"] == "zone_30"
    assert areas["ring"]["flags"] == ["outline_not_closed"]


def test_zone_outlines_are_made_valid(converted):
    _, areas = converted([row("bow", code="114", shape="3", points="139 35;139.01 35.01;139.01 35;139 35.01;139 35"),
                          row("flat", code="114", shape="3", points="139 35;139.01 35;139.02 35;139 35")])
    assert areas["bow"]["flags"] == ["geometry_repaired"] and "POLYGON" in areas["bow"]["geometry"]
    assert areas["flat"]["geometry"] is None and "geometry_missing" in areas["flat"]["flags"]


def test_variable_limit_becomes_two_rows(converted):
    lines, _ = converted([row("v", code="113", speed="", 最高速度可変区分コード="1", 規制時間1_開始="800", 規制時間1_終了="2000"),
                          row("w", code="113", speed="", 最高速度可変区分コード="4")])
    first, second = lines["v:1"], lines["v:2"]
    assert (first["speed_limit"], first["speed_limit_original"], first["basis"]) == (None, "法", "statutory_default")
    assert "code_statutory_limit" in first["flags"] and first["applies_when"] == "08:00-20:00"
    assert (second["speed_limit"], second["basis"], second["applies_when"]) == (50, "posted", "outside 08:00-20:00")
    assert [lines[f"w:{n}"]["speed_limit"] for n in (1, 2)] == [60, 50]
    assert lines["w:1"]["applies_when"] == "first of two periods; not given"


def test_variable_limit_with_a_record_per_period(converted):
    """Osaka: both records of a pair name both periods, in the order of the two limits."""
    text = "自動車 終日（午前６時から午後１１時までを除く。）;自動車 午前６時から午後１１時まで"
    pair = [row("day", code="113", speed="", 最高速度可変区分コード="7", 規制時間1_開始="600", 規制時間1_終了="2300", 規制条件=text),
            row("night", code="113", speed="", 最高速度可変区分コード="7", 除外時間1_開始="600", 除外時間1_終了="1100", 規制条件=text)]
    lines, _ = converted(pair)
    assert {k: (r["speed_limit"], r["applies_when"]) for k, r in lines.items()} == {
        "day:2": (60, "06:00-23:00"), "night:1": (50, "outside 06:00-23:00")}


@pytest.mark.parametrize("fields, words", [
    ({"規制時間1_開始": "0", "規制時間1_終了": "2400"}, None),
    ({"規制時間2_開始": "0", "規制時間2_終了": "0"}, None),
    ({"対象期間1_開始": "101", "対象期間1_終了": "1231"}, None),
    ({"除外曜日コード1": "9", "除外時間1_開始": "0", "除外時間1_終了": "2400"}, None),
    ({"規制時間1_開始": "700", "規制時間1_終了": "900", "除外曜日コード1": "3"}, "07:00-09:00; not on Sundays and holidays"),
    ({"対象期間1_開始": "1201", "対象期間1_終了": "331"}, "from 12-01 to 03-31"),
    ({"規制条件": "午前６時から午後１１時まで"}, "hours given only in words, see condition"),
])
def test_when_a_limit_holds(fields, words):
    assert jartic.applies(row("a", **fields)) == words


@pytest.mark.parametrize("codes, cars", [
    ({}, "yes"), ({"A": "1"}, "yes"), ({"A": "10", "C": "1000000000"}, "yes"), ({"A": "0", "B": "0", "C": "100100", "D": "0"}, "no"),
    ({"D": "1000"}, "no"), ({"D": "100000000000000"}, "unclear"), ({"D": "1E+11"}, "no")])
def test_whether_a_limit_is_for_cars(codes, cars):
    [r] = jartic.limits(row("a", **{f"対象車両コード1_{c}": v for c, v in codes.items()}))
    assert r["for_cars"] == cars


def test_dates_are_iso():
    [r] = jartic.limits(row("a", 意思決定改正日="2025/07/09 0:00:00", データ更新日="1970/1/9"))
    assert r["revised_on"] == "2025-07-09" and r["updated_on"] == "1970-01-09" and r["decided_on"] is None


def test_lines_with_several_or_missing_parts(converted):
    lines, _ = converted([row("two", points=LINE + "/139.1 35.1;139.1 35.105"), row("half", points="139 35/" + LINE), row("dot", points="139 35;139 35"),
                          row("none", speed="")])
    assert lines["two"]["geometry"].startswith("MULTILINESTRING") and lines["two"]["flags"] == []
    assert lines["half"]["flags"] == ["part_without_shape"] and lines["half"]["geometry"].startswith("LINESTRING")
    assert set(lines["dot"]["flags"]) == {"part_without_shape", "geometry_missing"}
    assert lines["none"]["flags"] == ["value_missing"] and lines["none"]["speed_limit"] is None


def test_length_of_the_whole_decision_is_not_the_length_of_a_piece(converted):
    assert "length_mismatch" in converted([row("a", **{"距離・延長": "5000"})])[0]["a"]["flags"]
    piece = converted([row("a", **{"距離・延長": "5000"})], area="JP-23")[0]["a"]
    assert piece["length_source_m"] is None and json.loads(piece["extra"])["decision_length_m"] == 5000


def test_names_and_urls_take_the_values_of_the_area():
    cfg = {"areas": {"A": "tokyo", "B": {"code": "sk", "file": "SK_15_0"}}}
    assert fetch.fill("typeD_{code}.zip", cfg, "A") == "typeD_tokyo.zip"
    assert convert.place("'{dir}/{code}/{file}'", cfg, "B", "/raw/B") == "'/raw/B/sk/SK_15_0'"


def test_offset_between_outlines():
    a = '{"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [0, 0]]]}'
    b = '{"type": "MultiPolygon", "coordinates": [[[[0, 0], [0, 1], [1, 1], [0, 0]]]]}'
    assert validate.max_offset_m(a, b) == 0
