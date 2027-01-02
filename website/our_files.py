"""The switch for the downloads of our own tables. They are off as long as website/our_files.json is missing.

uv run python website/our_files.py --show    after the upload: reads latest/latest.json and the index that it names, which may hold tables of several editions, asks for every file of a listed source once, and writes our_files.json only if all are there with the right size
uv run python website/our_files.py --hide    removes our_files.json
uv run python website/our_files.py --try <folder>    the same before the upload, for a folder that rst.release built: the files in it are looked at there, those of older editions at their address. release.py refuses it

Then run website/release.py. With the switch on, build.py adds the links in the list, the column `our_file`, and another line at the top of the page and in the README."""
import concurrent.futures as cf, csv, datetime, json, pathlib, sys, urllib.error, urllib.request

import yaml

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from rst import hosting, public_names, release  # noqa: E402

BASE, PATH = hosting.BASE, HERE / "our_files.json"


def ask(url, method="GET"):
    return urllib.request.urlopen(urllib.request.Request(url, method=method, headers={"User-Agent": "road-commons-check/1", "Accept-Encoding": "identity"}), timeout=60)


def fault(f):
    try:
        with ask(f["url"], "HEAD") as r:
            size = r.headers["Content-Length"]
            return "" if f["bytes"] is None or size == str(f["bytes"]) else f"{size} bytes, not {f['bytes']}"
    except Exception as e:
        return f"{type(e).__name__} {e}"


def known_faults(papers, read):
    """{id: {"": what is known of all its tables, "US-CA": what of this state only}} for the sources whose notes differ from state to state, as the files themselves have it. papers: the addresses of their notes; read: gives one of them.
    A source with a file that does not begin with the text of rst/release_papers.yaml is left out, and the page keeps the link: the files online are older than that text."""
    out = {}
    for i, whole in yaml.safe_load((HERE.parent / "rst/release_papers.yaml").read_text(encoding="utf-8"))["whole"].items():
        if not papers.get(i): continue
        with cf.ThreadPoolExecutor(4) as pool:
            notes = {n["area"]: n["known_faults"] or "" for n in pool.map(read, sorted(papers[i]))}
        if other := sorted(a for a, t in notes.items() if not t.startswith(whole["known_faults"])):
            print(f"{i}: the notes in {len(other)} of {len(notes)} regions are not those of rst/release_papers.yaml, so the page links to the notes and does not show them")
            continue
        out[i] = {"": whole["known_faults"], **{a: rest for a, t in sorted(notes.items()) if (rest := t.removeprefix(whole["known_faults"]).strip())}}
    return out


