"""uv run python -m rst.hpms_jump us_fhwa_hpms_2025            compares the volumes of a release of HPMS with the year before and prints what jumps
uv run python -m rst.hpms_jump us_fhwa_hpms_2025 --write    keeps its numbers in hpms_jump.csv, for the release after it

Volumes that a state bought from a company do not say so in the federal file. They show in one way: from one year to the next nearly all small roads have a volume, each road its own
(an average for a group of roads stands on many), and most of them carry the same date. So it was in Puerto Rico: 3,850 rows of local roads in 2024, 207,190 in 2025.

For each state and class of small roads there are three signs:
- a jump: the km with a volume are at least TIMES as many as the year before, and at least LEAST_KM more
- single values: at least SINGLE of the km do not have a value given to a group of roads (rst/grouped.py)
- all at once: at least ONE_DAY of them have the same date while the state's large roads do not (Indiana and Idaho give one date to every road, so there it says nothing), or at least ALL of the state's km of that class have a volume
All three stop the source in publish-check, and so in a release, until the rows are left out in release_known.yaml (`leave_out` with `rows`; those are not counted here), or their origin was found and stands there
under `volume_jumps`: {source, area, class, reason}. A jump without the other two is a remark: ask the state, but do not stop.
It finds a sudden jump, not a purchase of long standing, and proves nothing about where values come from."""
import csv, json, pathlib, re, sys

from . import rules_file

REPO = pathlib.Path(__file__).resolve().parent.parent
FILE = pathlib.Path(__file__).with_suffix(".csv")  # release, state, class, rows, values, km: 2024 from the publisher's interface (2026-12-22), later ones from our tables
CLASSES = ("minor_arterial", "major_collector", "minor_collector", "local")
LARGE = ("interstate", "other_freeway_expressway", "other_principal_arterial")
TIMES, LEAST_KM, SINGLE, ONE_DAY, ALL = 3, 500, 0.5, 0.5, 0.8


def release_of(source):
    m = re.fullmatch(r"us_fhwa_hpms_(\d{4})(_traffic)?", source)
    return int(m[1]) if m else None


def before(release, file=FILE):
    """{(state, class): km} of that release."""
    with open(file, newline="", encoding="utf-8") as fh:
        return {(r["state"], r["class"]): float(r["km"]) for r in csv.DictReader(fh) if int(r["release"]) == release}


