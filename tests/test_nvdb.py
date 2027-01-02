import gzip, json

from rst import convert, nvdb


def piece(link, wkt, side="MED", only=None, lanes=("1", "2"), category="F", metres=100, way="Enkel bilveg"):
    return {"veglenkesekvensid": link, "startposisjon": 0.0, "lengde": metres, "retning": side, "feltoversikt": list(lanes), "typeVeg": way,
            "kommune": 301, "fylke": 3, "geometri": {"wkt": f"LINESTRING Z ({wkt})"}, **({"kjørefelt": only} if only else {}),
            "vegsystemreferanse": {"vegsystem": {"vegkategori": category, "fase": "V", "nummer": link}, "kortform": f"{category}V{link}"}}


def road_object(number, *pieces, value=60):
    return {"id": number, "metadata": {"startdato": "2020-01-01"}, "egenskaper": [{"id": 2021, "verdi": value}],
            "lokasjon": {"stedfestinger": [{"kortform": f"0.0-1.0@{p['veglenkesekvensid']}"} for p in pieces], "adresser": [{"navn": "Storgata"}]},
            "vegsegmenter": list(pieces)}


def test_pieces_become_one_row_that_runs_with_its_traffic(tmp_path):
    east, west = "500000 7000000 1, 500100 7000000 NaN", "500100 7000000 1, 500000 7000000 1"
    objects = [
        road_object(1, piece(1, east), piece(2, "500100 7000000 1, 500130 7000000 1", category="K", metres=30)),
        road_object(2, piece(1, east, only=["2"])),                           # even lane: against the link, which runs east
        road_object(3, piece(1, west, side="MOT", only=["1", "3"])),          # odd lanes: along the link, though it is drawn the other way
        road_object(4, piece(1, west, side="MOT", only=["2", "2V1"])),
        road_object(5, piece(1, west, side="MOT")),                           # both sides: left as it is drawn
        road_object(6, piece(1, east, lanes=["2"], way="Rampe")),             # a one-way road
        road_object(7),                                                       # an object without a place on the network
        road_object(8, piece(1, east, lanes=[]))]                             # a road link without lane codes
    (tmp_path / "limits.00001.json.gz").write_bytes(gzip.compress(json.dumps({"objekter": objects}).encode()))
    (tmp_path / "._limits.00001.json.gz").write_bytes(b"what macOS leaves on such a disk")
    con = convert.connect()
    nvdb.prepare(con, {"properties": {"limit_kmh": 2021, "remark": 13170}}, "NO", tmp_path)
    rows = {r[0]: r[1:] for r in con.execute("""select object_id, one_side, case when ST_IsEmpty(geom) or geom is null then null when
        ST_X(ST_StartPoint(geom)) < ST_X(ST_EndPoint(geom)) then 'east' else 'west' end, length_m, category, by_category::varchar, limit_kmh from raw""").fetchall()}
    assert rows[1] == (False, "east", 130, "F", '{"F":100.0,"K":30.0}', "60")
    assert {n: rows[n][:2] for n in range(2, 7)} == {2: (True, "west"), 3: (True, "east"), 4: (True, "west"), 5: (False, "west"), 6: (True, "west")}
    assert rows[7] == (None, None, None, None, None, "60")
    assert dict(con.execute("select object_id, lanes_both_ways from raw where object_id in (1, 6, 7, 8)").fetchall()) == {1: True, 6: False, 7: None, 8: False}  # 8: a road without lane codes says nothing
    assert con.execute("select area, remark, road_names, placements from raw where object_id = 2").fetchone() == ("NO", None, ["Storgata"], ["0.0-1.0@1"])
    convert.line_overlaps(con, "select object_id id, limit_kmh value, geom geometry from raw")  # as for `other_limits`: count_rows reads `raw` after it
    assert con.execute("select count(*) from raw").fetchone() == (8,)
