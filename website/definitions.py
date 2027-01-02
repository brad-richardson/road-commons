"""One public definition per released source: what it is, where it comes from, which field became what, under which license, and how it was checked.

uv run python website/definitions.py            writes website/definitions/<id>.yaml, one for each source with a table of ours in public/sources.csv
uv run python website/definitions.py <id> ...   only these

A trial: git ignores the folder, and no script publishes it. The files are made from pipelines/, sources/ and public/sources.csv, so nothing is written by hand and nothing needs the data disk.
Sources that are not released get none: a public list of unclear licenses would read as an invitation. The search of private_text.py runs over every file before it is written; one finding, and nothing is.
The comments of a pipeline and its test queries stay home, because they may name folders of this computer; what the test compares with is told."""
import csv, pathlib, re, sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent
REPO, FOLDER = HERE.parent, HERE / "definitions"
sys.path[:0] = [str(HERE), str(REPO)]
import private_text  # noqa: E402
from rst import provenance, release  # noqa: E402

HEAD = "# Road Commons, definition of one source. Made by a program from our own configuration; the publisher does not endorse it.\n"


class Text(yaml.SafeDumper):
    """Long texts and SQL in blocks, so that a person can read them."""


Text.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else ">" if len(s) > 110 and s == s.strip() else None))


def released():
    """{id: row of public/sources.csv} of the sources with a table of ours."""
    with open(HERE / "public/sources.csv", newline="", encoding="utf-8-sig") as fh:
        return {r["id"]: r for r in csv.DictReader(fh) if r["our_file"]}


def drop_empty(x):
    if isinstance(x, dict):
        return {k: v for k, y in x.items() if (v := drop_empty(y)) not in (None, "", [], {})}
    return [drop_empty(y) for y in x] if isinstance(x, list) else x


def told(address):
    """An address as the public may read it. An address on this computer means that a person downloaded the file; the signature of a signed link stays home, as in the released tables."""
    if str(address).startswith("file:"):
        return "downloaded by hand from the information page"
    return "a signed link, see the information page" if re.search(release.PRIVATE["key or token"], str(address)) else address


def download(fetch):
    """How the publisher's data is fetched. See told()."""
    out = {"method": fetch["method"], "address": told(fetch.get("url")) if fetch.get("url") else None}
    if files := fetch.get("files"):
        got = {n: u["url"] if isinstance(u, dict) else u for n, u in files.items()} if isinstance(files, dict) else files
        out["files"] = {n: told(u) for n, u in got.items()} if isinstance(got, dict) else got
    if layers := fetch.get("layers"):
        out["layers"] = {n: {k: v[k] for k in ("url", "where", "columns") if v.get(k)} if isinstance(v, dict) else v for n, v in layers.items()} if isinstance(layers, dict) else layers
    return out | {k: fetch.get(k) for k in ("where", "columns", "key")}


def evidence_at(e, cfg):
    """Where the words of a license can be read: the page itself, the page from which a person saved it, or the publisher's download that has the file in it."""
    if at := e.get("url") or e.get("by_hand"): return str(at)
    f = cfg["fetch"]; by_hand = f.get("by_hand")
    return str(by_hand if isinstance(by_hand, str) else next(iter(by_hand.values())) if by_hand else next(iter((f.get("files") or {}).values()), "") if isinstance(f.get("files"), dict) else f.get("url") or "")


def without_notes(text):
    """What a sample was compared with, without the name of our own notes on it."""
    return re.sub(r" in handback/[\w./-]*\w", "", re.sub(r" is in handback/[\w./-]*\w", " was made", text)) if text else text


def joined(cfg, cat):
    """The other downloads that the reading rule opens, {id: record}. A rule that needs one cannot be understood without its name, so an id is allowed for this, if that source is open too."""
    ids = set(re.findall(r"\{dir\}/\.\./\.\./(\w+)/", str(cfg.get("read"))))
    return {i: cat[i] for i in sorted(ids) if cat[i]["license"]["redistribute"] == "yes"}


def counts(expected):
    """The row counts that a new download is compared with, where they are plain numbers."""
    return {theme: int(m[1]) for theme, e in (expected or {}).items() if isinstance(e, dict) and (m := re.fullmatch(r"(?:select )?(\d+)", str(e.get("rows")).strip()))}


