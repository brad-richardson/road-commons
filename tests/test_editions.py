import csv, json, pathlib, shutil

import pytest, yaml

import check
from rst import convert, editions, provenance, public_names, release
from tests.test_provenance import CFG, RECORD, REPO, con, done  # noqa: F401  (fixtures)
from tests.test_release import failed, released  # noqa: F401  (fixtures)

RULE = {"id": "bb", "why": "ten years newer"}


def again(home, data, tmp_path, rule, before_build=lambda repo: None):
    """The release of test_release.py once more, with a rule on aa, and with bb under the licence of aa."""
    repo = tmp_path / "repo"
    records = {r["id"]: r for r in yaml.safe_load((repo / "sources/a.yaml").read_text())}
    records["bb"] = records["bb"] | {"license": records["aa"]["license"]}
    records["aa"] = records["aa"] | {"superseded_by": rule}
    (repo / "sources/a.yaml").write_text(yaml.safe_dump(list(records.values())))
    for i in ("aa", "bb"):
        cfg, raw, out = CFG | {"id": i}, data / "raw" / i, data / "out" / i
        convert.convert(cfg, raw, out, ["XX"], tmp_path, lambda a: provenance.file_metadata(cfg, records[i], repo, raw, a))
        provenance.describe(cfg, records[i], [records[i]], repo, raw, out)
    before_build(repo)
    shutil.rmtree(home)
    for f in home.parent.glob("2026-12.*"): f.unlink()
    release.build(home.parent, "2026-12", repo, data, report="https://roads.test/report")
    return list(public_names.read(home / "index.csv")), list(csv.DictReader((home.parent / "2026-12.not_released.csv").open()))


def test_an_older_edition_stays_out(released, tmp_path):
    home, data = released
    index, out = again(home, data, tmp_path, RULE)
    assert [r["id"] for r in index] == ["bb"] and {r["source"] for r in out} == {"aa", "cc"}
    assert "ten years newer" in next(r["reasons"] for r in out if r["source"] == "aa") and "`aa`: left out; take `bb`" in (home / "FIELDS.md").read_text()
    assert not list(home.rglob("aa")) and failed(home) == {}


def test_the_rule_rests_while_the_newer_one_is_not_released(released, tmp_path):
    home, data = released
    index, _ = again(home, data, tmp_path, RULE | {"id": "cc"})  # cc is only prepared
    assert {r["id"] for r in index} == {"aa", "bb"}


def test_some_rows_can_be_kept(released, tmp_path, con):
    home, data = released
    whole = data / "out/aa/speed_limits/XX.parquet"
    first = con.execute(f"select source_record_id from read_parquet('{whole}') order by 1 limit 1").fetchone()[0]
    before = provenance.sha256(whole)
    index, _ = again(home, data, tmp_path, RULE | {"keep": f"source_record_id = '{first}'", "kept": "the first road"})
    row = next(r for r in index if r["id"] == "aa")
    part = home.parent / row["path"]
    assert con.execute(f"select list(sources[1].record_id) from read_parquet('{part}')").fetchone()[0] == [first]
    assert int(row["rows"]) == 1 and row["sha256"] == provenance.sha256(part) and int(row["bytes"]) == part.stat().st_size and 0 < float(row["km_once"]) < 2.2
    assert "only the first road" in json.loads((part.parent / "metadata.json").read_text())["part_of_the_source"]["speed_limits"]
    assert "only the first road" in provenance.read_metadata(con, part)["part_of_the_source"] and provenance.sha256(whole) == before
    assert failed(home) == {}


def test_a_condition_that_keeps_nothing_stops_the_release(released, tmp_path):
    with pytest.raises(SystemExit, match="no row fits"):
        again(*released, tmp_path, RULE | {"keep": "false", "kept": "nothing"})


def test_a_skipped_source_that_would_go_out_is_named():
    plan = [("aa", "XX", "speed_limits", "older"), ("aa", "YY", "speed_limits", "x"), ("aa", "XX", "traffic", "x")]
    area = next(iter(CFG["areas"]))
    plan = [(s, area if a == "XX" else a, t, w) for s, a, t, w in plan]
    cfg, rec = CFG | {"id": "aa"}, RECORD | {"id": "aa"}
    (note,) = editions.remarks(cfg, lambda a: rec, plan)
    assert note.startswith("SKIPPED IN THE PLAN BUT RELEASED: speed_limits") and "older" in note
    (note,) = editions.remarks(cfg, lambda a: rec | {"superseded_by": RULE}, plan)
    assert "superseded by bb" in note and "SKIPPED" not in note
    assert "SKIPPED" in editions.remarks(cfg, lambda a: rec | {"superseded_by": RULE | {"areas": ["ZZ"]}}, plan)[0]


def test_the_plan_does_not_name_hpms_where_the_table_of_years_decides():
    plan = [("us_fhwa_hpms_2025", a, "speed_limits", "wrong") for a in ("US-MO", "US-OH")]
    (note,) = editions.remarks({"id": "us_fhwa_hpms_2025", "areas": ["US-MO", "US-OH"], "tables": ["speed_limits"]}, lambda a: {"id": "us_fhwa_hpms_2025"}, plan)
    assert note.endswith("[US-OH]")


