"""The two tables of data that we only keep track of: road lines (sources/road_lines.csv) and road furniture (sources/side_finds.csv)."""
import collections, csv, datetime, re

from areas import road_lines
from tests.test_provenance import REPO

SECRET = re.compile(r"[?&#;](token|access_token|api_?key|key|sig|signature|password|auth|x-amz-\w+)=", re.I)
MAIL = re.compile(r"[\w.+-]+@[\w-]+\.\w{2,}")


def doubles(keys):
    return [k for k, n in collections.Counter(keys).items() if n > 1]


def side_finds():
    with open(REPO / "sources/side_finds.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_road_lines_have_the_columns_and_the_words():
    rows, names = road_lines.rows(), road_lines.countries()
    assert len(rows) > 1500 and list(rows[0]) == road_lines.COLUMNS and rows == sorted(rows, key=road_lines.order)
    bad = [r for r in rows if None in r or None in r.values() or r["country"] not in names or not re.match(re.escape(r["country"]) + r"(-[A-Z0-9]{1,3})?(: .+)?$", r["area"])
           or r["geometry"] not in road_lines.GEOMETRY or r["share_alike"] not in road_lines.YESNO or r["status"] not in road_lines.STATUS
           or not all(r[x] for x in ("publisher", "dataset", "license", "seen_in")) or not re.match(r"(sources|handback|areas)/\S+:\d+|BACKLOG\.md:\d+", r["seen_in"])
           or (r["km"] and not float(r["km"]) > 0) or (r["objects"] and not int(r["objects"]) > 0)
           or (r["license_read_on"] and not datetime.date(2026, 1, 1) <= datetime.date.fromisoformat(r["license_read_on"]))]
    assert not bad, bad[:3]


def test_links_have_no_tokens_and_nothing_names_a_mailbox():
    for r in road_lines.rows() + side_finds():
        assert not r["link"] or re.match(r"https?://[^\s/]+\.[^\s]+$", r["link"]) or "holds" in r, r["link"]
        assert not SECRET.search(r["link"]) and not MAIL.search(" ".join(r.values())), r


def test_no_doubles():
    assert not doubles((r["country"], r["area"], r["dataset"].lower(), r["publisher"].lower(), r["link"]) for r in road_lines.rows())
    assert not doubles((r["dataset"].lower(), r["publisher"].lower(), r["area"].lower(), r["link"]) for r in side_finds() if r["dataset"])
    held = {road_lines.address(r["link"]) for r in road_lines.rows() if road_lines.CATALOGUE.match(r["seen_in"])} - {""}
    assert not [r["link"] for r in road_lines.rows() if not road_lines.CATALOGUE.match(r["seen_in"]) and road_lines.address(r["link"]) in held]


def test_side_finds_have_the_columns():
    rows = side_finds()
    assert len(rows) >= 600 and list(rows[0]) == "search,section,dataset,publisher,area,holds,size,licence,link,other".split(",")
    assert not [r for r in rows if None in r or None in r.values() or not any(r[x] for x in ("dataset", "holds", "other"))]


def test_no_road_counts_twice():
    def row(area, km, **more): return dict(dict(country="XX", area=area, km=km, geometry="lines", status="open", share_alike="no", values_from_others="", note=""), **more)
    parts = [row("XX-A: north", "60"), row("XX-A: north", "50"), row("XX-B", "30")]
    assert road_lines.reach(parts) == 90 and road_lines.reach([*parts, row("XX", "100")]) == 100 and road_lines.reach([row("XX", "5", geometry="none")]) == 0
    got = road_lines.count([*parts, row("XX", "7", share_alike="yes"), row("XX", "9", values_from_others="partly OpenStreetMap")])["XX"]
    assert got["open"] == (3, 90) and got["share_alike"] == (1, 7) and got["unclear"] == (1, 9) and got["on map"] is False
