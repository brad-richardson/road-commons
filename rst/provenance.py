"""Where every output file came from and on what terms: metadata inside the Parquet files, the papers beside them, dated
copies of the licence pages, and the check that has to pass before anything is published. Nothing here uploads."""
import datetime as dt, hashlib, html, json, pathlib, re, subprocess, urllib.parse, urllib.request, zipfile

import yaml

from . import checked, controls, general_limits, hosting, hpms_jump, license_use, limits, osm_checks, places, robots, safely, sorted_columns
from .convert import connect, lit
from .fetch import fill, placed_by_hand, retrying, write_atomic
from .robots import USER_AGENT, opened

SCHEMA_VERSION = "1.0"  # of the columns and of the metadata keys
SITE = hosting.SITE + "/"
CHANGES = (f"Changed from the original: converted by Road Commons ({SITE}) to a common set of columns, coordinates "
           "given in EPSG:4326 (reprojected where the source uses another system), limits also given in km/h, and quality flags "
           "added. The publisher's own values are kept in the columns ending in _original. The publisher does not endorse this version.")
KEYS = ("source_id", "title", "publisher", "landing_url", "data_url", "retrieved_at", "source_updated", "source_modified",
        "raw_sha256", "raw_sha256_of", "licence", "licence_name", "licence_url", "dataset_terms_url", "attribution",
        "licence_checked_on", "changes", "rst_commit", "schema_version")
FILE_DATES = pathlib.Path(__file__).with_name("file_dates.yaml")
ADDED = ("licence", "retrieved_on")  # columns that carry metadata, not content


SPELLING = {"licence": "license", "licenced": "licensed", "licences": "licenses", "metre": "meter", "metres": "meters", "kilometre": "kilometer", "kilometres": "kilometers", "centre": "center", "centres": "centers",
            "centreline": "centerline", "centrelines": "centerlines", "catalogue": "catalog", "catalogues": "catalogs", "modelled": "modeled", "labelled": "labeled", "colour": "color", "colours": "colors",
            "neighbour": "neighbor", "neighbours": "neighbors", "neighbouring": "neighboring", "neighbourhood": "neighborhood", "judgement": "judgment", "grey": "gray", "analyse": "analyze", "analysed": "analyzed",
            "programme": "program", "organisation": "organization", "organisations": "organizations", "recognised": "recognized", "harmonised": "harmonized", "metalled": "metaled", "travelled": "traveled"}
NOT_OURS = r'"[^"]*"|“[^”]*”|`[^`]*`|https?://\S+|(?:[A-Z][\w-]* )*(?:Open (?:Government|Data) |Data )Licence(?: ?[–—-] ?[A-Z]\w+)*|Licence Ouverte'  # quotations, field names, addresses, names of licences


def american(text):
    """Our own words, for the public: written in British spelling here and there, published in American. Give it no name, title or credit line of a publisher."""
    def word(m):
        w = SPELLING.get(m[0].lower())
        return m[0] if not w else w.upper() if m[0].isupper() else w.capitalize() if m[0][0].isupper() else w
    parts, at = [], 0
    for m in re.finditer(NOT_OURS, text):
        parts += [re.sub(r"[A-Za-z]+", word, text[at:m.start()]), m[0]]
        at = m.end()
    return "".join(parts) + re.sub(r"[A-Za-z]+", word, text[at:])


def config(path):
    """A pipeline's config. One that was written before its data could be had says PREPARED in the comment at the top and gets `prepared`.
    `$RST_DATA/` in it is the folder of the downloads and `$RST_HELD/` the one of the project road-attributes, so that no config names a folder of one computer.
    `${name}` in it is a date of rst/file_dates.yaml, for publishers that put the day of the file into its address.
    `raw_of: <source>` is for a second table of the same files, as one of the farm ways: the downloads, their addresses and the licence pages are those of that source, and stand once."""
    text = filled = path.read_text()
    for name in ("RST_DATA", "RST_HELD"):  # held: read by the project road-attributes, see fetch.py
        folder = str(places.folder(name))
        filled = filled.replace(f"file://${name}/", f"file://{urllib.parse.quote(folder)}/").replace(f"${name}/", f"{folder}/")
    if "${" in filled:
        dates = yaml.safe_load(FILE_DATES.read_text())
        filled = re.sub(r"\$\{(\w+)\}", lambda m: str(dates[m[1]]), filled)
    cfg = yaml.safe_load(filled) | {"prepared": "PREPARED" in re.split(r"(?m)^\w+:", text)[0]}
    if cfg.get("raw_of"):
        if twice := {"fetch", "licence_evidence"} & set(cfg):
            raise ValueError(f"{path.name}: {sorted(twice)} belong in the config of {cfg['raw_of']}")
        first = config(path.with_name(f"{checked.file_name(cfg['raw_of'], f'{path.name}: raw_of')}.yaml"))
        cfg |= {k: first[k] for k in ("fetch", "licence_evidence") if k in first}
    checked.file_name(cfg["id"], f"{path.name}: id")
    for area in cfg.get("areas") or ():
        checked.file_name(area, f"{path.name}: the name of an area")
    return general_limits.switched(cfg)