def test_rules_in_the_catalogue_are_checked():
    recs = {"a": {"id": "a"}, "b": {"id": "b"}, "c": {"id": "c", "superseded_by": {"id": "b", "why": "x"}}}
    errors = lambda r, used={}: check.superseded_errors({"id": "a", "superseded_by": r}, recs, used)
    assert errors({"id": "b", "why": "x"}) == [] and check.superseded_errors({"id": "a"}, recs, {}) == []
    assert "unknown" in errors({"id": "z", "why": "x"})[0] and "itself" in errors({"id": "c", "why": "x"})[0]
    assert "go together" in errors({"id": "b", "why": "x", "keep": "true"})[0] and "needs id" in errors("b")[0]
    assert "still uses it in NL" in errors({"id": "b", "why": "x"}, {"a": {"NL"}})[0] and errors({"id": "b", "why": "x", "areas": ["FR"]}, {"a": {"NL"}}) == []
    assert errors({"id": "b", "why": "x", "keep": "true", "kept": "the rest"}, {"a": {"NL"}}) == []  # the plan uses the part that is kept


def listed(repo, data, con, ids, rule):
    """Writes a list of rows as areas/kept_rows.py does."""
    folder = repo / editions.KEPT
    folder.mkdir(parents=True, exist_ok=True)
    of = {i: editions.key(con, data / f"out/{i}/speed_limits/XX.parquet", rule, "speed_limits") for i in ("aa", "bb")}
    (folder / "aa.csv").write_text("instead,area,table,source_record_id\n" + "".join(f"bb,XX,speed_limits,{i}\n" for i in ids))
    (folder / "keys.csv").write_text("source,instead,area,table,against,rows,key,rows_against,key_against\naa,bb,XX,speed_limits,bb/speed_limits/XX.parquet," + ",".join((*of["aa"], *of["bb"])) + "\n")


def test_rows_can_be_kept_one_by_one(released, tmp_path, con):
    home, data = released
    rule = RULE | {"keep_rows": True, "kept": "the roads that bb lacks"}
    ids = [i for i, in con.execute(f"select source_record_id from read_parquet('{data / 'out/aa/speed_limits/XX.parquet'}')").fetchall()]
    index, _ = again(home, data, tmp_path, rule, lambda repo: listed(repo, data, con, ids[1:], rule))
    row = next(r for r in index if r["id"] == "aa")
    part = home.parent / row["path"]
    assert con.execute(f"select list(sources[1].record_id) from read_parquet('{part}')").fetchone()[0] == ids[1:]  # in their order
    assert int(row["rows"]) == len(ids) - 1 and "only the roads that bb lacks" in json.loads((part.parent / "metadata.json").read_text())["part_of_the_source"]["speed_limits"] and failed(home) == {}


def test_a_list_of_rows_from_another_table_stops_the_release_before_it_writes(released, tmp_path, con):
    home, data = released
    rule = RULE | {"keep_rows": True, "kept": "x"}
    with pytest.raises(SystemExit, match="no list of the rows"):
        again(home, data, tmp_path, rule)
    def old(repo):
        listed(repo, data, con, [], rule)
        keys = repo / editions.KEPT / "keys.csv"
        keys.write_text(keys.read_text().rstrip("\n") + "1\n")
    home.mkdir(exist_ok=True)
    with pytest.raises(SystemExit, match="XX.parquet of bb is not the table .* run areas/kept_rows.py aa"):
        again(home, data, tmp_path, rule, old)
    assert not list(home.rglob("*.parquet"))


def test_several_rules_each_take_their_part(released, tmp_path, con):
    home, data = released
    ids = [i for i, in con.execute(f"select source_record_id from read_parquet('{data / 'out/aa/speed_limits/XX.parquet'}') order by 1").fetchall()]
    but = lambda i, **k: RULE | {"keep": f"source_record_id <> '{i}'", "kept": f"all but {i}"} | k
    index, out = again(home, data, tmp_path, [but(ids[0]), but(ids[1], id="cc")])  # cc is not released, so its rule rests
    assert int(next(r for r in index if r["id"] == "aa")["rows"]) == len(ids) - 1 and len([r for r in out if r["source"] == "aa"]) == 1
    index, out = again(home, data, tmp_path, [but("nobody"), but(ids[0])])
    assert int(next(r for r in index if r["id"] == "aa")["rows"]) == len(ids) - 1 and len([r for r in out if r["source"] == "aa"]) == 2
    assert "bb" in {r["id"] for r in index} and "aa" not in {r["id"] for r in again(home, data, tmp_path, [but(ids[0]), RULE])[0]}  # one of them takes all


