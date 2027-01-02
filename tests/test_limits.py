"""The tables restrictions and clearances: units, flags, what stops a conversion, and that publish-check refuses them."""
import gzip, json, pathlib, zipfile

import pytest

from rst import awv_limits, controls, convert, digiroad_limits, limits, nvdb_limits, provenance, release

REPO = pathlib.Path(__file__).resolve().parent.parent
CFG = {"id": "xx_limits", "fetch": {}, "read": "select * from read_csv('{dir}/p.csv', all_varchar=true)", "columns": {"source_record_id": "id", "direction": "'both'", "geometry": "ST_Point(10, 60)"},
       "tables": {"restrictions": {"signs_compared": {"places": 0, "equal": 0}, "where": "true", "columns": {"kind": "kind", "limit_original": "said", "limit_unit": "unit", "weight_meaning": "means", "vehicles": "who", "basis": "'posted'", "drawn_at": "'sign'"}}}}


def run(tmp_path, rows, cfg=CFG):
    (tmp_path / "p.csv").write_text("\n".join(["id,kind,said,unit,means,who", *(f"{i}," + ",".join(f'"{v}"' if v else "" for v in r) for i, r in enumerate(rows, 1))]) + "\n")
    con = convert.connect()
    convert.convert_area(con, cfg, "XX", tmp_path, tmp_path, {})
    rel = con.execute(f"select * from read_parquet('{tmp_path}/restrictions/XX.parquet')")
    return {r[1]: dict(zip([d[0] for d in rel.description], r)) for r in rel.fetchall()}


def test_the_text_stays_and_the_number_is_in_metres_and_tonnes(tmp_path):
    r = run(tmp_path, [("height", "4,3 m", "m", "", ""), ("height", "430", "cm", "", ""), ("axle_weight", "8000", "kg", "actual", ""), ("height", "14.5", "ft", "", ""), ("weight", "10 T", "t", "permitted", "truck"), ("ban", "", "", "", "truck")])
    assert [(x["limit_original"], x["limit_value"], x["limit_si"], x["limit_si_unit"]) for x in r.values()] and {k: (x["limit_original"], x["limit_value"], x["limit_si"], x["limit_si_unit"]) for k, x in r.items()} == {
        "1": ("4,3 m", 4.3, 4.3, "m"), "2": ("430", 430, 4.3, "m"), "3": ("8000", 8000, 8, "t"), "4": ("14.5", 14.5, 4.4196, "m"), "5": ("10 T", 10, 10, "t"), "6": (None, None, None, None)}
    assert all(x["comparison"] == "greater_than" and x["flags"] == [] for x in r.values())


def test_odd_numbers_are_flagged_and_stay_and_impossible_ones_are_emptied(tmp_path):
    """The publisher's text stays either way, and an emptied number is not one that could not be read."""
    r = run(tmp_path, [("height", "1.4", "m", "", ""), ("height", "13", "m", "", ""), ("weight", "3500", "t", "unknown", ""), ("weight", "3,5/7,5 t", "t", "unknown", ""), ("height", "", "m", "", ""), ("height", "7", "m", "", ""),
                       ("height", "35900.0", "m", "", ""), ("weight", "0", "st", "unknown", "")])
    odd = lambda si, why: (si, why, ["value_doubtful"])
    assert {k: (x["limit_si"], x["doubtful_because"], x["flags"]) for k, x in r.items()} == {"1": odd(1.4, "below_usual"), "2": odd(13, "above_usual"), "3": odd(None, "impossible"), "4": (None, None, ["value_not_read"]),
                                                                                           "5": (None, None, ["value_missing"]), "6": (7, None, []), "7": odd(None, "impossible"), "8": odd(None, "impossible")}
    assert (r["7"]["limit_original"], r["7"]["limit_value"], r["7"]["limit_si_unit"]) == ("35900.0", None, None)


def seen(i, kind, number, verdict, table="restrictions"):
    return {"source_id": "xx_limits", "table": table, "source_record_id": str(i), "kind": kind, "number": str(number), "verdict": verdict, "seen_on": "2024-05-06", "link": "https://example.org/1", "note": ""}


