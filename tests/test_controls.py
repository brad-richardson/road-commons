"""The table controls: what stops a conversion, and how the readers of Japan's and Norway's files tell the approaches and the plates."""
import gzip, json, pathlib

import pytest

from rst import controls, convert, jartic_controls, nvdb_controls, provenance, release

REPO = pathlib.Path(__file__).resolve().parent.parent
CFG = {"id": "xx_controls", "fetch": {}, "read": "select * from read_csv('{dir}/p.csv', all_varchar=true)", "columns": {"source_record_id": "id", "direction": "direction", "geometry": "ST_Point(10, 60)"},
       "tables": {"controls": {"where": "true", "columns": {"kind": "kind", "kind_original": "kind", "basis": "basis", "drawn_at": "'sign'", "approach": "approach", "bearing_deg": "bearing", "signs": "signs"}}}}


def run(tmp_path, rows):
    (tmp_path / "p.csv").write_text("\n".join(["id,kind,basis,approach,direction,bearing,signs", *(f"{i}," + ",".join(r) for i, r in enumerate(rows, 1))]) + "\n")
    con = convert.connect()
    convert.convert_area(con, CFG, "XX", tmp_path, tmp_path, {})
    path = tmp_path / "controls/XX.parquet"
    return con.execute(f"select stands_at, bearing_deg, all_way, flags from read_parquet('{path}') order by source_record_id").fetchall(), controls.stats(con, path, "controls")


def test_a_row_without_an_approach_says_so(tmp_path):
    rows, s = run(tmp_path, [("stop", "posted", "heading", "unknown", "0", ""), ("yield", "posted", "road_direction", "backward", "", ""), ("signal", "registered", "unknown", "unknown", "", "2")])
    assert rows == [("unknown", 0, None, []), ("unknown", None, None, []), ("unknown", None, None, ["approach_unknown"])]
    assert (s["rows_all"], s["ok_rows"], s["kinds"]["signal registered"]) == (3, 2, {"rows": 1, "approach_known": 0, "side_road": 0})
    assert controls.add_up([s, s])["kinds"]["stop posted"] == {"rows": 2, "approach_known": 2, "side_road": 0}


@pytest.mark.parametrize("row, says", [(("halt", "posted", "unknown", "unknown", "", ""), "kind has to be"), (("stop", "sign", "unknown", "unknown", "", ""), "basis has to be"),
                                       (("stop", "posted", "heading", "forward", "", ""), "does not fit"), (("stop", "posted", "heading", "forward", "360", ""), "does not fit"),
                                       (("stop", "posted", "road_direction", "unknown", "", ""), "does not fit"), (("stop", "posted", "unknown", "forward", "", ""), "does not fit"),
                                       (("stop", "posted", "side_road", "unknown", "", ""), "does not fit"), (("stop", "posted", "unknown", "unknown", "", "0"), "one sign or more")])
def test_what_stops_a_conversion(tmp_path, row, says):
    with pytest.raises(ValueError, match=says):
        run(tmp_path, [row])


def test_publish_check_refuses_controls_until_brad_says_yes(tmp_path):
    record = {"id": "xx", "license": {"redistribute": "yes", "commercial_use": "yes", "derivatives": "yes", "share_alike": "no"}}
    bad = provenance.publish_problems({"id": "xx", "fetch": {}, "tables": {"controls": {}}, "areas": {}}, lambda area: record, [record], tmp_path / "raw", tmp_path / "out")[0]
    assert any(b.startswith("the table controls is not to be published") for b in bad) and "controls" not in release.THEMES


