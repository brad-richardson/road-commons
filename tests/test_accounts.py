"""Rows read = rows in the tables + rows left out, each by a written rule; and an area that nobody listed is seen."""
import json, pathlib, re

import yaml

from rst import convert, validate

REPO = pathlib.Path(__file__).resolve().parent.parent


def source(tmp_path, where="v > 0", areas=("97", "75")):
    """A publisher's file with three kinds of commune, downloaded by area."""
    rows = [("a", "75", 50), ("b", "75", 0), ("c", "97", 30), ("d", "98", 70), ("e", "", 80)]
    line = '"LINESTRING (2 48, 2 48.01)"'
    write = lambda path, rows: path.write_text("id,commune,v,wkt\n" + "".join(f"{i},{c},{v},{line}\n" for i, c, v in rows))
    raw, out = tmp_path / "raw", tmp_path / "out"
    for a in areas:
        (raw / a).mkdir(parents=True)
        write(raw / a / "a.csv", [r for r in rows if r[1] == a])
        (raw / a / "state.json").write_text(json.dumps({"done": True, "source_modified": None, "files": {}}))
    write(raw / "all.csv", rows)
    read = "select *, ST_GeomFromText(wkt) as line from read_csv('{dir}/a.csv', header=true, all_varchar=true)"
    cfg = {"id": "xx_file", "fetch": {"method": "file", "files": {}}, "areas": {a: None for a in areas}, "read": read,
           "columns": {"source_record_id": "id", "geometry": "line"},
           "tables": {"speed_limits": {"where": where.replace("v >", "v::int >"), "unit": "km/h", "value": "v", "basis": "'posted'", "valid_range": [5, 130]}},
           "whole": {"rows": "select count(*) from read_csv('{dir}/all.csv', all_varchar=true)", "left_out": {"no commune": "select count(*) from read_csv('{dir}/all.csv', all_varchar=true) where commune is null"}},
           "expected": {"speed_limits": {"rows": "select count(*) from read_csv('{dir}/a.csv', all_varchar=true) where v::int > 0"}}}
    out.mkdir()
    convert.convert(cfg, raw, out, list(areas), tmp_path)
    return cfg, raw, out


def test_an_area_that_nobody_listed_is_seen(tmp_path):
    cfg, raw, out = source(tmp_path)
    account = json.loads((out / "rows.json").read_text())
    assert account["75"] == {"read": 2, "speed_limits": {"written": 1, "left_out": 1, "rule": "not (v::int > 0)"}}
    found = validate.validate(cfg, raw, out, list(cfg["areas"]), tmp_path, REPO)
    assert found == ["the publisher's file has 5 rows; the areas read 3 and 1 are left out for a reason, so 1 are not accounted for"]
    cfg["whole"]["left_out"]["overseas"] = "select 1"
    assert validate.validate(cfg, raw, out, list(cfg["areas"]), tmp_path, REPO) == []


def test_rows_gone_without_a_rule():
    cfg = {"areas": {"XX": None}, "tables": {}}
    lost = {"XX": {"read": 5, "speed_limits": {"written": 4, "left_out": 1, "rule": None}}}
    assert convert.account_problems(cfg, lost, None) == ["XX speed_limits: 1 of 5 rows are left out and no rule says why"]
    assert convert.account_problems(cfg, {}, None) == []


def test_a_source_cut_by_place_counts_its_whole_file():
    """Where the download asks for each area by a code, a code that nobody listed would go unseen. HPMS has the publisher's own totals for every state, listed or not."""
    for p in (REPO / "pipelines").glob("*.yaml"):
        cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
        if "raw_of" in cfg: continue  # its download is that of another config
        cut = re.search(r"\{(?!area\}|dir\}|ids\}|unpacked\})\w+\}", str(cfg["fetch"].get("where") or [layer.get("where") for layer in (cfg["fetch"].get("layers") or {}).values() if isinstance(layer, dict)]))
        chosen = {"au_ga_national_roads"}  # two states on purpose; the others have better sources
        assert not cut or cfg.get("whole") or p.stem in chosen, f"{p.name} needs `whole`"
