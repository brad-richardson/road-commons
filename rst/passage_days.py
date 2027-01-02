"""Converter for counts that come as one report of all sites every quarter of an hour: JSON files in a zip for each day, in a zip for the year (Bulgaria's toll system).

`reports: 2026.zip` names the outer zip. It becomes the temp table `site_days`, one row a site and day (of the file's clock, UTC): the number of reports, the sum of their counts of
the last hour, the vehicles with a class, those the file calls `unknown`, the heavy ones (classes 3 to 9), and the longest time without a report, with the day's two ends. `from_days` is the SQL that makes the rows of it;
`read` is only a stand-in: `select 1`. For `expected` and `sample` the same files are read again without a JSON reader, as the table `days_again`.
"""
import csv, datetime, io, json, pathlib, re, tempfile, zipfile

from .convert import lit, place

FIELDS = ("day", "scp", "name", "name_en", "lat", "lon", "reports", "hour_sum", "classed", "unknown", "heavy", "longest_gap_min")
TEXT = re.compile(rb'"scp":\s*(\d+),.*?"lat":\s*"([^"]*)",\s*"lon":\s*"([^"]*)",.*?"count1Hour":\s*(\d+),.*?"time":\s*"([^"]+)"', re.S)


def days(path):
    """The day and the contents of its reports, day after day."""
    with zipfile.ZipFile(path) as year:
        for name in sorted(n for n in year.namelist() if n.endswith(".zip")):
            with zipfile.ZipFile(io.BytesIO(year.read(name))) as day:
                yield re.search(r"\d{4}-\d\d-\d\d", name)[0], [day.read(n) for n in day.namelist() if n.endswith(".json")]


def longest_gap(day, times):
    """Minutes; times as the file writes them."""
    start = datetime.datetime.fromisoformat(day)
    points = [start, *sorted(map(datetime.datetime.fromisoformat, times)), start + datetime.timedelta(days=1)]
    return round(max((b - a).total_seconds() for a, b in zip(points, points[1:])) / 60, 1)


def by_day(path):
    for day, bodies in days(path):
        sites = {}
        for body in bodies:
            for r in json.loads(body.decode("utf-8-sig")):
                sites.setdefault(r["scp"], {})[r["time"]] = r  # one report a site and time
        for scp, reports in sites.items():
            first, classes = next(iter(reports.values())), [r["classes15min"] for r in reports.values() if r.get("classes15min")]
            yield (day, scp, first["name"], first["nameENG"], first["lat"], first["lon"], len(reports), sum(r["count1Hour"] for r in reports.values()),
                   sum(n for c in classes for k, n in c.items() if k.startswith("class")), sum(c.get("unknown", 0) for c in classes), sum(n for c in classes for k, n in c.items() if re.match(r"class[3-9]_", k)), longest_gap(day, reports))


def by_day_again(path):
    for day, bodies in days(path):
        sites = {}
        for scp, lat, lon, count, time in (m for body in bodies for m in TEXT.findall(body)):
            sites.setdefault((scp, lat.decode(), lon.decode()), {})[time] = int(count)
        for (scp, lat, lon), reports in sites.items():
            yield day, int(scp), lat, lon, len(reports), sum(reports.values()), longest_gap(day, [t.decode() for t in reports])


def table(con, name, fields, rows):
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "days.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(fields)
            w.writerows(rows)
        con.execute(f"create or replace temp table {name} as select * from read_csv({lit(path)}, header=true, sample_size=-1, types={{'day': 'DATE'}})")


def prepare(con, cfg, area, folder):
    table(con, "site_days", FIELDS, by_day(pathlib.Path(folder) / cfg["reports"]))
    con.execute(f"create or replace temp view raw as select *, {lit(area)} as area from ({place(cfg['from_days'], cfg, area, folder)})")


def check_table(con, cfg, areas, raw, tmp):
    if not con.execute("select count(*) from duckdb_tables() where table_name = 'days_again'").fetchone()[0]:
        table(con, "days_again", ("day", "scp", "lat", "lon", "reports", "hour_sum", "longest_gap_min"), by_day_again(raw / areas[0] / cfg["reports"]))