def raw_folder(cfg, data):
    """Where the source's downloads are: under its own id, or that of the source whose files it reads."""
    return data / "raw" / cfg.get("raw_of", cfg["id"])


def catalogue(repo):
    return {r["id"]: r for p in sorted(repo.glob("sources/*.yaml")) if not p.name.startswith(".")
            for r in yaml.safe_load(p.read_text()) or []}


def area_id(cfg, area):
    """The catalogue id of one area's file: `record` in the area's values, or the source's own."""
    value = (cfg.get("areas") or {}).get(area)
    return value.get("record", cfg["id"]) if isinstance(value, dict) else cfg["id"]


def records_of(cfg, catalogue):
    """(the record that describes the whole source, all its records). With `collection` in the config every area has a record
    of its own, and the whole is the first of them with the fields given there."""
    ids = cfg.get("catalogue_ids") or list(dict.fromkeys(area_id(cfg, a) for a in cfg["areas"]))
    records = [catalogue[i] for i in ids]
    return records[0] | ({"id": cfg["id"]} | cfg["collection"] if cfg.get("collection") else {}), records


def commit(repo):
    """The code's commit, marked when rst/ or pipelines/ differ from it."""
    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()
    return git("rev-parse", "HEAD") + ("+uncommitted" if git("status", "--porcelain", "--", "rst", "pipelines") else "")


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def raw_facts(cfg, folder):
    """URL, time and hash of one area's download. Hashes of paged downloads are worked out once and kept in state.json."""
    path = folder / "state.json"
    s = json.loads(path.read_text())
    names = list(s["files"]) if "files" in s else [f"p{i:05}.csv.gz" for i in range(1, s["pages"] + 1)]
    if not s.get("retrieved_at"):  # downloads from before fetch wrote this down: the time the last file was finished
        s["retrieved_at"] = utc(max((folder / n).stat().st_mtime for n in names))
        write_atomic(path, json.dumps(s).encode())
    if "files" in s:
        first = next(iter(s["files"].values()))
        urls = [f["url"] for f in s["files"].values()]
        digest, of = first["sha256"], names[0]
        extra = {"raw_files": json.dumps([{"name": n, **{k: f[k] for k in ("url", "bytes", "modified", "sha256", "retrieved_at") if k in f}}
                                          for n, f in s["files"].items()])} if len(names) > 1 else {}
    else:
        if not s.get("sha256"):
            each = s["page_sha256"] if len(s.get("page_sha256") or []) == len(names) else [sha256(folder / n) for n in names]  # those kept as they came, or for older fetches what the disk has
            s["sha256"] = hashlib.sha256("".join(f"{h}  {n}\n" for h, n in zip(each, names)).encode()).hexdigest()
            write_atomic(path, json.dumps(s).encode())
        f = cfg["fetch"]
        urls = [s.get("url") or f["url"] + ".csv?" + urllib.parse.urlencode(
            {"$where": f"{f['area_column']}={cfg['areas'][folder.name]} and ({f['where']})"})]
        digest, of, extra = s["sha256"], f"the lines '<sha256>  <name>' of the {len(names)} downloaded pages", {}
    return {"data_url": urls[0], "retrieved_at": s["retrieved_at"], "source_modified": s["source_modified"] or "not given",
            "raw_sha256": digest, "raw_sha256_of": of, **extra}


