"""datasets.json of the public repo: one entry for each data set that is here, for each share-alike one that we know of and do not republish (DECISIONS.md, 3), and for each that the site listed until 2026-12-27 without a download (DECISIONS.md, 6). For programs; no page leads to it. Everything comes from the list of the site and from the catalogue; by hand is only not_handed_out.csv: which data sets we name though no edition hands them out, and why, in the words of REASONS. The full reasons are private: the lists of the editions in rst/.

build.py writes it to repo/datasets.json, and release.py copies it beside sources.csv. repo/COLUMNS.template.md explains the fields.
uv run python website/registry.py    prints the share-alike data sets in it, and why each of the other share-alike records is not"""
import csv, functools, json, re

import figures as F
from rst import license_use, provenance

KINDS = {"limits": "speed_limits", "volumes": "traffic_volumes", "observed": "observed_speeds", "attributes": "road_attributes"}  # as the columns of sources.csv begin
IN_RECORDS = {"speed_limit": "speed_limits", "traffic_volume": "traffic_volumes", "observed_speed": "observed_speeds", "road_attribute": "road_attributes"}
REASONS = ("terms_unclear", "data_unclear", "newer_exists")  # repo/COLUMNS.template.md says what they mean. They speak of us and never of the publisher
SIGNED = r"(?i)[?&;](?:[\w.-]*(?:token|signature|secret|password|credential)[\w.-]*|sig|key|api_?key|auth|expires)=|//[^/]*@"  # an address that carries a right of its own


@functools.cache
def catalogue():
    return provenance.catalogue(F.REPO)


def pipeline(i):
    path = F.REPO / f"pipelines/{i}.yaml"
    return provenance.config(path) if path.exists() else None


def why_not(rec, cat):
    """Why a share-alike record is not in the file, or None. The license has to be read twice on the publisher's page of this data, we have to know what the data holds, and it must not be made from OpenStreetMap."""
    lic, how = rec["license"], str(rec["license"].get("how"))
    level = rec["priority"]["level"] if isinstance(rec.get("priority"), dict) else str(rec.get("priority")).split(":")[0].split(" ")[0]
    if lic.get("redistribute") != "share_alike": return "its terms ask for more than share-alike"
    if "OpenStreetMap" in f"{lic.get('third_party')} {rec.get('origin_of_values')}": return "made from OpenStreetMap"
    if lic.get("spdx") not in license_use.licenses(): return "the page names no version of the license"
    if lic.get("hold"): return "on hold"
    if "first reading only" in how or "not the publisher's own page" in how: return "the license was not read twice on the publisher's own page"
    if any(o["id"] != rec["id"] and o["landing_url"] == lic.get("dataset_terms_url") != rec["landing_url"] for o in cat.values()): return "the license stands on the page of other data"
    if rec.get("superseded_by"): return "newer data of the same roads is there"
    if not rec.get("fields") or "login" in str(lic.get("other_conditions")): return "we do not know what it holds"
    if level == "low" and not pipeline(rec["id"]): return "of little use here"


def is_alike(rec):
    return license_use.share_alike(rec["license"].get("spdx"), rec["license"].get("name"))


def left_out():
    """The ids of the share-alike data sets that we name."""
    return sorted(i for i, r in catalogue().items() if is_alike(r) and not why_not(r, catalogue()))


def place(rec):
    """As the list of the site has it: Pergamino, Buenos Aires province, Argentina, and no country after a US state. The catalogue has the country first in some records, and in others not at all."""
    first = rec["id"].split("_")[0]
    country = F.road_totals()[{"uk": "GB"}.get(first, first.upper())]["name"]
    parts = [p for p in rec["region"].split(", ") if p not in ("USA", country) and not re.search(r"\broads\b|\btoll\b", p)]
    return ", ".join([*(reversed(parts) if rec["region"].startswith(country) else parts), *([country] if first != "us" else [])])


def alike_entry(i, online):
    """online: whether the edition online still has it."""
    rec, cfg = catalogue()[i], pipeline(i)
    kinds = [KINDS[F.TABLE[t]] for t in cfg["tables"]] if cfg else [IN_RECORDS[k] for k in rec["kind"]]
    spdx = rec["license"]["spdx"]
    return {"id": i, "place": place(rec), "publisher": rec["publisher"], "title": rec["name"], "kinds": sorted(set(kinds)), "license": {"name": spdx.replace("CC-BY-SA-", "CC BY-SA ").replace("ODbL-", "ODbL "), "link": license_use.licenses()[spdx]["url"]}, "share_alike": True, "page": rec["landing_url"],
            **({"status": "included"} if online else {"status": "not_included", "reason": "share_alike"})}


def set_aside():
    """{id: its row} of not_handed_out.csv. Place and kinds are as the site had them when it listed the data set."""
    with open(F.HERE / "not_handed_out.csv", newline="", encoding="utf-8") as f: rows = list(csv.DictReader(f))
    if bad := [r["id"] for r in rows if r["reason"] not in REASONS or not r["place"] or not set(r["kinds"].split()) <= set(KINDS.values()) or not pipeline(r["id"])] + [r["id"] for r in rows if sum(x["id"] == r["id"] for x in rows) > 1]: raise SystemExit(f"not_handed_out.csv: a wrong row, or twice: {', '.join(bad)}")
    return {r["id"]: r for r in rows}


def aside_entry(i, row):
    rec = provenance.records_of(pipeline(i), catalogue())[0]; lic = rec["license"]
    return {"id": i, "place": row["place"], "publisher": rec["publisher"], "title": rec["name"], "kinds": sorted(row["kinds"].split()), "license": {"name": lic["name"], "link": F.LICENCE_LINK.get(i, lic["url"])}, "share_alike": False, "page": rec["landing_url"], "status": "not_included", "reason": row["reason"]}


def entries(listed, online=()):
    """Sorted by id. listed: the data sets of the site, with the rows that sources.csv has of them (build.list_row); online: the share-alike ones in the edition online, which only editions up to 2026-12-25.0 have."""
    out = [{"id": r["id"], "place": r["place"], "publisher": r["publisher"], "title": r["title"], "kinds": sorted(KINDS[t] for t in s["holds"]), "license": {"name": r["license"], "link": r["license_link"]}, "share_alike": r["share_alike"] == "yes", "page": r["info_page"], "status": "included"} for s, r in listed]
    out += [alike_entry(i, i in online) for i in sorted({*left_out(), *online})]
    out += [aside_entry(i, row) for i, row in set_aside().items()]
    if twice := sorted({x["id"] for x in out if sum(y["id"] == x["id"] for y in out) > 1}): raise SystemExit(f"listed on the site and share-alike or in not_handed_out.csv: {', '.join(twice)}")
    if signed := [f"{x['id']}: {x['page']}" for x in out if re.search(SIGNED, x["page"])]: raise SystemExit("not for datasets.json, because the address carries a key or a signature: " + ", ".join(signed))
    return sorted(out, key=lambda x: x["id"])


def text(listed, online=()):
    """One data set in a line, so that a change shows as the lines that changed."""
    return "[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in entries(listed, online)) + "\n]\n"


if __name__ == "__main__":
    named = left_out()
    for x in (alike_entry(i, False) for i in named): print(x["id"], "|", x["place"], "|", x["publisher"], "|", ", ".join(x["kinds"]), "|", x["license"]["name"], "|", x["page"])
    print(len(named), "data sets")
    for r in catalogue().values():
        if is_alike(r) and (why := why_not(r, catalogue())): print("not:", r["id"], "-", why)