def rule(code, places, comes_from="", **more):
    empty = {f"{s}車両コード{n}_{c}": "" for s in ("対象", "除外") for n in range(1, 6) for c in "ABCD"}
    empty |= {f"{k}{n}{e}": "" for n in range(1, 6) for k, e in (("規制時間", "_開始"), ("規制時間", "_終了"), ("除外時間", "_開始"), ("除外時間", "_終了"), ("対象期間", "_開始"), ("対象期間", "_終了"), ("除外期間", "_開始"),
                                                                 ("除外期間", "_終了"), ("規制曜日コード", ""), ("除外曜日コード", ""))}
    names = "県別規制種別名称 規制条件 交差点名称(踏切名含む) 路線名(代表) 意思決定日(新規) 意思決定改正日 データ更新日".split()
    return empty | dict.fromkeys(names, "") | {"共通規制種別コード": code, "ユニークキー": "7", "規制場所の経度緯度": places, "進入方向(座標)": comes_from} | more


def test_a_japanese_junction_with_two_approaches_is_two_rows():
    both = jartic_controls.controls(rule("63", "139.0 36.0", "139.0 35.9999;139.0001 36.0", **{"意思決定改正日": "1980/4/22"}))
    assert [(r["id"], r["bearing"], r["approaches"]) for r in both] == [("63:7:1", 0, 2), ("63:7:2", 270, 2)] and both[0]["revised"] == "1980-04-22"  # from the south it drives north, from the east it drives west


def test_no_heading_is_made_of_points_that_are_too_close_or_of_several_places():
    near, several, none = (jartic_controls.controls(rule("63", *p)) for p in (("139.0 36.0", "139.0 36.000001"), ("139.0 36.0;139.1 36.0", "139.0 35.9999"), ("139.0 36.0",)))
    assert [(len(r), r[0]["id"], r[0]["bearing"]) for r in (near, several, none)] == [(1, "63:7", None)] * 3
    assert several[0]["geometry"].startswith("MULTIPOINT") and jartic_controls.controls(rule("112", "139.0 36.0")) == []


def test_a_signal_has_no_approach_even_if_a_point_is_given():
    assert [(r["kind"], r["approach_point"]) for r in jartic_controls.controls(rule("98", "139.0 36.0", "139.0 35.9999"))] == [("signal", None)]


def plate(i, number, post, text=None, face="Trafikk i metreringsretning"):
    props = [{"id": 5530, "verdi": number}, {"id": 1894, "verdi": face}] + ([{"id": 1910, "verdi": text}] if text else [])
    return {"id": i, "metadata": {"startdato": "2020-01-01"}, "egenskaper": props, "relasjoner": {"foreldre": [{"type": {"id": 95}, "vegobjekter": [post]}]},
            "lokasjon": {"kommuner": [301], "geometri": {"wkt": "POINT Z (500000 7000000 NaN)"}}, "vegsegmenter": []}


def test_plates_of_a_norwegian_post_and_the_signal_systems(tmp_path):
    layers = {"signs": [plate(1, "202 - Vikeplikt", 100), plate(2, "202 - Vikeplikt", 100, face="Trafikk mot metreringsretning"), plate(3, "204 - Stopp", 101)],
              "plates": [plate(20, "802 - Avstand", 100, "150 m"), plate(21, "808.313 - Gjelder ikke buss", 100), plate(22, "806 - Tid", 101, "08-17")],
              "signals": [{"id": 9, "egenskaper": [{"id": 1273, "verdi": "Vegkryss"}, {"id": 7570, "verdi": "Storgata"}], "lokasjon": {"kommuner": [301], "geometri": {"wkt": "LINESTRING Z (500000 7000000 0, 500010 7000000 0)"}}}]}
    for name, objects in layers.items():
        (tmp_path / f"{name}.00001.json.gz").write_bytes(gzip.compress(json.dumps({"objekter": objects}).encode()))
    con = convert.connect()
    nvdb_controls.prepare(con, {}, "NO", tmp_path)
    assert con.execute("select object_id, others, exceptions, conditions, use, name from raw order by 1").fetchall() == [
        (1, "802 - Avstand 150 m; 808.313 - Gjelder ikke buss", "808.313 - Gjelder ikke buss", None, None, None), (2, None, None, None, None, None), (3, "806 - Tid 08-17", None, "08-17", None, None),
        (9, None, None, None, "Vegkryss", "Storgata")]