def files_sha256(files):
    """One hash over all raw files of an area, whatever their order. files: [(name, SHA-256)]; empty if one has none. For a download in pages it is the hash that raw_facts() calls raw_sha256."""
    return hashlib.sha256("".join(sorted((f"{h}  {n}\n" for n, h in files), key=lambda x: x.partition("  ")[2])).encode()).hexdigest() if files and all(h for _, h in files) else ""


def raw_files_sha256(meta):
    """The same for a converted table, from its metadata."""
    if not meta.get("raw_sha256") or meta.get("raw_sha256_of", "").startswith("the lines "):
        return meta.get("raw_sha256") or ""
    return files_sha256([(f["name"], f.get("sha256")) for f in json.loads(meta["raw_files"])] if meta.get("raw_files") else [(meta["raw_sha256_of"], meta["raw_sha256"])])


def utc(timestamp=None):
    t = dt.datetime.now(dt.UTC) if timestamp is None else dt.datetime.fromtimestamp(timestamp, dt.UTC)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def source_facts(cfg, record, repo):
    lic = record["license"]
    return {"source_id": record["id"], "title": record["name"], "publisher": record["publisher"], "landing_url": record["landing_url"],
            "source_updated": str(record["updated"]), "licence": lic["spdx"], "licence_name": lic["name"],
            "licence_url": lic["url"], "dataset_terms_url": lic["dataset_terms_url"], "attribution": lic["attribution"],
            "licence_checked_on": str(lic["read_on"]), "changes": CHANGES, "rst_commit": commit(repo),
            "schema_version": SCHEMA_VERSION}


def file_metadata(cfg, record, repo, raw, area):
    return source_facts(cfg, record, repo) | raw_facts(cfg, raw / area)


def read_metadata(con, path):
    return dict(con.execute(f"select decode(key), decode(value) from parquet_kv_metadata({lit(path)})").fetchall())


def content(con, path, leave_out=ADDED):
    """(columns, rows, hash) of the values and their order, without the columns in leave_out."""
    cols = [(c, t) for c, t, *_ in con.execute(f"describe select * from read_parquet({lit(path)})").fetchall() if c not in leave_out]
    parts = ", ".join(f'ST_AsWKB("{c}")' if t.startswith("GEOMETRY") else f'"{c}"::varchar' if t == "JSON" else f'"{c}"' for c, t in cols)  # in quotes: the index has a column `group`
    n, h = con.execute(f"""select count(*), coalesce(sum(hash(file_row_number, {parts})::hugeint), 0)
        from read_parquet({lit(path)}, file_row_number=true)""").fetchone()
    return [c for c, _ in cols], n, str(h)


def stamp(cfg, record_of, repo, raw, out, areas, tmp):
    """Writes current metadata, and the metadata columns, into files that are already converted. The rows have to come out
    the same, in the same order, or the old file stays."""
    con = connect(tmp)
    con.execute("set preserve_insertion_order=true")
    checks = {}
    for area in areas:
        meta = file_metadata(cfg, record_of(area), repo, raw, area)
        for table in cfg["tables"]:
            path = out / table / f"{area}.parquet"
            cols, rows, before = content(con, path)
            skip, extra = {"geometry", *ADDED}, "" if "extra" in cols else "null::json as extra, "
            if extra and cfg.get("extra"):
                raise SystemExit(f"{path} has no column extra, and the config fills it: convert it again")
            def the_same(new):
                if content(con, new, (*ADDED, "extra") if extra else ADDED) != (cols, rows, before):
                    raise SystemExit(f"{path}: rows changed, nothing replaced; the new file is {new.name}")
            safely.table(con, f"""select {', '.join(c for c in cols if c not in skip)}, {extra}{added_columns(meta)}
                {", ST_SetCRS(geometry, 'EPSG:4326') as geometry" if "geometry" in cols else ""} from read_parquet({lit(path)})""", path, parquet_options(meta), also=the_same)
            checks[f"{table}/{area}.parquet"] = {"rows": rows, "content_hash_before": before, "content_hash_after": before,
                                                "columns_compared": len(cols), "column_added": "extra" if extra else None}
    write_atomic(out / "stamp_check.json", json.dumps(checks, indent=1).encode())
    print(f"{len(checks)} files, {sum(c['rows'] for c in checks.values())} rows: same rows, order and values before and after")


def added_columns(meta):
    return f"{lit(meta['licence'])} as licence, date {lit(meta['retrieved_at'][:10])} as retrieved_on" if meta else \
        "null::varchar as licence, null::date as retrieved_on"


