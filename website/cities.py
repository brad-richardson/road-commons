"""Makes website/cities.json, with which the search leads from a large city to the page of its state or country, from the divisions of Overture Maps.

uv run --with pyarrow python website/cities.py    reads the release below from its public bucket, two minutes

{code of the place: "city|city~its name there"}, largest first. All capitals, also of US states; US cities from 100,000 people; elsewhere from 500,000, in China 6 and in India 1.5 million, where a city often takes in its countryside. Seats of a state or province from 450,000, in China from 1 million.
Overture has the people inside the city's border, not in the area around it, so Lille and Geneva are not in the list. check.py stops at more than 15 KB."""
import collections, json, pathlib, re, sys, unicodedata

import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq

HERE = pathlib.Path(__file__).resolve().parent
RELEASE = "2026-12-16.0"  # that of coverage_map/points.py
AT = f"overturemaps-us-west-2/release/{RELEASE}/theme=divisions/type=division"
US, ELSEWHERE, LARGER, SEAT, SEATS = 100_000, 500_000, {"CN": 6_000_000, "IN": 1_500_000}, 450_000, {"CN": 1_000_000, "IN": 1_500_000}
MISSED = {"NZ": "Wellington", "NG": "Lagos", "GQ": "Malabo"}  # the release names no capital of New Zealand, does not call Lagos a city, and has the new capital of Equatorial Guinea
OFFICE = r"^(Communauté urbaine (de |d')|City of |Thành phố )|( City)? (Tehsil|Taluka|District|Municipal Council|Capital|ciudad)$"  # what a name says of the office and not of the city
SAME = {"GB": "UK", "PR": "US-PR", "XG": "PS", "XW": "IL"}  # codes of the site; the last two, Gaza and Jerusalem, have codes of Overture's own, and lead where they led before


def fetch():
    """The rows that may matter: everything large, all capitals of anything, and the countries, which name their capital."""
    from concurrent.futures import ThreadPoolExecutor
    from pyarrow import fs
    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
    paths = [f.path for f in s3.get_file_info(fs.FileSelector(AT)) if f.size]

    def group(at):
        file = pq.ParquetFile(at[0], filesystem=s3)
        t = file.read_row_group(at[1], columns=["id", "subtype", "class", "population", "country", "region", "capital_division_ids", "capital_of_divisions"], use_threads=False)
        seat = pc.greater(pc.fill_null(pc.list_value_length(t["capital_of_divisions"]), 0), 0)
        want = pc.or_(pc.greater_equal(pc.fill_null(t["population"], 0), US), pc.or_(seat, pc.is_in(t["subtype"], value_set=pa.array(["country", "dependency"]))))
        return t.append_column("names", file.read_row_group(at[1], columns=["names"], use_threads=False)["names"]).filter(want) if pc.any(want).as_py() else None
    with ThreadPoolExecutor(4) as pool:
        return pa.concat_tables([t for t in pool.map(group, [(p, g) for p in paths for g in range(pq.ParquetFile(p, filesystem=s3).metadata.num_row_groups)]) if t is not None])


plain = lambda s: re.sub(r"[^\w]", "", "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))).lower()
tidy = lambda s: re.sub(OFFICE, "", re.sub(r"\s+", " ", s or "").strip())
latin = lambda s: all(ord(c) < 0x250 or 0x1E00 <= ord(c) < 0x1F00 or not c.isalpha() for c in s)


def chosen(rows):
    """{code: [(people, names)]}: which cities, in which place, under which names. Rows as dicts of the columns above."""
    capitals, out = {i for r in rows if r["subtype"] in ("country", "dependency") for i in r["capital_division_ids"] or ()}, collections.defaultdict(list)
    for r in rows:
        country, people, of = r["country"], r["population"] or 0, {x["subtype"] for x in r["capital_of_divisions"] or ()}
        if r["subtype"] in ("country", "dependency", "region") or not r["names"]: continue
        english = tidy(dict(r["names"]["common"] or ()).get("en")) or tidy(r["names"]["primary"])
        capital = r["id"] in capitals or bool(of & {"country", "dependency"}) or MISSED.get(country) == english and people >= US
        large = r["subtype"] == "locality" and (r["class"] in ("city", "town") and (people >= US or "region" in of) if country == "US" else r["class"] == "city" and people >= (SEATS.get(country, SEAT) if "region" in of else LARGER.get(country, ELSEWHERE)))
        if not capital and not large: continue
        local = tidy(r["names"]["primary"])
        names = [english] + [local] * (latin(local) and plain(local) != plain(english) and "," not in local)
        code = r["region"] if country == "US" else SAME.get(country, country)
        if not code: sys.exit(f"no state for {english}")
        out[code].append((capital, people, names))
    for code, found in out.items():
        found.sort(key=lambda x: (-x[1], x[2])); seen = set()
        out[code] = [x for x in found if not (plain(x[2][0]) in seen or seen.add(plain(x[2][0])))]
    return out


if __name__ == "__main__":
    out = chosen(fetch().to_pylist())
    (HERE / "cities.json").write_text(json.dumps({k: "|".join("~".join(names).replace("|", " ") for *_, names in v) for k, v in sorted(out.items())}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(sum(map(len, out.values())), "cities,", sum(c for v in out.values() for c, *_ in v), "capitals,", (HERE / "cities.json").stat().st_size, "bytes")