def test_what_somebody_saw_on_the_sign_counts_more_than_the_bounds(tmp_path, monkeypatch):
    """Only while the number is the one that was checked, and an impossible one is emptied whatever the sign says."""
    monkeypatch.setattr(limits, "seen_on_signs", lambda: [seen(1, "weight", 180, "same"), seen(2, "height", 2.3, "lower_number"), seen(3, "axle_weight", 12, "other_kind"), seen(4, "height", 4.4, "same"), seen(5, "height", 370, "lower_number"), seen(6, "height", 13, "same")])
    r = run(tmp_path, [("weight", "180", "t", "actual", ""), ("height", "230", "cm", "", ""), ("axle_weight", "12", "t", "actual", ""), ("height", "4.0", "m", "", ""), ("height", "370", "m", "", ""), ("width", "13", "m", "", "")])
    assert {k: (x["limit_si"], x["doubtful_because"], x["seen_on_sign"], x["flags"]) for k, x in r.items()} == {
        "1": (180, None, "same", []), "2": (2.3, "sign_differs", "lower_number", ["value_doubtful", "sign_is_lower"]), "3": (12, "sign_of_another_kind", "other_kind", ["value_doubtful"]), "4": (4, None, None, []),
        "5": (None, "impossible", "lower_number", ["value_doubtful"]), "6": (13, "above_usual", None, ["value_doubtful"])}
    assert str(r["1"]["seen_on_sign_date"]) == "2024-05-06" and r["1"]["seen_on_sign_link"] == "https://example.org/1" and r["4"]["seen_on_sign_link"] is None
    monkeypatch.setattr(limits, "seen_on_signs", lambda: [seen(1, "height", 35, "same")])
    with pytest.raises(ValueError, match="POSSIBLE is wrong"):
        run(tmp_path, [("height", "35", "m", "", "")])


def test_a_clearance_above_the_plate_is_marked_and_not_called_doubtful(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "seen_on_signs", lambda: [seen(1, "height", 5.2, "lower_number", "clearances")])
    cfg = CFG | {"tables": {"clearances": {"signs_compared": {"places": 1, "equal": 0}, "where": "true", "columns": {"kind": "kind", "clearance_original": "said", "clearance_unit": "unit", "method": "'unknown'", "measured_at": "'unknown'"}}}}
    (tmp_path / "p.csv").write_text("id,kind,said,unit\n1,height,5.2,m\n2,height,5.2,m\n3,height,0,m\n")
    convert.convert_area(con := convert.connect(), cfg, "XX", tmp_path, tmp_path, {})
    assert con.execute(f"select clearance_si, doubtful_because, flags from read_parquet('{tmp_path}/clearances/XX.parquet') order by source_record_id").fetchall() == [
        (5.2, None, ["sign_is_lower"]), (5.2, None, []), (None, "impossible", ["value_doubtful"])]


def test_the_list_of_signs_seen_and_what_every_config_says_about_signs():
    rows = limits.seen_on_signs()
    keys = [(r["source_id"], r["table"], r["source_record_id"]) for r in rows]
    configs = {p.stem: provenance.config(p) for p in (REPO / "pipelines").glob("*.yaml") if any(f"\n  {t}:\n" in p.read_text() for t in limits.COLUMNS)}
    assert len(set(keys)) == len(keys) == 45 and {(s, t) for s, t, _ in keys} <= {(s, t) for s, c in configs.items() for t in c["tables"]}
    said = {(s, t): limits.signs_compared(c["tables"][t], t, s) for s, c in configs.items() for t in c["tables"] if t in limits.COLUMNS}  # raises where a config says nothing
    assert {k for k, v in said.items() if "ever compared" in v} == {("jp_jartic_limits", "restrictions"), ("ru_novgorod_bridge_weight_limits", "restrictions"), ("au_tas_limits", "restrictions"), ("us_ky_bridge_clearances", "clearances"), ("us_fhwa_nbi_2025_clearances", "clearances"), ("us_fhwa_nbi_2025_postings", "restrictions"), ("no_nvdb_height_limits", "clearances")}
    assert "9 places" in said["au_tas_limits", "clearances"] and "5 equal, 4 not" in said["au_tas_limits", "clearances"]
    assert sum(r["source_id"] == "au_tas_limits" and r["verdict"] == "lower_number" for r in rows) == 6
    with pytest.raises(ValueError, match="how many"):
        limits.signs_compared({}, "restrictions", "xx")


