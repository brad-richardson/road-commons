"""Km by country on the map against km by country in COVERAGE.md.

uv run --no-project --with pyyaml python coverage_map/compare.py [world]

COVERAGE.md adds up the length of the lines in the files and divides by national road statistics; the map asks beside which Overture roads they lie. Writes $COVERAGE_MAP/compare.csv
"""
import csv, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "areas")]
import coverage  # noqa: E402
from rst import places  # noqa: E402

HOME = places.folder("COVERAGE_MAP")


def main(area="world"):
    with open(HOME / f"places-{area}.csv", encoding="utf-8") as f: ours = {r["key"]: r for r in csv.DictReader(f)}
    led, totals = coverage.load(); public = set(json.loads((HOME / "public_records.json").read_text())); out = []
    for t in totals:
        m = ours.get(t["country"])
        if not m: print("not on the map:", t["country"], t["name"], t["km"]); continue
        for theme, letter in (("limits", "l"), ("volumes", "v")):
            real = [r for r in led if r["country"] == t["country"] and r["theme"] == theme and r["class"] in coverage.REAL and r["basis"] == "measured" and r["state"] == "open"]
            km, public_km = sum(int(r["km"] or 0) for r in real), sum(int(r["km"] or 0) for r in real if r["source"] in public)
            out.append(dict(country=t["country"], name=t["name"], theme=theme, statistics_km=int(t["km"]), overture_km=round(float(m["a"])), coverage_md_km=km, of_it_public=public_km, map_km=round(float(m[letter + "a"])), map_filled_km=round(float(m[letter + "x"]))))
    out.sort(key=lambda r: -abs(r["map_km"] - r["coverage_md_km"]))
    with open(HOME / "compare.csv", "w", newline="", encoding="utf-8") as f: w = csv.DictWriter(f, out[0]); w.writeheader(); w.writerows(out)
    for th in ("limits", "volumes"):
        rows = [r for r in out if r["theme"] == th]; s = lambda k: sum(r[k] for r in rows)
        print(f"{th}: statistics {s('statistics_km'):,} km, Overture {s('overture_km'):,}; COVERAGE.md {s('coverage_md_km'):,} ({s('coverage_md_km') / s('statistics_km'):.1%}), of it public {s('of_it_public'):,}; map {s('map_km'):,} ({s('map_km') / s('overture_km'):.1%})")
        for r in rows[:22]: print(f"  {r['name'][:22]:22} stat {r['statistics_km']:>10,} overture {r['overture_km']:>10,} | COVERAGE.md {r['coverage_md_km']:>9,} public {r['of_it_public']:>9,} | map {r['map_km']:>9,} filled {r['map_filled_km']:>8,}")


if __name__ == "__main__": main(*sys.argv[1:])
