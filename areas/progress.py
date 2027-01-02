"""How the coverage grew, day by day: areas/progress.csv and PROGRESS.md, read out of the git history, so no day can be forgotten and none is typed by hand.

uv run python areas/progress.py          say what is missing
uv run python areas/progress.py --write  add the days that are over; days already in the file stay as they are

For each day the last state of COVERAGE.md on the main line counts, with the rules of that day. A figure can fall: areas/progress_notes.csv says why.
Only measured km of open sources, no estimates. The site's own days come from the public repository (its folder in ROAD_COMMONS).
"""
import csv, datetime, io, os, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = pathlib.Path(os.environ.get("ROAD_COMMONS", pathlib.Path.home() / "dev/road-commons"))
COLUMNS = {"limits_km": "Limits, real, open", "limits_rule_km": "Limits, only default or modelled, open", "volumes_km": "Volumes, official, open", "volumes_modelled_km": "Volumes, only modelled, open",
           "surface_km": "Surface, real, open", "surface_rule_km": "Surface, only filled in by a rule, open", "lanes_km": "Lanes, real, open", "lanes_rule_km": "Lanes, only filled in by a rule, open",
           "width_km": "Width, real, open", "width_rule_km": "Width, only filled in by a rule, open"}
HEAD = ["date", "commit", "area", "roads_km", *COLUMNS]
SHOWN = {"limits_km": "Speed limits", "volumes_km": "Traffic volumes", "surface_km": "Surface", "lanes_km": "Lanes", "width_km": "Width"}


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def last_of_day(folder, path, line="HEAD"):
    """{day: commit}: the last commit of each day that changed `path`, on the first-parent line, each in its own time zone."""
    out = {}
    for row in git(folder, "log", "--first-parent", "--reverse", "--format=%cs %h", line, "--", path).splitlines():
        day, commit = row.split()
        out[day] = commit
    return out


def km(cell):
    """The measured km of a cell such as "2,470,346 + 330 s + 49,067 l": the part without a letter. "" where there is none."""
    first = cell.replace("*", "").split(" + ")[0].strip()
    return first.replace(",", "") if re.fullmatch(r"[\d,]+", first) else ""


def by_area(text):
    """{continent or World: {column: km}} from the tables of COVERAGE.md that begin with Continent."""
    out, names = {}, None
    for line in text.splitlines():
        if not line.startswith("|"):
            names = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "Continent": names = cells
        elif names and not set(cells[0]) <= set(":-"):
            row, found = out.setdefault(cells[0].strip("*"), {}), dict(zip(names, cells))
            row["roads_km"] = km(found["Roads, km"])
            row.update({c: km(found[n]) for c, n in COLUMNS.items() if n in found})
    return out


def read(path):
    if not path.exists(): return []
    with open(path, newline="", encoding="utf-8") as f: return list(csv.DictReader(f))


def missing(today, have):
    days = last_of_day(ROOT, "COVERAGE.md")
    return [dict(date=d, commit=c, area=a, **v) for d, c in days.items() if d < today and d not in have for a, v in by_area(git(ROOT, "show", f"{c}:COVERAGE.md")).items()]


def site_days():
    """What the public list held at the end of each day it changed."""
    out = []
    for day, commit in last_of_day(SITE, "docs/sources.csv").items():
        rows = list(csv.DictReader(io.StringIO(git(SITE, "show", f"{commit}:docs/sources.csv").lstrip("\ufeff"))))
        places = {c for r in rows for c in re.findall(r"[A-Z]{2}", r["country_codes"])}
        out.append((day, len(rows), sum(bool(r["our_file"]) for r in rows), len(places)))
    return out


def page(rows, notes, site):
    n = lambda v: f"{int(v):,}" if v else ""
    out = ["# Progress", "", "How much open road data we know of, day by day. Made by `areas/progress.py --write` from the git history, do not edit; all figures, also by continent, are in [areas/progress.csv](areas/progress.csv).", "",
           "Measured km with a real value, open to take today, whole world. It is the catalog, not what can be downloaded yet; that is the second table. An empty cell: not counted yet on that day.", "",
           "| Day | " + " | ".join(SHOWN.values()) + " | Why a figure fell or jumped |", "|---|" + "--:|" * len(SHOWN) + "---|"]
    out += [f"| {r['date']} | " + " | ".join(n(r[c]) for c in SHOWN) + f" | {notes.get(r['date'], '')} |" for r in rows if r["area"] == "World"]
    out += ["", "## On the site", "", "| Day | Data sets listed | To download | Countries and territories |", "|---|--:|--:|--:|", *(f"| {d} | {a} | {b or ''} | {c} |" for d, a, b, c in site)]
    return "\n".join(out) + "\n"


def main(write):
    path, today = ROOT / "areas/progress.csv", datetime.date.today().isoformat()
    rows = read(path)
    new = missing(today, {r["date"] for r in rows})
    if not write:
        print("days to add: " + (", ".join(sorted({r["date"] for r in new})) or "none"))
        return
    rows = sorted(({c: r.get(c, "") for c in HEAD} for r in rows + new), key=lambda r: r["date"])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, HEAD, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    notes = {r["date"]: r["note"] for r in read(ROOT / "areas/progress_notes.csv")}
    (ROOT / "PROGRESS.md").write_text(page(rows, notes, site_days()), encoding="utf-8")
    print(f"{len({r['date'] for r in rows})} days, {len(rows)} rows")


if __name__ == "__main__":
    main("--write" in sys.argv)