def parquet_options(meta, level=3):
    pairs = ", ".join(f"{k}: {lit(v)}" for k, v in meta.items())
    return f"format parquet, compression zstd, compression_level {level}, row_group_size 50000, kv_metadata {{{pairs}}}"


def words(page):
    """The text of an HTML page or API reply, for finding a phrase in it."""
    page = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


READINGS = "readings.jsonl"  # in <raw>/licence: every reading of every licence page, one line each. Lines are only added


def name_of(e):
    """The name a page has in the config, from an entry of evidence.json. Entries from before 2026-12-24 have it only in the file's name, after the date and "_"."""
    return e.get("name") or e["file"][11:]


def readings(folder):
    """Every reading so far, oldest first. Where the list was not kept yet, it begins with what evidence.json says and with older copies that lie beside it."""
    path, current = folder / READINGS, folder / "evidence.json"
    if path.exists():
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    known = json.loads(current.read_text()) if current.exists() else []
    out = [{"name": name_of(e), "url": e.get("url"), "read_at": e.get("saved_at") or e["file"][:10], "sha256": e["sha256"], "file": e["file"], "found": e.get("says") or [], "missing": []} for e in known]
    listed = {e["file"] for e in known}
    out += [{"name": f.name[11:], "url": None, "read_at": f.name[:10], "sha256": sha256(f), "file": f.name, "note": "an older copy; which words were looked for was not written down"}
            for f in folder.glob("????-??-??_*") if f.name not in listed and f.suffix != ".part"]
    return sorted(out, key=lambda r: r["read_at"])


def keep_reading(folder, history, new):
    """Adds one line. What was there stays as it was."""
    path = folder / READINGS
    before = path.read_bytes() if path.exists() else b"".join(json.dumps(r, ensure_ascii=False).encode() + b"\n" for r in history)
    write_atomic(path, before + json.dumps(new, ensure_ascii=False).encode() + b"\n")
    history.append(new)


def keep_page(folder, history, name, body):
    """The file with this content: the copy we have if the page is the same as the last time and the copy is sound, else a new one. No file is ever written over."""
    digest, last = hashlib.sha256(body).hexdigest(), next((r for r in reversed(history) if r["name"] == name and r.get("sha256")), None)
    if last and last["sha256"] == digest and (path := folder / last["file"]).exists() and sha256(path) == digest:
        return path.name
    today = utc()[:10]
    for file in (f"{today}_{name}", f"{today}_{digest[:8]}_{name}", f"{today}_{utc()[11:19].replace(':', '')}_{digest[:8]}_{name}"):
        if not (folder / file).exists():
            write_atomic(folder / file, body)
            return file
        if sha256(folder / file) == digest:
            return file
    raise SystemExit(f"{folder / file} is there with another content")


def evidence_of(cfg):
    """[(name, entry, area)] of licence_evidence. An entry whose name has a value of the areas in it, such as {code}, stands for one file of each area, and {area} in it is the area; for all others the area is None."""
    out = []
    for name, e in (cfg.get("licence_evidence") or {}).items():
        out += [(fill(name, cfg, a), {k: fill(v.replace("{area}", a), cfg, a) if isinstance(v, str) else v for k, v in e.items()}, a) for a in cfg["areas"]] if "{" in name else [(name, e, None)]
    return out


def from_download(raw, place):
    """(the bytes, their address) of a file inside a zip that was fetched as data: `in_raw: <area>/<zip>#<file>`. The host is not asked again."""
    archive, _, member = place.partition("#")
    area, _, name = archive.partition("/")
    with zipfile.ZipFile(raw / area / name) as z:
        return z.read(member), json.loads((raw / area / "state.json").read_text())["files"][name]["url"] + "#" + member


