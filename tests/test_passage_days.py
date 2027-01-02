import io, json, zipfile

import duckdb

from rst import passage_days


def report(scp, time, hour, classes=None):
    return {"scp": scp, "name": "Дяково", "nameENG": "Dyakovo", "lat": "42.3", "lon": "23.1", "count15min": 1, **({"classes15min": classes} if classes else {}), "count1Hour": hour, "time": time}


def test_reports_become_days(tmp_path):
    day, folder = io.BytesIO(), tmp_path / "BG"
    folder.mkdir()
    with zipfile.ZipFile(day, "w") as z:
        z.writestr("a.json", "\ufeff" + json.dumps([report(11, "2026-03-05 06:00:00", 100), report(12, "2026-03-05 06:00:00", 7)], indent=4, ensure_ascii=False))
        z.writestr("b.json", json.dumps([report(11, "2026-03-05 18:00:00", 200, {"class1_light": 30, "class4_heavy_2a": 10})]))
        z.writestr("c.json", json.dumps([report(11, "2026-03-05 18:00:00", 200, {"class1_light": 30, "class4_heavy_2a": 10})]))  # the same report once more
    with zipfile.ZipFile(folder / "2026.zip", "w") as z:
        z.writestr("03/", "")
        z.writestr("03/traffic_data_2026-03-05.zip", day.getvalue())
    cfg = {"reports": "2026.zip", "from_days": "select scp, reports, hour_sum, classed, heavy, longest_gap_min from site_days"}
    con = duckdb.connect()
    passage_days.prepare(con, cfg, "BG", folder)
    assert con.execute("select * from raw order by scp").fetchall() == [(11, 2, 300, 40, 10, 720.0, "BG"), (12, 1, 7, 0, 0, 1080.0, "BG")]
    passage_days.check_table(con, cfg, ["BG"], tmp_path, tmp_path)
    assert con.execute("select scp, reports, hour_sum, longest_gap_min from days_again order by scp").fetchall() == [(11, 2, 300, 720.0), (12, 1, 7, 1080.0)]


def test_heavy_buses_are_heavy_and_unknown_is_no_class(tmp_path):
    day, path = io.BytesIO(), tmp_path / "2026.zip"
    with zipfile.ZipFile(day, "w") as z:
        z.writestr("a.json", json.dumps([report(11, "2026-05-05 06:00:00", 100, {"class0_moto": 1, "class2_light_trl": 60, "class3_heavy_12t": 2, "class8_bus_12t": 3, "class9_bus_heavy": 4, "unknown": 30})]))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("traffic_data_2026-05-05.zip", day.getvalue())
    (row,) = passage_days.by_day(path)
    r = dict(zip(passage_days.FIELDS, row))
    assert (r["classed"], r["unknown"], r["heavy"]) == (70, 30, 9)