def test_the_dutch_road_file_takes_the_number_of_the_sign_only_where_it_rounded_it(tmp_path):
    con, place = convert.connect(), {"height": ("HOOGTEBPV2", "C19"), "weight": ("LASTBPV2", "C21"), "axle_weight": ("ASLASTBPV2", "C20"), "length": ("LENGTEBPV2", "C17")}
    rows = {"height": [(1, "2.8"), (2, "2.5"), (3, "2.3"), (4, "3.8"), (5, "3.0")], "weight": [(6, "30.0")], "axle_weight": [(7, "15.0")], "length": [(8, "10.0")]}
    signs = [(1, "C19", "2.75", 0), (2, "C19", "2.45", 0), (2, "C19", "2.5", 500), (3, "C18", "2.3", 5), (4, "C19", "3.75", 900), (5, "C19", "2.95", 0), (5, "C19", "3.05", 0), (6, "C21", "7.5", 3), (7, "C20", "1.5", 0), (7, "C20", "15", 0), (8, "C17", "10,0", 0)]
    for kind, (name, _) in place.items():
        there = tmp_path / kind / "01-12-2026"; there.mkdir(parents=True)
        con.execute(f"""copy (select * from (values {', '.join(f"({i}, {i}, 0, 100, '{v}', 'verkeersbord C19', 2715, timestamptz '2022-01-01', timestamptz '2022-01-01', ST_GeomFromText('LINESTRING ({100000 + i * 5000} 450000, {100100 + i * 5000} 450000)'))" for i, v in rows[kind])})
            t(id, WVK_ID, VAN, TOT, BEP_WAARDE, BRON, BRON_ID, V_VRKSBRD, BEGINDAT, geom)) to '{there}/WKD_{name}.gpkg' with (format gdal, driver 'GPKG', srs 'EPSG:28992')""")
        with zipfile.ZipFile(tmp_path / f"{kind}.zip", "w") as z:
            z.write(there / f"WKD_{name}.gpkg", f"01-12-2026/WKD_{name}.gpkg")
    with gzip.open(tmp_path / "signs.csv.gz", "wt") as f:
        f.write("id,roadSectionId,rvvCode,blackCode,status,zoneCode,rdX,rdY\n" + "".join(f's{n},{i},{c},"{v}",PLACED,,{100000 + i * 5000},{450000 + off}\n' for n, (i, c, v, off) in enumerate(signs)))
    convert.convert_area(con, provenance.config(REPO / "pipelines/nl_wkd_limits.yaml"), "NL", tmp_path, tmp_path, {})
    said = con.execute(f"select route_id, limit_original, limit_value, extra->>'number_on_sign', extra->>'kind_on_signs', flags from read_parquet('{tmp_path}/restrictions/NL.parquet') order by route_id").fetchall()
    assert said == [("1", "2.8", 2.8, "2.75", None, ["rounded_by_publisher"]), ("2", "2.5", 2.5, None, None, []), ("3", "2.3", 2.3, None, "width", ["number_of_another_kind"]), ("4", "3.8", 3.8, None, None, []),  # the sign is 900 m away
                    ("5", "3.0", 3, None, None, ["signs_have_another_number"]),  # 2.95 or 3.05: nobody knows
                    ("6", "30.0", 30, None, None, ["signs_have_another_number"]), ("7", "15.0", 15, None, None, ["tenth_on_sign"]), ("8", "10.0", 10, None, None, [])]


def test_a_payload_is_not_a_weight(tmp_path):
    r = run(tmp_path, [("payload", "3000", "kg", "", "truck"), ("payload", "3000", "t", "", "truck")])
    assert {k: (x["limit_si"], x["weight_meaning"], x["flags"]) for k, x in r.items()} == {"1": (3, None, []), "2": (None, None, ["value_doubtful"])}
    with pytest.raises(ValueError, match="size with it"):
        run(tmp_path, [("payload", "3", "t", "permitted", "truck")])


