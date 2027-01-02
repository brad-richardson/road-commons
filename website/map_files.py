"""Brings the coverage map into the site, after coverage_map/assemble.py.

uv run python website/map_files.py [name]      copies the files and says what to upload. name: the tiles in $COVERAGE_MAP/page, or else coverage.pmtiles
uv run python website/map_files.py --figures <folder>    only the names, km and sources by place, from a folder with coverage.json, strokes.json and the same tiles that are online
uv run python website/map_files.py --sources    before the map is made, after snapshot.py: writes the lists that coverage_map/ reads. public_ids.json: what the map may draw, which is every source on the page but those that areas/ marks as blocked; public_records.json: their records
uv run python website/map_files.py --streets <folder>    single roads: the files of street_map/join.py and ground.py, a folder with streets.json. Copies streets.js, writes the names to map_files.json and says what to upload. --part takes files that hold only a part of the world, for a look on this computer
uv run python website/map_files.py --no-streets          takes them out again
uv run python website/map_files.py --check     after the upload: fetches the tiles from their address and compares all of it. release.py only looks at a part, but stops if they are not there

Copies the module and MapLibre from $COVERAGE_MAP/page to public/coverage/, and the names, places and km by place from coverage.json. The site has no other count of its own: one_count() in figures.py takes its figures from `km`,
but for the few places of own_length.yaml. An attribute that only the map has is left out as long as the map draws it from a source that is not on the public list. The tiles are too big for the site. This writes their name to map_files.json, the one setting for it; the address in front of it comes from rst/hosting.yaml;
the file has to be uploaded there, readable from other sites. Until it is there, the Map view shows the outlines. The name has a part of the hash, so a new file never meets an old one in a cache."""
import gzip, hashlib, json, pathlib, shutil, struct, sys, urllib.error, urllib.request

import figures
from rst import hosting, places

HERE = pathlib.Path(__file__).resolve().parent
FROM, TO = places.folder("COVERAGE_MAP") / "page", HERE / "public/coverage"
FOLDER, SITE = hosting.BASE + "/map/", hosting.SITE
LIB = ("maplibre-gl.mjs", "maplibre-gl-worker.mjs", "maplibre-gl.css", "maplibre-LICENSE.txt", "pmtiles.js")


def setting():
    """The name, size and hash in map_files.json, and `tiles`, the address that belongs to the name. `streets`, if single roads are part of the site: the same of their list, the `files` beside it, and `at`, the address of the list."""
    file = json.loads((HERE / "map_files.json").read_text(encoding="utf-8"))
    return file | {"tiles": FOLDER + file["name"]} | ({"streets": file["streets"] | {"at": FOLDER + file["streets"]["name"]}} if "streets" in file else {})


def tiles_in(folder):
    """The tiles of map_files.json on this disk, under their own name or as coverage.pmtiles. None if they are not there."""
    want = setting()
    return next((p for p in (folder / want["name"], folder / "coverage.pmtiles") if p.exists() and p.stat().st_size == want["bytes"]), None)


def ask(url, **headers):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "road-commons-check/1", "Accept-Encoding": "identity", "Origin": SITE, **headers}), timeout=60)


def streets_in(folder, part=False):
    """What map_files.json keeps of the files for single roads. Stops if one is missing or another one than streets.json says."""
    about, told = folder / "streets.json", json.loads((folder / "streets.json").read_text(encoding="utf-8")); files = [*told["files"], *told.get("ground", {}).get("files", [])]
    wrong = [f["name"] for f in files if not (folder / f["name"]).is_file() or (folder / f["name"]).stat().st_size != f["bytes"] or digest(open(folder / f["name"], "rb")) != f["sha256"]]
    if wrong: raise SystemExit(f"not as streets.json says: {', '.join(wrong)}. Nothing was written")
    if not part and not (told["every"] and told.get("ground", {}).get("box") == [-180, -85, 180, 85]): raise SystemExit("these files hold only a part of the world, or no shore for all of it. Nothing was written")
    if told_ := [f["name"] for f in files if notes(folder / f["name"])]: raise SystemExit(f"with notes that name folders of this computer: {', '.join(told_)}. Nothing was written")
    sha = digest(open(about, "rb"))
    return {"name": f"streets-{sha[:12]}.json", "bytes": about.stat().st_size, "sha256": sha, "files": [{k: f[k] for k in ("name", "bytes", "sha256")} for f in files], "sources": sorted({s["id"] for s in told["sources"] if s})}