def save_evidence(cfg, raw, part=None):
    """Reads the pages the licence was read on again and keeps what they said, in <raw>/licence: a copy when the content is new, and a line in readings.jsonl each time, also when a page is gone.
    evidence.json is the last reading at which every page said what it has to. Stops if a page no longer does; the copies and evidence.json of before stay.
    A page that is closed to scripts can have `by_hand: <page>`, `file: file://...` and `read_on: <day>` in place of `url`: the publisher's own file, saved there by a person on that day. Its words are tested like all others.
    A full run reads in two parts: `pages` before the download, so that nothing is taken on new terms, and after it `download`, the publisher's files that lie inside the data (in_raw).
    part can also be a set of names: only these are read (mend.py, for files that a person saved)."""
    folder, saved, bad = raw / "licence", [], []
    robots.decided(cfg, raw)
    folder.mkdir(parents=True, exist_ok=True)
    history = readings(folder)
    before = json.loads((folder / "evidence.json").read_text()) if (folder / "evidence.json").exists() else []
    for name, e, _ in evidence_of(cfg):
        if part and (name not in part if isinstance(part, set) else (part == "download") != bool(e.get("in_raw"))):
            saved += [x for x in before if name_of(x) == name]  # the other part is read before or after this one
            continue
        def once():
            req = urllib.request.Request(e["url"], headers={"User-Agent": USER_AGENT})
            with opened(req, timeout=120) as r:
                return r.read()
        reading = {"name": name, "url": e.get("url") or e.get("by_hand") or e["in_raw"], "read_at": utc()}
        try:
            if e.get("by_hand"):
                body = placed_by_hand(e["by_hand"], e["file"]).read_bytes()
                reading |= {"read_at": f"{dt.date.fromisoformat(str(e['read_on']))}T00:00:00Z", "read_by": "a person"}  # the day it was saved, not that of this run
            else:
                body, reading["url"] = from_download(raw, e["in_raw"]) if e.get("in_raw") else (retrying(once, e["url"]), e["url"])
        except (Exception, SystemExit) as err:  # gone, moved or not answering; placed_by_hand ends the program
            why = (str(err) or type(err).__name__).splitlines()[0][:200]
            keep_reading(folder, history, reading | {"error": why})
            bad.append(f"{reading['url']} cannot be read: {why}")
            continue
        says = [] if name.endswith(".pdf") else e.get("says") or []  # no program here reads a PDF: its sha256 has to do
        text = body.decode(e.get("encoding", "utf-8"), "replace") if says else ""
        missing = [s for s in says if s not in words(text) and s not in text]
        digest = hashlib.sha256(body).hexdigest()
        if e.get("sha256") not in (None, digest):  # for a PDF, whose text is not read here
            missing = ["what it did when its sha256 was written down"]
        last = next((r for r in reversed(history) if r["name"] == name and r.get("sha256") and not r.get("missing")), None)  # the last good one
        if name.endswith(".pdf") and not e.get("sha256") and last and last["sha256"] != digest:
            missing = [f"what it did on {last['read_at'][:10]} (write its new sha256 into the config once it is read)"]
        file = keep_page(folder, history, name, body)
        new = reading | {"sha256": digest, "file": file, "found": [s for s in says if s not in missing], "missing": missing}
        if not e.get("by_hand") or new not in history: keep_reading(folder, history, new)  # nobody read the page again when a run looks at the same saved file
        if missing:
            bad.append(f"{reading['url']} no longer says {missing}; read {folder / file} and correct the catalogue")
        elif last and last["sha256"] != digest:
            print(f"note: {reading['url']} is another page than on {last['read_at'][:10]}; " + ("the words we rest on still stand there" if says else "no words are written down for it, so read it"))
        saved.append({"name": name, "file": file, "url": reading["url"], "saved_at": reading["read_at"], "sha256": digest, "says": e.get("says") or []})
    if bad:
        raise SystemExit("\n".join([*bad, "The data that we hold keep the terms they were taken under. New data wait until the new terms have been read."]))
    write_atomic(folder / "evidence.json", json.dumps(saved, indent=1, ensure_ascii=False).encode())
    print(f"read {len(saved)} licence pages; copies in {folder}")