def about(text, unlisted):
    """A note of the catalogue without the sentences that name a source which is not on the public list."""
    said = release.notes(text) or ""
    return " ".join(s for s in re.split(r"(?<=[.;])\s+(?=[A-Z])", said) if not any(re.search(rf"\b{re.escape(i)}\b", s) for i in unlisted if i in s))


def plain(fields):
    """A rule that is one fixed word reads as that word, and "every row" needs no rule."""
    for theme in fields.values():
        if isinstance(theme, dict):
            if m := re.fullmatch(r"'([\w ]+)'", str(theme.get("basis"))):
                theme["basis"] = m[1]
            if theme.get("rows_used") == "true":
                del theme["rows_used"]
    return fields


def definition(cfg, rec, row, unlisted=(), others=None, repo=REPO):
    lic, sample = rec["license"], cfg.get("sample") or {}
    return drop_empty({
        "id": cfg["id"], "status": "active", "publisher": row["publisher"], "title": row["title"],
        "place": {"name": row["place"], "country_codes": row["country_codes"].split()}, "information_page": row["info_page"],
        "values": {"kind": row["kind_of_values"], "year": row["data_year"], "origin": row["origin"]},
        "download": download(cfg["fetch"]) | {"format": row["format"], "updated": row["update_frequency"], "last_pulled": row["last_pulled"],
                                                  "also_reads": {i: {"title": r["name"], "publisher": r["publisher"], "information_page": r["landing_url"]} for i, r in (others or {}).items()}},
        "license": {"name": row["license"], "spdx": lic.get("spdx"), "link": row["license_link"], "last_read": row["terms_checked"], "credit": row["credit"], "credit_required": row["credit_required"],
                    "conditions": provenance.american(lic["other_conditions"]) if lic.get("other_conditions") else None,
                    "third_parties": provenance.american(lic["third_party"]) if lic.get("third_party") else None,
                    "evidence": [{"page": a, "says": e.get("says")} for e in (cfg.get("licence_evidence") or {}).values() if isinstance(e, dict) and (a := evidence_at(e, cfg)).startswith("http")]},
        "fields": plain(release.source_fields(cfg, repo)),
        "checks": {"rows_expected": counts(cfg.get("expected")), "random_rows_compared_with": without_notes(sample.get("against")), "lines_at_most_apart_m": sample.get("max_offset_m")},
        "coverage": about(rec.get("coverage_notes"), unlisted), "known_faults": about(rec.get("quality_notes"), unlisted), "our_check": row["our_check"]})


def text_of(d):
    return HEAD + yaml.dump(d, Dumper=Text, sort_keys=False, allow_unicode=True, width=150).replace("pipelines/readings/", "readings/")  # values that a person read from pictures, by their name only


def findings(i, text, unlisted=()):
    """Private text in one definition. The ids of listed sources are public; every other id is a finding."""
    return private_text.find(f"{i}.yaml", text, unlisted)


def made(only=()):
    """({id: text}, findings) for the released sources, or for these."""
    cat = {r["id"]: r for p in sorted((REPO / "sources").glob("*.yaml")) for r in yaml.safe_load(p.read_text(encoding="utf-8")) or []}
    rows, out, bad = released(), {}, []
    if strange := set(only) - rows.keys():
        raise SystemExit(f"not released: {', '.join(sorted(strange))}")
    with open(HERE / "public/sources.csv", newline="", encoding="utf-8-sig") as fh:
        unlisted = sorted(cat.keys() - {r["id"] for r in csv.DictReader(fh)})
    for i in only or rows:
        cfg = provenance.config(REPO / "pipelines" / f"{i}.yaml")
        others = joined(cfg, cat)
        strange = [x for x in unlisted if x not in others]
        out[i] = text_of(definition(cfg, provenance.records_of(cfg, cat)[0], rows[i], strange, others))
        bad += findings(i, out[i], strange)
    return out, bad


def main():
    texts, bad = made(sys.argv[1:])
    if bad:
        raise SystemExit("private text, nothing written:\n" + "\n".join(bad))
    FOLDER.mkdir(exist_ok=True)
    for i, t in texts.items():
        (FOLDER / f"{i}.yaml").write_text(t, encoding="utf-8")
    print(f"{len(texts)} definitions in {FOLDER}")


if __name__ == "__main__":
    main()