def notes(file):
    """Whether a PMTiles file holds the command that made it, as tippecanoe writes it. The notes are at bytes 24 and 32 of its head."""
    with open(file, "rb") as f: at, size = struct.unpack("<QQ", f.read(40)[24:40]); f.seek(at); b = f.read(size)
    return any(x in (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b) for x in (b"generator_options", b"/Volumes/", b"/Users/"))


def digest(file):
    with file: h = hashlib.sha256(); [h.update(b) for b in iter(lambda: file.read(1 << 20), b"")]; return h.hexdigest()


def faults(whole=False):
    """What a browser on the site would miss at the address of the tiles: parts of each file, of the right file, allowed for this site."""
    want = setting(); s = want.get("streets")
    return [x for w in (want, *((s | {"tiles": s["at"], "starts": b"{"}, *(f | {"tiles": FOLDER + f["name"]} for f in s["files"])) if s else ())) for x in missing(w, whole)]


def missing(want, whole):
    out, starts = [], want.get("starts", b"PMTiles")
    try:
        with ask(want["tiles"], Range="bytes=0-6") as r:
            size, allowed = (r.headers["Content-Range"] or "").rpartition("/")[2], r.headers["Access-Control-Allow-Origin"]
            if r.status != 206: return [f"{want['tiles']} answers {r.status} to a range request, not 206"]
            if not r.read(7).startswith(starts): out.append(f"{want['tiles']}: not {'a PMTiles file' if starts == b'PMTiles' else 'the list of the roads'}")
            if size != str(want["bytes"]): out.append(f"{want['tiles']}: {size} bytes, not {want['bytes']}")
            if allowed not in ("*", SITE): out.append(f"{want['tiles']}: other sites may not read it (Access-Control-Allow-Origin: {allowed})")
        if whole and not out:
            if digest(ask(want["tiles"])) != want["sha256"]: out.append(f"{want['tiles']}: another content than map_files.json says")
    except (urllib.error.URLError, TimeoutError) as e:
        out.append(f"{want['tiles']}: {e}")
    return out


def places(facts, strokes):
    """coverage.json of the site. `km`: {place: {field: km}}, the fields as in coverage_map/pyramid.py, all of those that the page shows: of road width, which has no layer, only those of all roads. `by`: {attribute: {source: [its places]}} for what only the map has."""
    by, listed, apart = {}, set(figures.included(figures.snapshot())[0]), {}
    for a, name in (("t", "trucks"), ("n", "lanes"), ("s", "surface")):
        for key, s in sorted(strokes.items()):
            i = key.split("/")[0]
            if i not in listed and (s["km"].get(name + "_real") or s["km"].get(name + "_filled")): apart.setdefault(a, []).append(i)
            if i in listed and (s["km"].get(name + "_real") or s["km"].get(name + "_filled")):
                have = by.setdefault(a, {}).setdefault(i, set())
                have.update(x.replace("GB", "UK", 1) for area in s["areas"] for x in (area.partition("-")[0], area) if len(x) == 2 or x.startswith("US-"))
    names = figures.ON_THE_MAP | ({figures.ANY: figures.SHOWN[figures.ANY][1]} if figures.ANY in facts["shown"] else {})  # tiles from before it do not have it
    if figures.ANY in names and (others := sorted({k.split("/")[0] for k in strokes} - listed)): apart[figures.ANY] = others  # it stands for all that is drawn
    km = lambda p: {f: round(p[f]) for f in ("a", "m", "wa", "wx", *(a + x for a in ("l", "v", *names) if a not in apart for x in "amxy")) if round(p.get(f, 0))}
    for a, i in apart.items(): print(f"not on the map view: {names[a]}, which the tiles draw from sources that are not on the public list: {', '.join(i)}")
    by = {a: s for a, s in by.items() if a not in apart}
    return {"release": facts["release"], "shown": [a for a in facts["shown"] if a not in apart], "world": {}, "places": {k: {"name": p["name"], "box": p["box"]} for k, p in facts["places"].items()},
            "km": {"world": km(facts["world"]), **{k: km(p) for k, p in facts["places"].items()}}, "by": {a: {i: sorted(x) for i, x in s.items()} for a, s in by.items()}}