@pytest.mark.parametrize("row, says", [(("clearance", "4", "m", "", ""), "kind has to be"), (("height", "4", "t", "", ""), "do not fit"), (("weight", "4", "t", "", ""), "without `weight_meaning`"),
                                       (("height", "4", "m", "actual", ""), "size with it"), (("ban", "", "", "", ""), "ban without")])
def test_what_stops_a_conversion(tmp_path, row, says):
    with pytest.raises(ValueError, match=says):
        run(tmp_path, [row])


@pytest.mark.parametrize("table", ["restrictions", "clearances"])
def test_publish_check_refuses_the_tables_until_brad_says_yes(tmp_path, table):
    """Whatever the license says, for a source that has only this table, for one that has others too, and for a file that the config no longer names. To publish one takes a change of HELD_TABLES, and of this test."""
    record = {"id": "xx", "license": {"redistribute": "yes", "commercial_use": "yes", "derivatives": "yes", "share_alike": "no"}}
    said = f"the table {table} is not to be published"
    for tables in ({table: {}}, {"traffic": {}, table: {}}):
        bad = provenance.publish_problems({"id": "xx", "fetch": {}, "tables": tables, "areas": {}}, lambda area: record, [record], tmp_path / "raw", tmp_path / "out")[0]
        assert any(b.startswith(said) for b in bad)
    (tmp_path / "out" / table).mkdir(parents=True)
    (tmp_path / "out" / table / "XX.parquet").write_bytes(b"")
    bad = provenance.publish_problems({"id": "xx", "fetch": {}, "tables": {"traffic": {}}, "areas": {}}, lambda area: record, [record], tmp_path / "raw", tmp_path / "out")[0]
    assert any(b.startswith(said) for b in bad)
    assert table in provenance.HELD_TABLES and table not in release.THEMES


def test_a_measured_height_has_no_place_among_the_limits():
    """The columns about a sign that was seen say no more than same, lower or higher, and where to look."""
    assert {c for c in limits.COLUMNS["clearances"] if "limit" in c or "sign" in c} == {"seen_on_sign", "seen_on_sign_date", "seen_on_sign_link"} and "measured" not in limits.WORDS["restrictions"]["basis"]
    assert not any(w[0].isdigit() for w in limits.SEEN)
    tables = {i: provenance.config(REPO / f"pipelines/{i}.yaml")["tables"] for i in ("au_tas_limits", "au_qld_structure_clearances")}
    assert "restrictions" not in tables["au_qld_structure_clearances"] and "height" not in tables["au_tas_limits"]["restrictions"]["columns"]["kind"]
    assert all(t["clearances"]["columns"]["method"] == "'unknown'" for t in tables.values())


def sign(i, number, text=None, post=None, face="Trafikk i metreringsretning"):
    props = [{"id": 5530, "verdi": number}, {"id": 1894, "verdi": face}] + ([{"id": 1910, "verdi": text}] if text else [])
    return {"id": i, "metadata": {"startdato": "2020-01-01"}, "egenskaper": props, "relasjoner": {"foreldre": [{"type": {"id": 95}, "vegobjekter": [post]}] if post else []},
            "lokasjon": {"kommuner": [301], "stedfestinger": [{"kortform": "0.5@1", "sideposisjon": "H"}], "geometri": {"wkt": "POINT Z (500000 7000000 NaN)"}}, "vegsegmenter": []}