def terms_since(cfg, raw):
    """(reasons not to publish, remarks) from the last reading of each licence page. Data taken up to the day of the last good reading may stay. For later data nobody knows which terms held, so they may not."""
    folder, bad, notes = raw / "licence", [], []
    history = readings(folder) if folder.exists() else []
    for name, e, _ in evidence_of(cfg):
        mine = [r for r in history if r["name"] == name]
        if e.get("by_hand"):
            notes.append(f"the licence page {name} is closed to scripts; a person read and saved it on {e['read_on']}, and no run reads it again")
        if not mine or not (mine[-1].get("missing") or mine[-1].get("error")):
            continue
        good = next((r["read_at"] for r in reversed(mine) if not (r.get("missing") or r.get("error"))), "")
        what = f"the licence page {name} {'could not be read' if mine[-1].get('error') else 'no longer says what we rest on'}, on {mine[-1]['read_at'][:10]}"
        later = [a for a in cfg["areas"] if (raw / a / "state.json").exists() and (json.loads((raw / a / "state.json").read_text()).get("retrieved_at") or "9")[:10] > good[:10]]
        if later:
            bad.append(f"{what}, and the data of {', '.join(later[:5])}{' and others' * (len(later) > 5)} were taken after it last did ({good[:10] or 'never'}): read the terms again")
        else:
            notes.append(f"{what}; the data were taken before and keep the terms of {good[:10]}. Read the page before anything new is taken")
    return bad, notes


def passed_on(cfg, raw, area=None):
    """{name: saved copy, or None} of the publisher's files that have to go with the data, unchanged: `pass_on: true` in licence_evidence. With `area` those for its tables: files of other areas are left out."""
    folder = raw / "licence"
    saved = json.loads((folder / "evidence.json").read_text()) if (folder / "evidence.json").exists() else []
    return {name: next((folder / e["file"] for e in saved if name_of(e) == name), None)
            for name, e, a in evidence_of(cfg) if e.get("pass_on") and (area is None or a in (None, area))}


def licence_text(record, entries=(), changes=CHANGES):
    """LICENSE.txt of a source. entries: the names of the publisher's files that go with the data. changes: what we did to the data."""
    lic = record["license"]
    conditions = "\n".join(f"- {k}: {american(str(lic[f]))}" for k, f in (("Credit required", "attribution_required"),
        ("Commercial use", "commercial_use"), ("Changes allowed", "derivatives"), ("Share alike", "share_alike"),
        ("Other conditions", "other_conditions"), ("Third parties", "third_party")) if lic.get(f))
    return f"""{record['name']}
{record['publisher']}
{record['landing_url']}

Credit line:
{lic['attribution']}

License: {lic['name']} ({lic['spdx']})
{lic['url']}
Terms read at the publisher on {lic['read_on']}: {lic['dataset_terms_url']}

{conditions}
{"".join(f"- The publisher's metadata, to be passed on unchanged with the data: {n}{chr(10)}" for n in entries)}
{changes}
"""