def measure(con, files, without="false"):
    """[{state, class, rows, values, km, single, one_day, large_one_day}] of converted tables. without: SQL for rows that a release leaves out."""
    tables = ", ".join("'" + str(f).replace("'", "''") + "'" for f in files)
    cur = con.execute(f"""with every as (select area as state, functional_class as class, aadt, measured_date as d, length_source_m / 1000 as km, list_contains(flags, 'given_to_group') as grouped
          from read_parquet([{tables}], union_by_name=true) where aadt is not null and functional_class in {CLASSES + LARGE} and not coalesce(({without}), false)),
        t as (from every where class in {CLASSES}),
        large as (select state, max(km) / sum(km) as one_day from (select state, sum(km) as km from every where class in {LARGE} group by state, d) group by state),
        days as (select state, class, max(km) as km from (select state, class, sum(km) as km from t where d is not null group by state, class, d) group by all)
        select t.state, t.class, count(*) as rows, count(distinct aadt) as "values", round(sum(t.km), 1) as km, sum(t.km) filter (not grouped) / sum(t.km) as single, any_value(days.km) / sum(t.km) as one_day, any_value(large.one_day) as large_one_day
        from t left join days using (state, class) left join large using (state) group by all order by 1, 2""")
    names = [c[0] for c in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def lengths(totals):
    """{(state, class): km of all roads of the class, with or without a volume}, from the publisher's own sums in raw/<source>/totals.json."""
    if not totals or not pathlib.Path(totals).exists():
        return {}
    names = dict(zip("4567", CLASSES))
    return {(r["area"], names[r["class"]]): r["length"] * 1.609344 for r in json.loads(pathlib.Path(totals).read_text())["rows"] if r["class"] in names}


def findings(now, old, whole=None):
    """[(row, km before, certain)]: certain if all three signs are there. whole: what `lengths` gives."""
    out = []
    for r in now:
        key = r["state"], r["class"]
        if r["km"] >= TIMES * old.get(key, 0) and r["km"] - old.get(key, 0) >= LEAST_KM:
            at_once = (r["one_day"] or 0) >= ONE_DAY and (r["large_one_day"] or 0) < ONE_DAY
            covered = r["km"] / whole[key] if (whole or {}).get(key) else 0
            out.append((r | {"covered": covered}, old.get(key, 0), (r["single"] or 0) >= SINGLE and (at_once or covered >= ALL)))
    return out


def left_out(source, repo=REPO):
    """SQL for the volumes of a source that a release leaves out."""
    known = rules_file.read(repo / "rst/release_known.yaml").get("leave_out") or []
    return " or ".join([f"(area = '{k['area']}' and ({k.get('rows') or 'true'}))" for k in known if k["source"] == source and k["theme"] == "traffic"] + ["false"])


def problems(source, files, con, totals=None, repo=REPO, file=FILE):
    """(reasons not to publish, remarks) for a release of HPMS; nothing for any other source and for the oldest release, which has no year before."""
    release = release_of(source)
    with open(file, newline="", encoding="utf-8") as fh:
        oldest = min(int(r["release"]) for r in csv.DictReader(fh))
    files = [f for f in files if pathlib.Path(f).exists()]
    if release is None or release <= oldest or not files:
        return [], []
    if not (old := before(release - 1, file)):
        return [f"no numbers of HPMS {release - 1} in {file.name} to compare with: run rst.hpms_jump on it with --write"], []
    explained = {(k["area"], k["class"]) for k in rules_file.read(repo / "rst/release_known.yaml").get("volume_jumps") or [] if k["source"] == source and k["reason"]}
    bad, notes = [], []
    for r, km, certain in findings(measure(con, files, left_out(source, repo)), old, lengths(totals)):
        text = (f"{r['state']} {r['class']}: volumes on {r['km']:,.0f} km, {km:,.0f} km the year before; {r['single']:.0%} of the km have a value of their own, {r['one_day'] or 0:.0%} have one date "
                f"({r['large_one_day'] or 0:.0%} of the large roads do), and {r['covered']:.0%} of the state's km of this class are covered")
        if (r["state"], r["class"]) in explained:
            notes.append(f"{text}; explained in release_known.yaml")
        elif certain:
            bad.append(f"volumes jump, find out where they come from (rst/hpms_jump.py): {text}")
        else:
            notes.append(f"volumes jump, but not with all signs of bought ones: {text}")
    return bad, notes


if __name__ == "__main__":
    from . import places
    from .convert import connect
    source = sys.argv[1]
    data = places.folder("RST_DATA")
    files = sorted((data / "out" / source / "traffic").glob("US-*.parquet"))
    con = connect()
    if "--write" in sys.argv:
        with open(FILE, newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if int(r["release"]) != release_of(source)]
        rows += [{"release": release_of(source), **{k: r[k] for k in ("state", "class", "rows", "values", "km")}} for r in measure(con, files, left_out(source))]  # without them, so that the same rows are found again next year
        with open(FILE, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, ("release", "state", "class", "rows", "values", "km"), lineterminator="\n")
            w.writeheader(), w.writerows(sorted(rows, key=lambda r: (int(r["release"]), r["state"], CLASSES.index(r["class"]))))
    bad, notes = problems(source, files, con, data / "raw" / source / "totals.json")
    print("\n".join([*(f"STOP: {b}" for b in bad), *(f"note: {n}" for n in notes)]) or "nothing jumps")
    sys.exit(bool(bad))