def test_texts_and_the_other_plates_on_a_norwegian_post(tmp_path):
    texts = {1: "@4,2@", 2: "Høyde 4,4 meter", 3: "@320@6t@", 4: "2•2 m", 5: "Lastebil over 13 m", 6: "T8t", 7: "max høyde: 4.2 M", 8: "H=3,8m", 9: "4,2 m 3,9 m"}
    signs = [sign(i, "320 - Aksellastgrense" if i in (3, 6) else "314 - Høydegrense", t, 100 if i == 1 else 101 if i == 2 else None) for i, t in texts.items()]
    plates = [signs[0], sign(20, "808.313 - Gjelder ikke buss", None, 100), sign(21, "802 - Avstand", "150 m", 100, "Trafikk mot metreringsretning"), sign(22, "362.50 - Fartsgrense 50 km/t", None, 100)]
    posts = [{"id": 100, "relasjoner": {"barn": [{"type": {"id": 96}, "vegobjekter": [1, 20, 21, 22]}]}}]
    for name, objects in {"signs": signs, "posts": posts, "plates": plates}.items():
        (tmp_path / f"{name}.00001.json.gz").write_bytes(gzip.compress(json.dumps({"objekter": objects}).encode()))
    con = convert.connect()
    nvdb_limits.prepare(con, {"fetch": {"layers": {"signs": {}}}}, "NO", tmp_path)
    assert dict(con.execute("select object_id, number_read from raw").fetchall()) == {1: 4.2, 2: 4.4, 3: 6, 4: None, 5: None, 6: 8, 7: 4.2, 8: 3.8, 9: None}
    assert con.execute("select others, signs_on_post, post_ended from raw where object_id in (1, 2) order by object_id").fetchall() == [("808.313 - Gjelder ikke buss", 2, False), (None, 1, True)]


def test_the_warning_stands_where_people_read():
    text = " ".join((REPO / "rst/README.md").read_text().split())
    warnings = limits.WARNING | controls.WARNING
    assert set(warnings) == set(convert.OWN) == set(provenance.HELD_TABLES) and all(w in text for w in warnings.values())


def test_signs_and_bans_of_a_finnish_region(tmp_path):
    con, made = convert.connect(), tmp_path / "made"
    made.mkdir()
    head = "'l1' LINK_ID, '1' KUNTAKOODI, '01.01.2026 00:00:00' MUOKKAUSPV"
    plates = ", ".join(f"{'null' if n > 1 else repr('H24')}::varchar KILPITYYP{n}, {'null' if n > 1 else repr('Kelirikko')}::varchar KILPI_TXT{n}, null::varchar KILPIARVO{n}" for n in range(1, 6))
    tables = {
        "DR_LIIKENNEMERKIT": " union all ".join(f"select {i} ID, {head}, '{t}' TYYPPI, {v} ARVO, {x} PAAMERKTXT, 3 TILA, 1 SIJAINTITR, 4 LIIKSUUNTA, 5.0 SIJAINTI_M, null::varchar ENS_VO_PV, null::varchar VIIM_VO_PV, {plates}, ST_Point(400000, 7000000) geom"
                                                for i, t, v, x in ((1, "C22", "'340'", "null::varchar"), (2, "C22", "null::varchar", "'3,4m'"), (3, "C24", "null::varchar", "'16'"), (4, "C24", "'3'", "'3 t'"), (5, "A1", "'9'", "null::varchar"))),
        "DR_AJONEUVOKOHTAINEN_RAJOITUS": " union all ".join(f"select 7 ID, {head}, {k} KIELL_AJON, null::varchar POIKKEUS, null::varchar VOIM_AIKA, null::varchar VOIM_AIKA_, 0.0 ALKU_M, 9.0 LOPPU_M, 1 VAIK_SUUNT, ST_GeomFromText('LINESTRING (400000 7000000, 400009 7000000)') geom" for k in (4, 4, 13)),
        "DR_LINKKI": "select 'l1' LINK_ID, 'Tie' TIENIMI_SU, null::varchar TIENIMI_RU, 5 TIENUMERO, 2 AJOSUUNTA, 1 HALLINN_LK, 1 TOIMINN_LK, 3 LINKKITYYP, 3 LINK_TILA, 0 SILTA_ALIK, ST_GeomFromText('LINESTRING (400000 7000000, 400009 7000000)') geom"}
    for name, sql in tables.items():
        con.execute(f"copy ({sql}) to '{made}/{name}.shp' with (format gdal, driver 'ESRI Shapefile')")
    with zipfile.ZipFile(tmp_path / "REGION.zip", "w") as z:
        for p in made.iterdir():
            z.write(p, f"PART/{p.name}")
    digiroad_limits.prepare(con, {}, "FI-01", tmp_path)
    assert con.execute("select record_id, kind, said, unit, plates from raw where sign is not null order by 1").fetchall() == [
        ("sign:1", "height", "340", "cm", "H24 Kelirikko"), ("sign:2", "height", "3,4m", "m", "H24 Kelirikko"), ("sign:3", "weight", "16", "t", "H24 Kelirikko"), ("sign:4", "weight", "3", "kg", "H24 Kelirikko")]
    assert con.execute("select record_id, banned, road_name from raw where kind = 'ban' order by 1").fetchall() == [("ban:7:13", 13, "Tie"), ("ban:7:4", 4, "Tie")]  # the row that is there twice counts once