def describe(cfg, record, records, repo, raw, out):
    """source.json, README.md and LICENSE.txt beside the tables, and the publisher's files that have to go with them."""
    entries = passed_on(cfg, raw)
    if missing := [n for n, p in entries.items() if not p]:
        raise SystemExit(f"{', '.join(missing)}: no saved copy to pass on (run the step evidence)")
    for name, path in entries.items():
        write_atomic(out / name, path.read_bytes())
    con, records = connect(), [record] if cfg.get("collection") else records
    areas = [a for a in cfg["areas"] if (raw / a / "state.json").exists()]
    stats = json.loads((out / "stats.json").read_text())
    files = [{"path": f"{t}/{a}.parquet", "table": t, "area": a, "bytes": p.stat().st_size, "sha256": sha256(p),
              "rows": con.execute(f"select count(*) from read_parquet({lit(p)})").fetchone()[0], "metadata": read_metadata(con, p)}
             for t in cfg["tables"] for a in areas for p in [out / t / f"{a}.parquet"]]
    shared = {k: v for k, v in files[0]["metadata"].items() if k != "geo" and all(f["metadata"].get(k) == v for f in files)}
    for f in files:
        f |= {k: v for k, v in f.pop("metadata").items() if k in KEYS and k not in shared}
    doc = {**source_facts(cfg, record, repo), **shared, "crs": "EPSG:4326", "licence_block": record["license"],
           "evidence": json.loads((raw / "licence/evidence.json").read_text()),
           "coverage": {r["id"]: r.get("coverage_notes") for r in records}, "totals": stats["total"],
           "caveats": {r["id"]: r.get("quality_notes") for r in records}, "validation_problems": stats["problems"], "files": files} \
        | ({"signs_compared": {t: cfg["tables"][t]["signs_compared"] for t in limits.COLUMNS if t in cfg["tables"]}} if set(limits.COLUMNS) & set(cfg["tables"]) else {})
    write_atomic(out / "source.json", json.dumps(doc, indent=1, ensure_ascii=False, default=str).encode())
    lic = record["license"]
    write_atomic(out / "LICENSE.txt", licence_text(record, entries).encode())
    lines = [f"| {t} | {s['rows_all']:,} | {s['ok_rows']:,} | {s['ok_km']:,.0f} | "
             + (f"{s['ok_km_once']:,.0f} |" if "ok_km_once" in s else "not worked out |")
             for t, s in stats["total"].items() if t in cfg["tables"]]
    for s in stats["total"].values():
        if isinstance(s, dict) and s.get("attributes"):
            lines += ["", "| Attribute | Rows with a value | km, each stretch once | without values that look filled in |", "|---|--:|--:|--:|"]
            lines += [f"| {n} | {a['ok_rows']:,.0f} | {a['ok_km_once']:,.0f} | {a['ok_km_not_suspect']:,.0f} |" for n, a in s["attributes"].items()]
    notes = "\n\n".join(f"{r.get('coverage_notes') or ''}\n\n{r.get('quality_notes') or ''}".strip() for r in records)
    warnings = "".join(f"**{w}**\n\n" for t, w in (limits.WARNING | controls.WARNING).items() if t in cfg["tables"])
    compared = "".join(f"`{t}`: {limits.signs_compared(cfg['tables'][t], t, cfg['id'])}\n\n" for t in limits.COLUMNS if t in cfg["tables"])
    write_atomic(out / "README.md", f"""# {record['name']}

{warnings}{record['publisher']}, {record['region']}. Publisher's page: {record['landing_url']}

**Credit:** {lic['attribution']}

**Licence:** [{lic['name']}]({lic['url']}), read on {lic['read_on']} at {lic['dataset_terms_url']}. See `LICENSE.txt`.

{CHANGES}

| Table | Rows | With a value | km, all rows | km, each line once |
|---|--:|--:|--:|--:|
{chr(10).join(lines)}

Publisher's data of {record['updated']}. The files are {"Parquet without lines (the publisher gives none for this table)" if cfg.get("geometry") == "none" else "GeoParquet in EPSG:4326"}, `<table>/<area>.parquet`; `source.json` lists
them with SHA-256, download time and address. The same facts are in each file's own metadata.

## Coverage and caveats

{compared}{notes}
""".encode())
    print(f"wrote source.json, README.md and LICENSE.txt for {len(files)} files")


def undecided(record):
    """Reasons to wait whatever the licence says: somebody has to decide, or nobody has checked the reading of it."""
    lic, out = record["license"], []
    if lic.get("hold"):
        out.append(f"{record['id']} is on hold: {lic['hold']}")
    if str(lic.get("how") or "").startswith("first reading only"):
        out.append(f"{record['id']}: the licence has had a first reading only. Read it again at {lic.get('dataset_terms_url')} and say in license.how how")
    return out


def licence_problems(record):
    bad, lic = undecided(record), record["license"]
    if lic.get("redistribute") == "share_alike" or lic.get("share_alike") == "yes" or license_use.share_alike(lic.get("spdx"), lic.get("name")):
        bad.append(f"share-alike licence ({lic.get('name')}): such data is not republished (DECISIONS.md, 3). It can go out once the publisher also offers a licence without share-alike")
    elif lic.get("redistribute") != "yes":
        bad.append(f"redistribute is {lic.get('redistribute')!r}, not 'yes'")
    bad += [f"{k} is {lic.get(k)!r}, not 'yes'" for k in ("commercial_use", "derivatives") if lic.get(k) != "yes"]
    bad += [f"license.{k} is empty" for k in ("spdx", "attribution", "read_on", "evidence", "dataset_terms_url") if not lic.get(k)]
    return bad


def local_addresses(folder):
    """Addresses in an area's state.json that nobody else can open."""
    s = json.loads((folder / "state.json").read_text()) if (folder / "state.json").exists() else {}
    return [u for u in [s.get("url"), *(f.get("url") for f in (s.get("files") or {}).values())] if u and u.startswith("file:")]


HELD_TABLES = {  # table: why no source with it may be published. Only the owner takes one out of here
    "restrictions": "limits of height, width, length and weight wait for the owner's yes: a wrong one is dangerous",
    "clearances": "measured heights wait for the owner's yes: they lie above the signed ones",
    "controls": "stop signs, yield signs and signals wait for the owner's yes: a missing row must not be read as `no sign`"}