def main():
    if "--hide" in sys.argv:
        return PATH.unlink(missing_ok=True)
    if "--try" in sys.argv:
        folder, checked = pathlib.Path(sys.argv[sys.argv.index("--try") + 1]), None
        latest = public_names.ours(json.loads((folder / "latest/latest.json").read_text(encoding="utf-8")))
        text = (folder / hosting.today(latest["index"]).removeprefix(BASE + "/")).read_text(encoding="utf-8")
    elif "--show" in sys.argv:
        folder, latest = None, public_names.ours(json.load(ask(f"{BASE}/latest/latest.json")))
        with ask(latest["index"]) as r:
            text, checked = r.read().decode("utf-8"), datetime.datetime.now(datetime.UTC).date().isoformat()
    else:
        sys.exit(__doc__)
    import figures as F
    ok, _ = F.included(F.snapshot())
    index = public_names.rows(text.splitlines())
    if latest["edition"] in hosting.BEFORE["editions"]:  # its index has the old address of the same files; a later one with it is stopped below
        latest, index = latest | {k: hosting.today(latest[k]) for k in ("readme", "index")}, [r | {"url": hosting.today(r["url"])} for r in index]
    if not index:
        sys.exit("the index has no files. Nothing was written")
    if [len(index), sum(int(r["bytes"]) for r in index)] != [latest["tables"], latest["bytes"]] or any(latest[x] != f"{BASE}/{latest['edition']}/{f}" for x, f in (("readme", "README.md"), ("index", "index.csv"))):
        sys.exit("latest.json and its index do not fit together. Nothing was written")
    if alike := [r for r in index if release.is_alike(r)]:  # only editions up to release.LAST_ALIKE have them. The page does not list them
        print(f"share-alike, not on the page: {', '.join(sorted({r['id'] for r in alike}))}")
        index = [r for r in index if not release.is_alike(r)]
    shares = sorted({r["id"] for r in alike})  # while there are any, build.py refuses use.html, and datasets.json has them as included
    if strange := sorted({r["id"] for r in index} - set(ok)):
        sys.exit(f"in the release but not listed on the page: {', '.join(strange)}. Nothing was written")
    if wrong := [r["url"] for r in index if r["group"] != release.OPEN or r["url"] != f"{BASE}/{r['path']}" or r["id"] not in r["path"].split("/")]:
        sys.exit(f"not an address we expect: {wrong[:3]}. Nothing was written")
    with open(HERE / "regions.csv", newline="", encoding="utf-8") as f:
        name = {r["code"]: r["name"] for r in csv.DictReader(f)}
    several, files = {i for i in ok if len({r["state"] for r in index if r["id"] == i}) > 1}, {}
    papers, every_paper, has = {}, {}, {}  # the notes beside the tables of a source, with its known problems, of one region and of each; and what a table of road attributes has
    code = lambda r: f'{r["country"]}-{r["state"]}'.upper()
    if nameless := sorted({code(r) for r in index if r["id"] in several and r["state"] != "countrywide" and code(r) not in name}):
        sys.exit(f"no name in regions.csv for {', '.join(nameless)}. Nothing was written")
    for r in sorted(index, key=lambda r: r["path"]):
        every_paper.setdefault(r["id"], set()).add(r["url"].rsplit("/", 1)[0] + "/metadata.json")
        if r["theme"] == "road_attributes": has.setdefault(r["id"], set()).update(json.loads(r["attributes"]))
        papers[r["id"]] = max(papers.get(r["id"], ""), r["url"].rsplit("/", 1)[0] + "/metadata.json", key=lambda u: u[len(BASE):].split("/")[1:2])  # the newest edition's
        files.setdefault(r["id"], []).append({"url": r["url"], "theme": r["theme"], "area": r["country"].upper() if r["state"] == "countrywide" else code(r), "place": r["country_name"] if r["state"] == "countrywide" else name.get(code(r), code(r)), "bytes": int(r["bytes"])})
    every = [f for fs in files.values() for f in fs]
    asked = every + [{"url": u, "bytes": None} for u in (*papers.values(), latest["readme"], latest["index"])]
    if folder:  # what the folder holds is looked at there
        here = lambda f: folder / f["url"].removeprefix(BASE + "/")
        mine = [f for f in asked if f"/{latest['edition']}/" in f["url"]]
        if bad := [f["url"] for f in mine if not here(f).is_file() or f["bytes"] not in (None, here(f).stat().st_size)]:
            sys.exit("\n".join(["not in the folder, or with another size:", *bad[:20], "Nothing was written"]))
        asked = [f for f in asked if f not in mine]
    if asked:
        with cf.ThreadPoolExecutor(4) as pool:
            if bad := [f"{f['url']}: {why}" for f, why in zip(asked, pool.map(fault, asked)) if why]:
                sys.exit("\n".join([*bad, "Nothing was written"]))
    def combined():
        """The path of combined.json, the list of the tables with all rows of one kind (rst/combined.py), and the kinds in it, or (None, []) if the edition has none. Every file that it names is asked for."""
        url = f"{BASE}/{latest['edition']}/combined.json"
        if folder:
            if not here({"url": url}).is_file(): return None, []
            said = json.loads(here({"url": url}).read_text(encoding="utf-8"))
        else:
            try:
                with ask(url) as r: said = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 404: return None, []
                raise
        named = [f for t in said["tables"] for f in t["files"]]
        wrong = [f["url"] for f in named if not here(f).is_file() or here(f).stat().st_size != f["bytes"]] if folder else [f"{f['url']}: {why}" for f in named if (why := fault(f))]
        if public_names.ours(said)["edition"] != latest["edition"] or wrong: sys.exit("\n".join(["combined.json does not fit the edition or its files:", *wrong, "Nothing was written"]))
        return path(url), sorted({t["type"] for t in said["tables"]})
    def notes(url):
        if folder and here({"url": url}).is_file(): return json.loads(here({"url": url}).read_text(encoding="utf-8"))
        with ask(url) as r: return json.load(r)
    editions = sorted({r["path"].split("/")[0] for r in index})
    path = lambda url: url.removeprefix(BASE + "/")
    PATH.write_text(json.dumps({"edition": latest["edition"], "type_column": "type" if "type" in next(csv.reader(text.splitlines())) else "theme", **dict(zip(("combined", "combined_types"), combined())), "readme": path(latest["readme"]), "index": path(latest["index"]), "checked_on": checked, "checked_at": BASE, "alike": shares, "papers": {i: path(u) for i, u in papers.items()},
                                "faults": known_faults(every_paper, notes), "attributes": {i: sorted(x) for i, x in has.items()},
                                "files": {i: [{"path": path(f["url"]), **{k: v for k, v in f.items() if k != "url"}} for f in fs] for i, fs in files.items()}}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(every)} files of {len(files)} sources, {sum(f['bytes'] for f in every) / 1e9:.2f} GB, in {' and '.join(editions)},", "all there" if checked else "only for a look: the new edition was looked at in the folder")


if __name__ == "__main__":
    main()