def write_places(folder, strokes):
    read = lambda p: json.loads(p.read_text(encoding="utf-8"))
    (TO / "coverage.json").write_text(json.dumps(places(read(folder / "coverage.json"), read(strokes)), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit("\n".join(faults(whole=True)) or print("the tiles are there, whole, in parts and for this site"))
    if "--streets" in sys.argv or "--no-streets" in sys.argv:
        path, script = HERE / "map_files.json", TO / "streets.js"; file = json.loads(path.read_text(encoding="utf-8")); file.pop("streets", None); script.unlink(missing_ok=True)
        if "--streets" in sys.argv:
            folder = pathlib.Path(sys.argv[sys.argv.index("--streets") + 1]); file["streets"] = s = streets_in(folder, "--part" in sys.argv); shutil.copyfile(HERE.parent / "coverage_map/page/streets.js", script)
            print(f"upload to {FOLDER}, {sum(f['bytes'] for f in s['files']) / 1e9:.1f} GB in {len(s['files'])} files, then run build.py, and map_files.py --check:", f"{folder / 'streets.json'} as {s['name']}", *(str(folder / f["name"]) for f in s["files"]), sep="\n")
        path.write_text(json.dumps(file, indent=1) + "\n", encoding="utf-8"); sys.exit()
    if "--sources" in sys.argv:
        ok, held = figures.included(figures.snapshot())[0], figures.coverage.access_blocked()  # held: areas/ waits for an answer or took the source back, and COVERAGE.md does not count it, so the map does not draw it
        ok = {i: e for i, e in ok.items() if i not in held}
        for name, new in (("public_ids.json", sorted(ok)), ("public_records.json", sorted({r for e in ok.values() for r in e["records"]}))):
            path = FROM.parent / name
            old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            path.write_text(json.dumps(new) + "\n", encoding="utf-8")
            print(f"{path}: {len(new)}; new: {', '.join(sorted(set(new) - set(old))) or 'none'}; gone: {', '.join(sorted(set(old) - set(new))) or 'none'}")
        sys.exit()
    if "--figures" in sys.argv:
        folder = pathlib.Path(sys.argv[sys.argv.index("--figures") + 1])
        if not (tiles := tiles_in(folder)) or hashlib.sha256(tiles.read_bytes()).hexdigest() != setting()["sha256"]:
            sys.exit(f"{folder} has other tiles than map_files.json, so its figures do not belong to the map that is online. Nothing was written")
        write_places(folder, folder / "strokes.json")
        sys.exit()
    (TO / "lib").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE.parent / "coverage_map/page/coverage-map.js", TO / "coverage-map.js")
    for f in LIB:
        shutil.copyfile(FROM / "lib" / f, TO / "lib" / f)
    write_places(FROM, FROM.parent / "strokes.json")
    tiles = FROM / next((a for a in sys.argv[1:] if a.endswith(".pmtiles")), "coverage.pmtiles")
    sha = hashlib.sha256(tiles.read_bytes()).hexdigest()
    # for build.py and check.py, not for visitors. lines: the records in sources/ that the map draws with real values, as areas/coverage.csv names them
    strokes = json.loads((FROM.parent / "strokes.json").read_text(encoding="utf-8"))
    records = {i: e["records"] for i, e in figures.included(figures.snapshot())[0].items()}
    lines = {a: sorted({r for k, s in strokes.items() if s["km"].get(name + "_real") for r in records[k.split("/")[0]]}) for a, name in (("l", "limits"), ("v", "volumes"))}
    kept = {k: v for k, v in json.loads((HERE / "map_files.json").read_text(encoding="utf-8")).items() if k == "streets"}  # they are made in another step
    if kept: print("the single roads stay as they are. If the edition is a new one, make them again too: street_map/README.md")
    (HERE / "map_files.json").write_text(json.dumps({"name": f"coverage-{sha[:12]}.pmtiles", "bytes": tiles.stat().st_size, "sha256": sha, "lines": lines, **kept}, indent=1) + "\n", encoding="utf-8")
    print(f"upload {tiles} ({tiles.stat().st_size / 1e6:.0f} MB) to {FOLDER}coverage-{sha[:12]}.pmtiles, then run build.py, and map_files.py --check")