def publish_problems(cfg, record_of, records, raw, out):
    """(reasons not to publish, remarks). Only looks. record_of(area) is the record that area's files have to agree with."""
    bad, notes = list(dict.fromkeys(b for r in records for b in licence_problems(r))), []
    if cfg.get("prepared"):
        bad.append("prepared, not run on the publisher's data: check it on the real file, then take PREPARED out of the config's first comment")
    bad += [f"{a}: made from a file on this computer, {u}" for a in cfg["areas"] for u in local_addresses(raw / a)]
    bad += [f"the table {t} is not to be published: {why}" for t, why in HELD_TABLES.items() if t in cfg["tables"] or any(p for p in (out / t).glob("*") if not p.name.startswith("._"))]
    from .release import THEMES
    bad += [f"the release tool does not know the table {t} yet (THEMES in rst/release.py)" for t in cfg["tables"] if t not in THEMES]
    closed, others = robots.problems(cfg, raw)
    bad, notes = bad + closed, notes + others
    evidence = raw / "licence/evidence.json"
    saved = json.loads(evidence.read_text()) if evidence.exists() else []
    if not saved:
        bad.append("no dated copy of the licence page (run the step evidence)")
    since, others = terms_since(cfg, raw)
    bad, notes = bad + since, notes + others
    bad += [f"licence evidence {e['file']} is missing or changed" for e in saved
            if not (raw / "licence" / e["file"]).exists() or sha256(raw / "licence" / e["file"]) != e["sha256"]]
    bad += [f"{n} is missing (run the step describe)" for n in ("source.json", "README.md", "LICENSE.txt") if not (out / n).exists()]
    bad += [f"{n}, which has to go with the data unchanged, is missing or changed (run the steps evidence and describe)"
            for n, p in passed_on(cfg, raw).items() if not p or not p.exists() or not (out / n).exists() or sha256(out / n) != sha256(p)]
    listed = {f["path"]: f for f in json.loads((out / "source.json").read_text())["files"]} if (out / "source.json").exists() else {}
    wanted = {f"{t}/{a}.parquet" for t in cfg["tables"] for a in cfg["areas"]}
    there = {f"{p.parent.name}/{p.name}" for p in out.glob("*/*.parquet") if not p.name.startswith("._")}
    bad += [f"{p} is missing" for p in sorted(wanted - there)] + [f"{p} is not in the config" for p in sorted(there - wanted)]
    con, commits = connect(), set()
    for path in sorted(there & wanted):
        meta, lic = read_metadata(con, out / path), record_of(path.split("/")[1].removesuffix(".parquet"))["license"]
        if empty := [k for k in KEYS if not meta.get(k)]:
            bad.append(f"{path}: no metadata for {', '.join(empty)}")
        for key, field in (("licence", "spdx"), ("licence_url", "url"), ("attribution", "attribution"), ("licence_checked_on", "read_on")):
            if meta.get(key) and meta[key] != str(lic.get(field)):
                bad.append(f"{path}: {key} differs from the catalogue (run the step stamp)")
        if cfg.get("geometry") != "none" and not (json.loads(meta.get("geo", "{}")).get("columns", {}).get("geometry", {}).get("crs")):
            bad.append(f"{path}: no GeoParquet CRS")
        if path not in listed or listed[path]["sha256"] != sha256(out / path):
            bad.append(f"{path}: not the file source.json describes (run the step describe)")
        commits.add(meta.get("rst_commit"))
    notes += [f"written by code that was not committed: {c}" for c in sorted(filter(None, commits)) if c.endswith("+uncommitted")]
    if "traffic" in cfg["tables"]:  # only HPMS has a test
        jumps, others = hpms_jump.problems(cfg["id"], [out / "traffic" / f"{a}.parquet" for a in cfg["areas"]], con, raw / "totals.json")
        bad, notes = bad + jumps, notes + others
    columns, others = sorted_columns.problems(cfg["id"], [out / p for p in sorted(there & wanted)], con)
    bad, notes = bad + columns, notes + others
    lines, others = osm_checks.problems(cfg["id"], [out / p for p in sorted(there & wanted)], con)
    bad, notes = bad + lines, notes + others
    notes += dict.fromkeys(f"{k}: {r['license'][k]}" for r in records for k in ("third_party", "other_conditions") if r["license"].get(k))
    return bad, notes