def test_a_dutch_plate_is_read_by_its_words_and_not_only_by_its_type(tmp_path):
    """NDW's type of a plate is not always right: a length under VRIJ, hours under VOOR. The ends of zones and other signs stay out."""
    names = "id,rvvCode,blackCode,zoneCode,status,textSigns,latitude,longitude,bearing,drivingDirection,lastSeenOn,validated,placement,roadName,roadSectionId,countyCode,roadNumber,removedOn,placedOn,expectedRemovedOn,trafficOrderUrl,imageUrl,firstSeenOn"
    rows = [("a", "C19", "3.50", "", "VOOR(300 m)"), ("b", "C7", "", "", "VRIJ(langer dan 10 m);UIT(uitgezonderd bestemmingsverkeer)"), ("c", "C7", "", "ZO", "VOOR(22-06h)"), ("d", "C21", "180", "ZB", "VRIJ()"),
            ("e", "C18", "2.2", "", "TIJD(do 8-14 h)(Th 08:00-14:00);RICH([[route-links]])"), ("f", "C20", "", "", "VRIJ(camerabewaking)"), ("g", "C21", "5", "ZE", ""), ("h", "A1", "50", "", "")]
    with gzip.open(tmp_path / "signs.csv.gz", "wt") as f:
        f.write(names + "\n" + "\n".join(f'{i},{c},{n},{z},PLACED,"{p}",52.1,5.1,90,H,2022-05-27,n,L' + "," * 10 for i, c, n, z, p in rows) + "\n")
    con = convert.connect()
    convert.convert_area(con, provenance.config(REPO / "pipelines/nl_ndw_limit_signs.yaml"), "NL", tmp_path, tmp_path, {})
    said = con.execute(f"select source_record_id, limit_si, exceptions, applies_when, flags from read_parquet('{tmp_path}/restrictions/NL.parquet') order by 1").fetchall()
    assert said == [("a", 3.5, None, None, ["advance_sign"]), ("b", None, "uitgezonderd bestemmingsverkeer", None, ["exceptions_on_plate", "number_on_plate"]), ("c", None, None, "22-06h", ["zone_part_unknown"]),
                    ("d", 180, None, None, ["zone_sign", "plate_not_read", "value_doubtful"]), ("e", 2.2, None, "do 8-14 h = Th 08:00-14:00", ["for_another_road"]), ("f", None, None, None, ["value_missing"])]


@pytest.mark.parametrize("said, number", [("3,80", 3.8), ("3", 3), ("5.,4", 5.4), ("5,3,T", 5.3), ("15,t", 15), ("3m80", 3.8), ("12t5", 12.5), ("2,t,5", 2.5), ("+12m", 12), ("sy-C27 ,2,50", 2.5), ("max. 3t5", 3.5), ("360", 360),
                                          ("t,3,5", None), ("12m,400m", None), ("3m45m", None), ("5,TON,2", None), ("20,,t", None), ("C21_1,5t,t,1,5", None), ("TUNNEL", None), (None, None)])
def test_the_text_of_a_flemish_sign_is_a_number_only_if_it_can_be_read_in_one_way(said, number):
    assert convert.connect().execute(f"select {awv_limits.number('t')} from (select ?::varchar as t)", [said]).fetchone()[0] == number