def test_a_rule_can_take_single_values(tmp_path):
    con, old, new = convert.connect(), tmp_path / "XX.parquet", tmp_path / "new.parquet"
    row = lambda i, lanes, surface, *flags: f"('{i}', {lanes}, '2', {surface}, [{', '.join(map(repr, flags))}]::varchar[])"
    con.execute(f"""copy (select * from (values {row('a', 2, "'asphalt'", 'lanes_doubtful', 'lane_count_total_of_both_sides', 'surface_doubtful', 'lanes_forward_one_value', 'line_in_pieces')}, {row('b', 3, 'null')}, {row('c', 'null', "'gravel'")},
        {row('d', 'null', 'null')}, {row('e', 4, 'null')}) t(source_record_id, lanes, lanes_original, surface, flags)) to '{old}'""")
    rule = {"id": "bb", "why": "x", "columns": ["lanes"]}
    got = lambda rules: (editions.apply(con, tmp_path, "aa", "XX", "road_attributes", old, rules, new), con.execute(f"select * from read_parquet('{new}')").fetchall())[1]
    assert got([rule]) == [("a", None, None, "asphalt", ["surface_doubtful", "lanes_forward_one_value", "line_in_pieces"]), ("c", None, None, "gravel", []), ("d", None, None, None, [])]  # b and e had nothing else; d had nothing before
    assert [(r[0], r[1]) for r in got([rule | {"keep": "source_record_id = 'e'", "kept": "e"}])] == [("a", None), ("c", None), ("d", None), ("e", 4)]
    assert [(r[0], r[1]) for r in got([rule, {"id": "cc", "why": "x", "keep": "source_record_id <> 'c'", "kept": "all but c"}])] == [("a", None), ("d", None)]
    assert [c for c, *_ in con.execute(f"describe select * from '{new}'").fetchall()] == [c for c, *_ in con.execute(f"describe select * from '{old}'").fetchall()]
    assert editions.gone([rule]) == {"lanes"} and editions.gone([rule | {"kept": "e"}]) == set() and not editions.whole(rule)
    assert editions.sentence(rule) == "without lanes; for that take `bb` (x)" and "without lanes and lanes one direction, except on ramps; for these" in editions.sentence(rule | {"columns": ["lanes", "lanes_one_direction"], "kept": "ramps"})
    assert editions.rules({"superseded_by": rule}, "XX", "traffic") == []


def test_new_forms_of_a_rule_are_checked():
    recs = {"a": {"id": "a"}, "b": {"id": "b"}, "d": {"id": "d"}}
    errors = lambda r, lists=(): check.superseded_errors({"id": "a", "superseded_by": r}, recs, {"a": {"NL"}}, lists)
    good = {"id": "b", "why": "x", "columns": ["lanes"]}
    assert errors(good) == [] and errors([good, good | {"id": "d"}]) == [] and errors([]) == ["superseded_by is an empty list"]
    assert "names of rst/attributes.py" in errors(good | {"columns": ["lane"]})[0] and "unknown source z" in errors([good, good | {"id": "z"}])[0]
    rows = {"id": "b", "why": "x", "keep_rows": True, "kept": "y"}
    assert "no list of rows beside b" in errors(rows)[0] and errors(rows, {("a", "b")}) == []


def test_the_rules_of_the_catalogue_have_the_words_they_had():
    """The simple form reads as it did before there were others."""
    keep = RULE | {"keep": "true", "kept": "slip roads"}
    assert editions.rules({"superseded_by": RULE}, "XX", "traffic") == [RULE] and editions.rules({}, "XX", "traffic") == [] and all(map(editions.simple, (RULE, keep)))
    assert editions.sentence(RULE) == "left out; take `bb` (ten years newer)" and editions.sentence(keep) == "only slip roads; for all else take `bb` (ten years newer)"
    assert editions.sentence(RULE | {"areas": ["CA-NB"]}) == "left out in CA-NB; take `bb` (ten years newer)"


def test_every_list_of_rows_belongs_to_a_rule():
    repo = pathlib.Path(REPO)
    rules = {(r["id"], x["id"]) for p in repo.glob("sources/*.yaml") for r in yaml.safe_load(p.read_text()) or [] for s in [r.get("superseded_by") or []] for x in (s if isinstance(s, list) else [s]) if x.get("keep_rows")}
    assert {(k["source"], k["instead"]) for k in editions.read(repo, "keys.csv")} == rules
    for k in editions.read(repo, "keys.csv"):
        assert int(k["rows_kept"]) == sum((r["instead"], r["area"], r["table"]) == (k["instead"], k["area"], k["table"]) for r in editions.read(repo, f"{k['source']}.csv"))


def test_the_key_of_a_list_sees_what_decides_it(tmp_path):
    con, rule = convert.connect(), {"id": "bb", "why": "x", "keep_rows": True, "kept": "y"}
    def key(way="both", kind="null", v="50", other="1"):
        con.execute(f"copy (select 'a' source_record_id, ST_GeomFromText('LINESTRING(0 0, 1 1)') geometry, '{way}' direction, {kind}::varchar road_type, {v}::double speed_limit, {other} speed_limit_max) to '{tmp_path / 'x.parquet'}'")
        return editions.key(con, tmp_path / "x.parquet", rule, "speed_limits")
    assert key() == key(v="60") == key(other="2") and len({key(), key(way="forward"), key(kind="'ramp'"), key(v="null")}) == 4  # another value is no other list