def test_plates_on_a_flemish_post(tmp_path):
    """The plates of the same view, judged by their words; a view that is only planned stays out, and signs of zones only count as others on the post."""
    signs = [("a", "C29", "3,80", 1), ("b", "GIa", "m,200", 1), ("c", "C23", "", 2), ("d", "GVIIa", "3.5", 2), ("e", "GIV", "UITGEZONDERD,LADEN EN LOSSEN", 2), ("f", "C21", "5", 3), ("g", "GIV", "", 3), ("h", "C21", "5", 4), ("i", "C29-2m60", "", 5), ("i", "C29-2m60", "", 6), ("j", "C3", "", 5)]
    rest = [("k", "XX", "+3t5\nVAN 22u TOT 6u", 3), ("l", "ZC21/", "5", 1)]
    for name, rows in (("signs", signs), ("signs_rest", rest)):
        with gzip.open(tmp_path / f"{name}.00001.csv.gz", "wt") as f:
            f.write("FID,UUID,bordcode,opstelhoogte,opmerkingen,beheerder,datum_plaatsing,parameters,id_opstelling,id_aanzicht,geometry\n" + "".join(f'V.B.{i},{u},{c},,,AWV,01/01/1950,"{p}",9,{v},POINT (163676 202835)\n' for i, (u, c, p, v) in enumerate(rows)))
    with gzip.open(tmp_path / "views.00001.csv.gz", "wt") as f:
        f.write("FID,id_aanzicht,langs_gewestweg,naam_gelinkte_weg,straatnaam,zijde_van_rijweg,ident8,opschrift,afstand,status,wijzigingsdatum,datum_laatste_controle_op_terrein,bron,hoek,type\n"
                + "".join(f"V.O.{v},{v},true,,,RECHTS,N0100002,8,10,{'GEPLAND_NIEUW' if v == 4 else 'ACTUEEL'},22/06/2012,2024-08-18T22:00:00Z,,0.8,\n" for v in range(1, 7)))
    convert.convert_area(con := convert.connect(), provenance.config(REPO / "pipelines/be_vl_limit_signs.yaml"), "BE-VLG", tmp_path, tmp_path, {})
    said = con.execute(f"select source_record_id, kind, limit_si, exceptions, applies_when, flags, road_ref, extra->>'checked_on' from read_parquet('{tmp_path}/restrictions/BE-VLG.parquet') order by 1").fetchall()
    assert [r[:6] for r in said] == [("a", "height", 3.8, None, None, ["advance_sign", "plate_may_belong_to_other_sign"]), ("c", "ban", None, "UITGEZONDERD,LADEN EN LOSSEN", None, ["exceptions_on_plate", "number_on_plate"]),
                                     ("f", "weight", 5, None, "+3t5\nVAN 22u TOT 6u", ["number_on_plate", "plate_not_read"]), ("i:5", "height", 2.6, None, None, []), ("i:6", "height", 2.6, None, None, [])]
    assert {r[6:] for r in said} == {("N10", "2024-08-19")}


def test_a_french_order_bans_what_is_larger_than_its_sizes(tmp_path):
    """DiaLog writes lessThanOrEqualTo beside every size, but its form asks above which weight the ban holds. A row for each size and place, with the exceptions of the whole rule."""
    vehicle = lambda negate, inner, kind="Vehicle": f'<conditions xsi:type="{kind}Condition"><negate>{negate}</negate><vehicleCharacteristics>{inner}</vehicleCharacteristics></conditions>'
    size = lambda name, v: f"<com:x><com:comparisonOperator>lessThanOrEqualTo</com:comparisonOperator><com:{name}>{v}</com:{name}></com:x>"
    place = lambda name, line: f'''<conditions xsi:type="LocationCondition"><locationByOrder xsi:type="loc:LinearLocation"><loc:roadName>{name}</loc:roadName><dx:geoJsonGeometry>{{&quot;type&quot;:&quot;MultiLineString&quot;,&quot;coordinates&quot;:{line}}}</dx:geoJsonGeometry>
        <dx:directionRelativeOnLinearSection>aligned</dx:directionRelativeOnLinearSection></locationByOrder></conditions>'''
    period = lambda start, end="", inner="": f'<conditions xsi:type="ValidityCondition"><com:overallStartTime>{start}T22:00:00+00:00</com:overallStartTime>{end and f"<com:overallEndTime>{end}T22:00:00+00:00</com:overallEndTime>"}{inner}</conditions>'
    rule = lambda *conditions, kind="noEntry": f"<trafficRegulation><accessRestrictionType>{kind}</accessRestrictionType>{''.join(conditions)}</trafficRegulation>"
    hours = "<com:validPeriod><com:startTimeOfPeriod>06:00:00+00:00</com:startTimeOfPeriod><com:endTimeOfPeriod>18:00:00+00:00</com:endTimeOfPeriod><com:applicableDay>monday</com:applicableDay></com:validPeriod>"
    a, b = "[[[2,48],[2.01,48]],[[2,48],[2,48]]]", "[[[3,48],[3.01,48]]]"
    heavy = vehicle("false", "<com:vehicleType>heavyGoodsVehicle</com:vehicleType>" + size("grossVehicleWeight", "7.5"))
    rules = [rule(period("1899-12-29"), place("Rue A", a), kind="other"), rule(period("2020-06-30", inner=hours), place("Rue A", a), place("Rue de l&#039;B", b), heavy, vehicle("true", "<com:vehicleUsage>cityLogistics</com:vehicleUsage>"), vehicle("true", "<x>localResident</x>", "Driver")),
             rule(period("2020-06-30", "2099-01-01"), place("Rue C", b), vehicle("false", size("vehicleHeight", "3.4") + size("vehicleWidth", "2"))), rule(period("2020-06-30", "2021-01-01"), place("Rue D", b), heavy), rule(place("Rue E", b), vehicle("false", "<x>Camping-cars</x>"))]
    ns = " ".join(f'xmlns:{n}="{n}"' for n in ("com", "loc", "dx")) + ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
    (tmp_path / "dialog.xml").write_text(f"<all {ns}><trafficRegulationOrder id=\"o\"><issuingAuthority><com:value>Ville</com:value></issuingAuthority><regulationId>12#o</regulationId>{''.join(rules)}</trafficRegulationOrder></all>")
    (tmp_path / "state.json").write_text('{"retrieved_at": "2026-12-23T02:41:09Z"}')
    convert.convert_area(con := convert.connect(), provenance.config(REPO / "pipelines/fr_dialog_limits.yaml"), "FR", tmp_path, tmp_path, {})
    said = con.execute(f"""select source_record_id, limit_si, comparison, weight_meaning, exceptions, applies_when, valid_from::varchar, valid_to::varchar, flags, road_name, direction, ST_NumGeometries(geometry)
        from read_parquet('{tmp_path}/restrictions/FR.parquet') order by 1""").fetchall()
    weight = ("greater_than", "permitted", "cityLogistics; localResident", "monday 06:00-18:00 UTC", "2020-07-01", None, ["exceptions_in_order"])
    both = ("greater_than", None, None, None, "2020-07-01", "2099-01-01", ["several_limits_in_one_rule", "temporary"], "Rue C", "forward", 1)
    assert said == [("o:2:1:weight", 7.5, *weight, "Rue A", "forward", 1), ("o:2:2:weight", 7.5, *weight, "Rue de l'B", "forward", 1), ("o:3:1:height", 3.4, *both), ("o:3:1:width", 2, *both)]


def test_limits_by_road_and_kilometer_have_no_column_geometry(tmp_path):
    """`geometry: none`, as in the order of Novgorod: an empty column would be read back as BLOB and stop the counting."""
    cfg = CFG | {"geometry": "none", "columns": {"source_record_id": "id", "direction": "'unknown'", "road_name": "'A - B'", "route_from": "2.165"}}
    r = run(tmp_path, [("weight", "18", "t", "actual", "")], cfg)
    assert "geometry" not in r["1"] and (r["1"]["limit_si"], r["1"]["flags"], r["1"]["route_from"]) == (18, ["geometry_missing"], 2.165)
    s = limits.stats(convert.connect(), tmp_path / "restrictions/XX.parquet", "restrictions", drawn=False)
    assert (s["rows_all"], s["bad_geometry"]) == (1, 0) and limits.problems("XX", s, 1) == []


def test_rows_without_a_place_have_to_be_as_many_as_the_config_says():
    s = {"rows_all": 5, "distinct_ids": 5, "bad_geometry": 2}
    assert limits.problems("FR", s, 5, 2) == [] and "2 missing" in limits.problems("FR", s, 5)[0] and "expected 3" in limits.problems("FR", s, 5, 3)[0]
