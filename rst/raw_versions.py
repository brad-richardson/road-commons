"""Versions of the raw files, in the private bucket (DECISIONS.md, 4). Run it through handback/on-linux/raw_copy.sh, which sets the remote and its key.

    copy [source ...] [--dry-run] [--gone source] [--most 20]     records every source that changed as a new version, after sending the files that the bucket lacks
    check [source ...]                    every file of every version by size and MD5, and the working folders by SHA-256 against their newest version
    restore <source> [version] <folder>   one version, the newest if none is named, into an empty folder, each file compared by SHA-256
    look [source]                         how much is there; the versions of one source
    aside <source> [area ...]             before fetching anew: moves the downloads to raw-aside/, once the bucket has them all
    edition <release folder> <edition>    the raw version behind every table of an edition
    list <release folder>                 what the rules of DECISIONS.md would delete, and why each version stays or not

**raw/<source>/ stays as it is:** one state, with the names that pipelines and `convert` know. A version is a file list, versions/<source>/<UTC time>.json: every file with its size, SHA-256, MD5 and `key`, the place in the bucket.
A file is sent once for each source, to files/<source>/<SHA-256>. One that lay in raw/<source>/... before there were versions keeps that place. The file list goes last, when the bucket has all that it names, so a run that is cut off leaves no version and the next one goes on.
Nothing in the bucket is written over or deleted here; there is no code for it. A copy of the file lists is kept in raw-versions/ beside raw/.

**What counts as a new version.** Every change is recorded, but versions one after the other with the same `data` count as one: licence pages read again, `convert` completing a state.json, or a download that brought the same files are no reason to let older data go.
**What is not recorded:** a source with a fetch that is not finished, with a file that is damaged or missing, or that lacks an area that its newest version has (--gone says that this is meant). The others are, and the exit code is 1."""
import argparse, calendar, collections, concurrent.futures as cf, contextlib, datetime as dt, functools, hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile

from . import places, provenance, public_names, safely, verify_raw

NEWEST, MONTHS = 2, 6  # DECISIONS.md, 4
STAMP = "%Y-%m-%dT%H%M%SZ"  # a version's name: when it was recorded, UTC. In the order of time when sorted


def utc_now():
    return dt.datetime.now(dt.UTC)


def data():
    return places.folder("RST_DATA")


# ---- the bucket

def rclone(*args, none=False):
    """Its output. none: a folder that is not there is an empty one. Everything about the remote and its key is in the environment."""
    r = subprocess.run(["rclone", *map(str, args), *(["--stats", "0"] if args[0] == "lsjson" else [])], stdout=subprocess.PIPE, text=True)
    if none and r.returncode == 3:
        return ""
    if r.returncode:
        raise SystemExit(f"rclone {args[0]} ended with {r.returncode}; what it said stands above. Nothing was recorded that is not there")
    return r.stdout


def remote(place=""):
    if not (r := os.environ.get("RAW_REMOTE")):
        raise SystemExit("RAW_REMOTE is not set: use handback/on-linux/raw_copy.sh")
    return f"{r.rstrip('/')}/{place}"


def in_bucket(place="", hashes=True):
    """{key: (bytes, MD5)}"""
    found = json.loads(rclone("lsjson", remote(place), "-R", "--files-only", "--no-modtime", "--no-mimetype", *(["--hash", "--hash-type", "md5"] if hashes else []), none=True) or "[]")
    return {f"{place}/{f['Path']}".lstrip("/"): (f["Size"], (f.get("Hashes") or {}).get("md5")) for f in found}


def is_there(bucket, key, f):
    return bucket.get(key) == (f["bytes"], f["md5"])


def lists(folder=None, source=None):
    """{source: [its versions, oldest first]}, after bringing the copy of the file lists here up to date."""
    if folder is None:
        places.allowed(folder := data() / "raw-versions")
    folder.mkdir(parents=True, exist_ok=True)
    if in_bucket(place := "versions" + (f"/{source}" if source else ""), hashes=False):
        rclone("copy", remote(place), folder / (source or ""), "--checksum", "--immutable")
    return read_lists(folder)


def read_lists(folder):
    out = {}
    for p in sorted(folder.glob("*/*.json")):
        out.setdefault(p.parent.name, []).append(json.loads(p.read_text(encoding="utf-8")))
    return out


# ---- the working folder

def is_record(path):
    """Licence pages and what we wrote down about a download: small, kept for good, and no reason for a new version."""
    *folders, name = path.split("/")
    return name in verify_raw.NOT_DATA or bool({"licence", "license"} & set(folders))


def hashes(path):
    """(bytes, SHA-256, MD5) of what the disk gives"""
    safely.fresh(path)
    sha, md5, n = hashlib.sha256(), hashlib.md5(), 0
    with open(path, "rb") as fh:
        while piece := fh.read(1 << 22):
            sha.update(piece), md5.update(piece)
            n += len(piece)
    return n, sha.hexdigest(), md5.hexdigest()


def raw_sha256(state, of):
    """What provenance.raw_facts() calls raw_sha256, which converted tables and <edition>.commits.csv have: of the first file, or of the lines for all pages. of: {name: SHA-256} of the folder."""
    if "files" in state:
        return next(iter(state["files"].values()), {}).get("sha256") or ""
    names = [f"p{i:05}.csv.gz" for i in range(1, state["pages"] + 1)]
    each = state["page_sha256"] if len(state.get("page_sha256") or []) == len(names) else [of.get(n) for n in names]
    return state.get("sha256") or hashlib.sha256("".join(f"{h}  {n}\n" for h, n in zip(each, names)).encode()).hexdigest()


def raw_files_sha256(state, of):
    """The hash over all raw files of an area as provenance.raw_files_sha256() has it for the converted table. state: its state.json; of: {name: SHA-256} of the folder."""
    return provenance.files_sha256([(n, f.get("sha256")) for n, f in state["files"].items()]) if "files" in state else raw_sha256(state, of)


def all_files_of(version, area):
    """The same for a version. Those of before 2026-12-26 do not have it: there it is that of all data files in the area's folder, which is another one, and fits nothing, if a file lies there that `fetch` did not bring."""
    if said := version["areas"][area].get("raw_files_sha256"):
        return said
    return provenance.files_sha256([(p.name, f["sha256"]) for f in version["files"] if (p := pathlib.PurePosixPath(f["path"])).parent == pathlib.PurePosixPath(area) and not is_record(f["path"])])


def digest_of(files):
    return hashlib.sha256("".join(sorted(f"{f['sha256']}  {f['path']}\n" for f in files if not is_record(f["path"]))).encode()).hexdigest()


def scan(source):
    """(what raw/<source> is now, in the form of a version but for its name and the keys; what is wrong with it)"""
    home = data() / "raw" / source
    names = [pathlib.Path(at) / n for at, folders, names in os.walk(home, followlinks=True) for n in names
             if not n.startswith(".") and not n.endswith((".part", ".lock")) and not any(x.startswith(".") for x in pathlib.Path(at).relative_to(home).parts)]
    with cf.ThreadPoolExecutor(min(4, int(os.environ.get("RST_THREADS", 3)))) as pool:
        of = dict(zip(names, pool.map(hashes, names)))
    files = [{"path": p.relative_to(home).as_posix(), "bytes": n, "sha256": sha, "md5": md5} for p, (n, sha, md5) in sorted(of.items())]
    areas, bad = {}, []
    for folder in sorted({p.parent for p in names}):
        if folder.parent == home:
            bad += [f"{folder.name}/{n}: {result}" for n, result, *_ in verify_raw.folder_of(folder, lambda p: of[p][1] if p in of else safely.sha256(p)) if result.startswith(("damaged", "missing"))]
        if folder.parent == home and folder / "state.json" in of:
            state = json.loads((folder / "state.json").read_text())
            if not state.get("done"):
                bad.append(f"{folder.name}: its fetch is not finished")
            have = {p.name: h for p, (_, h, _) in of.items() if p.parent == folder}
            areas[folder.name] = {"retrieved_at": state.get("retrieved_at") or "", "raw_sha256": raw_sha256(state, have), "raw_files_sha256": raw_files_sha256(state, have)}
    return {"source": source, "areas": areas, "data": digest_of(files), "files": files}, bad


def contents(version):
    return {(f["path"], f["sha256"]) for f in version["files"]}


def sources(only):
    raw = data() / "raw"
    there = sorted(p.name for p in raw.iterdir() if p.is_dir() and not p.name.startswith(".")) if raw.is_dir() else []
    if not there or (unknown := set(only) - set(there)):
        raise SystemExit(f"no folder in {raw}" + (f" for {', '.join(sorted(unknown))}" if there else ""))
    return sorted(only) or there


@contextlib.contextmanager
def work_folder():
    places.allowed(tmp := places.folder("RST_TMP"))
    tmp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="raw-versions-", dir=tmp) as d:
        yield pathlib.Path(d)


# ---- the steps

def copy(only=(), dry=False, gone=(), most=20.0):
    """Returns whether every source could be recorded."""
    name = utc_now().strftime(STAMP)
    before, bucket, ready, faults, size = lists(), in_bucket(), [], 0, collections.Counter()
    if lost := [f"{s}/{v['version']}" for s, vs in before.items() for v in vs if f"versions/{s}/{v['version']}.json" not in bucket]:
        raise SystemExit(f"the bucket lacks {len(lost)} file lists that were in it, such as {lost[0]}: is it the right one?")
    for source in sources(only):
        now, bad = scan(source)
        last = (before.get(source) or [None])[-1]
        if last and (missing := sorted(set(last["areas"]) - set(now["areas"]))) and source not in gone:
            bad.append(f"{', '.join(missing[:5])}: in the version {last['version']} and not here. If that is meant: --gone {source}")
        changed = not last or contents(last) != contents(now)
        if changed and last and last["version"] >= name:
            bad.append(f"its newest version is of {last['version']}, and the clock says {name}")
        if bad:
            faults += 1
            print(f"NOT RECORDED  {source}: " + "; ".join(bad[:5]) + (f"; and {len(bad) - 5} more" if len(bad) > 5 else ""), flush=True)
            continue
        if not changed:
            continue
        places_of = {}  # SHA-256: where versions of before have it
        for v in before.get(source, []):
            for f in v["files"]:
                places_of.setdefault(f["sha256"], []).append(f["key"])
        send = {}
        for f in now["files"]:
            new = f"files/{source}/{f['sha256']}"
            f["key"] = next((k for k in dict.fromkeys([*places_of.get(f["sha256"], []), f"raw/{source}/{f['path']}", new]) if is_there(bucket, k, f)), None)
            if not f["key"]:
                f["key"], send[new] = new, f
        size.update(files=len(send), bytes=sum(f["bytes"] for f in send.values()))
        same = "the same data as before; " if last and last["data"] == now["data"] else ""
        print(f"{'would record' if dry else 'new'}  {source}: {len(now['files'])} files, {same}{len(send)} to send, {sum(f['bytes'] for f in send.values()) / 1e6:.1f} MB", flush=True)
        ready.append((now | {"version": name}, send))
    print(f"{len(ready)} sources with something new, {size['files']} files to send, {size['bytes'] / 1e9:.2f} GB; {faults} not recorded")
    if size["bytes"] > most * 1e9:
        raise SystemExit(f"more than {most:g} GB, so nothing was sent. If that is right: --most {size['bytes'] / 1e9 + 1:.0f}")
    if dry or not ready:
        return not faults
    with work_folder() as d:
        for v, send in ready:
            for key, f in send.items():
                (d / key).parent.mkdir(parents=True, exist_ok=True)
                (d / key).symlink_to((data() / "raw" / v["source"] / f["path"]).resolve())
        if size["files"]:
            rclone("copy", d, remote(), "--copy-links", "--checksum", "--immutable")
            bucket |= in_bucket("files")
        for v, _ in ready:
            if short := [f["path"] for f in v["files"] if not is_there(bucket, f["key"], f)]:
                faults += 1
                print(f"NOT RECORDED  {v['source']}: {len(short)} files are not in the bucket as they were read here, such as {short[0]}. Were they changed meanwhile?")
                continue
            (d / "lists/versions" / v["source"]).mkdir(parents=True)
            (d / "lists/versions" / v["source"] / f"{name}.json").write_text(json.dumps({k: v[k] for k in ("source", "version", "data", "areas", "files")}, ensure_ascii=False), encoding="utf-8")
        if (d / "lists").exists():
            rclone("copy", d / "lists", remote(), "--checksum", "--immutable")
    lists()
    print(f"recorded as {name}, but for the {faults} named above" if faults else f"recorded as {name}")
    return not faults


def check(only=()):
    """Returns whether nothing is wrong."""
    versions, bucket, wrong, n, size, since = lists(), in_bucket(), 0, 0, 0, 0
    for source in sorted(set(only) or versions):
        seen = {(f["key"], f["bytes"], f["md5"]): (v["version"], f) for v in versions.get(source, []) for f in v["files"]}
        for (key, *_), (version, f) in seen.items():
            n, size = n + 1, size + f["bytes"]
            if not is_there(bucket, key, f):
                wrong += 1
                print(f"{'OTHER BYTES' if key in bucket else 'MISSING'} in the bucket: {key} ({source}, {f['path']}, {version})")
    print(f"{n:,} files of {sum(len(v) for s, v in versions.items() if not only or s in only)} versions compared by size and MD5, {size / 1e9:.2f} GB: {wrong} wrong", flush=True)
    for source in sources(only):
        now, bad = scan(source)
        last = contents(versions[source][-1]) if source in versions else set()
        if differ := {p for p, _ in contents(now) ^ last}:
            bad.append(f"{len(differ)} files are not as in its newest version, such as {min(differ)}: run copy" if last else "has no version: run copy")
        if bad:
            since += 1
            print(f"HERE  {source}: " + "; ".join(bad[:5]))
    print(f"{since} working folders are not as in their newest version")
    return not wrong and not since


def restore(source, version, to):
    places.allowed(to)
    if to.exists() and (not to.is_dir() or any(to.iterdir())):
        raise SystemExit(f"{to} is not an empty folder")
    to.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".coming-", dir=to) as d:
        d = pathlib.Path(d)
        there = lists(d / "lists", source).get(source) or []
        v = next((v for v in reversed(there) if version in (None, v["version"])), None)
        if not v:
            raise SystemExit(f"{source} has no version {version or ''}; it has {', '.join(x['version'] for x in there) or 'none'}")
        wanted = collections.Counter(f["key"] for f in v["files"])  # two names can have the same content
        (d / "keys").write_text("".join(f"{k}\n" for k in sorted(wanted)), encoding="utf-8")
        rclone("copy", remote(), d / "files", "--files-from-raw", d / "keys")
        for f in v["files"]:
            came, path = d / "files" / f["key"], to / f["path"]
            if not came.exists() or safely.sha256(came) != f["sha256"]:
                raise SystemExit(f"{f['key']} is missing in the bucket or has other bytes than the version {v['version']} names; what is in {to} is not whole")
            path.parent.mkdir(parents=True, exist_ok=True)
            wanted[f["key"]] -= 1
            (shutil.copyfile if wanted[f["key"]] else os.replace)(came, path)
    print(f"{source}, version {v['version']}: {len(v['files'])} files, {sum(f['bytes'] for f in v['files']) / 1e6:.1f} MB in {to}, each with its SHA-256")


def look(source=None):
    versions = lists()
    if source:
        for v in versions.get(source) or []:
            print(f"{v['version']}  {len(v['files']):6,} files  {sum(f['bytes'] for f in v['files']) / 1e6:10,.1f} MB  data {v['data'][:8]}  fetched {max((a['retrieved_at'] for a in v['areas'].values()), default='') or 'by hand or not said'}")
        return
    size = collections.defaultdict(lambda: [0, 0])
    for key, (n, _) in in_bucket(hashes=False).items():
        top = size[key.partition("/")[0]]
        top[0], top[1] = top[0] + 1, top[1] + n
    print("\n".join(f"{top + '/':12}{n:8,} files {b / 1e9:9.2f} GB" for top, (n, b) in sorted(size.items())))
    print(f"{len(versions)} sources, {sum(map(len, versions.values()))} versions")


def aside(source, only=()):
    """The one way to make room for a new download: nothing is moved that the bucket does not have, and nothing is deleted. Licence pages, by_hand/ and all that `fetch` did not make stay."""
    home, (now, _) = data() / "raw" / source, scan(sources([source])[0])
    areas = sorted(only or now["areas"])
    if unknown := set(areas) - set(now["areas"]):
        raise SystemExit(f"{source} has no download for {', '.join(sorted(unknown))}")
    move = [home / a for a in areas] + ([home / "totals.json"] if not only and (home / "totals.json").exists() else [])
    names = {p.name for p in move}
    last = (lists().get(source) or [{"version": "", "files": []}])[-1]
    kept, bucket = {(f["path"], f["sha256"]): f for f in last["files"]}, {**in_bucket(f"raw/{source}"), **in_bucket(f"files/{source}")}
    if short := [p for p, h in contents(now) if p.split("/")[0] in names and not ((f := kept.get((p, h))) and is_there(bucket, f["key"], f))]:
        raise SystemExit(f"{len(short)} files of {source} are not in the bucket as part of its newest version, such as {min(short)}: run copy first. Nothing was moved")
    to = data() / "raw-aside" / source / f"{last['version']}-{utc_now().strftime(STAMP)}"
    for p in move:
        places.allowed(p), places.allowed(to)
    to.mkdir(parents=True)
    for p in move:
        os.replace(p, to / p.name)
    print(f"{', '.join(p.name for p in move[:5])}{' and more' * (len(move) > 5)}: now in {to}, and in the bucket as {last['version']}. Fetch {source} anew, then copy")


# ---- from an edition to its raw versions

@functools.cache
def folders_of(repo):
    """{id of a record, as an index has it: the folders in raw/ that its configurations read}"""
    out = collections.defaultdict(set)
    for p in sorted((repo / "pipelines").glob("*.yaml")):
        cfg = provenance.config(p)
        for i in {cfg["id"], *(cfg.get("catalogue_ids") or []), *(provenance.area_id(cfg, a) for a in cfg.get("areas") or ())}:
            out[i].add(cfg.get("raw_of", cfg["id"]))
    return out


@functools.cache
def beside_of(repo):
    """{folder in raw/: the other folders in raw/ that a configuration for it names too}: a few tables are read from the files of two sources, and their raw_sha256 is that of the first only."""
    out = collections.defaultdict(set)
    for p in sorted((repo / "pipelines").glob("*.yaml")):
        text = p.read_text(encoding="utf-8")
        own = (re.search(r"(?m)^raw_of: *(\w+)", text) or [p.stem, p.stem])[1]
        out[own] |= set(re.findall(r"(?:\.\./\.\./|RST_DATA/raw/)(\w+)/", text)) - {own}
    return out


def behind(release, edition, versions, folders=folders_of, beside=beside_of):
    """[{path, id, source, versions, how}]: for each table of an edition the raw versions that it can have been made from, oldest first. release: the folder of the editions; versions: what lists() gives.

    The build writes raw_files_sha256, one hash over all raw files of the area, into <edition>.commits.csv for every table, and each version has it too: `all files`. Lists up to 2026-12-25.0 have only raw_sha256, and only for tables that were
    written there: `SHA-256`. It is the hash of the first file, or of all pages: when only another file of the area changed, several versions fit, and all are named. It is also asked where the hash of all files fits no version. `day`, for a table from before the lists had the hash; `not known`, and then all versions of the source are named, because any can be the one;
    `read beside it`, for a second source whose files the table was read with: all its versions too."""
    from .edition_jumps import area_of
    from .release import raw_files
    of_table, by_first, by_all, known, others = raw_files(release), collections.defaultdict(list), collections.defaultdict(list), None, beside(repo_folder())
    for source, vs in versions.items():
        for v in vs:
            for by, hashes_ in ((by_first, {a["raw_sha256"] for a in v["areas"].values()}), (by_all, {all_files_of(v, a) for a in v["areas"]})):
                for h in hashes_ - {""}:
                    by[h].append((source, v["version"]))
    out = []
    for r in public_names.read(pathlib.Path(release) / edition / "index.csv"):
        first, all_ = of_table.get(r["path"]) or ("", "")
        found, how, mine = by_all.get(all_, []), "all files", ()
        if not found:
            found, how = by_first.get(first, []), "SHA-256"
        if not found:
            known = folders(repo_folder()) if known is None else known
            mine, area = known.get(r["id"]) or set(), area_of(r)
            near = lambda a: a == area or a.startswith(area + "-") or area.startswith(a + "-")
            if not first:
                found, how = [(s, v["version"]) for s in sorted(mine) for v in versions.get(s, []) if any(near(a) and x["retrieved_at"][:10] == (r.get("last_pulled") or "?") for a, x in v["areas"].items())], "day"
            if not found:
                found, how = [(s, v["version"]) for s in sorted(mine) for v in versions.get(s, [])], "not known"
        for source in sorted({s for s, _ in found}) or sorted(mine) or [""]:  # "": not even the source is known
            out.append({"path": r["path"], "id": r["id"], "source": source, "versions": sorted(v for s, v in found if s == source), "how": how})
            out += [{"path": r["path"], "id": r["id"], "source": o, "versions": [v["version"] for v in versions.get(o, [])], "how": "read beside it"} for o in sorted(others.get(source, ()))]
    return out


def repo_folder():
    return pathlib.Path(__file__).resolve().parent.parent


# ---- what the rules would delete

def months_before(t, n):
    """The same day and time n months earlier, or the last day of that month"""
    year, month = divmod(t.year * 12 + t.month - 1 - n, 12)
    return t.replace(year=year, month=month + 1, day=min(t.day, calendar.monthrange(year, month + 1)[1]))


def judged(versions, used, now):
    """([(version, reasons to keep it)], [files that no version needs which stays]) of one source, oldest first. used: {version: editions}.
    Versions one after the other with the same data are one, as old as the last of them. File lists, licence pages and state.json are kept for good, and so is every file with the content of a licence page."""
    groups = []
    for v in versions:
        if groups and groups[-1][-1]["data"] == v["data"]:
            groups[-1].append(v)
        else:
            groups.append([v])
    out, limit = [], months_before(now, MONTHS).strftime(STAMP)
    for i, g in enumerate(groups):
        editions = sorted({e for v in g for e in used.get(v["version"], ())})
        why = ["among the newest two"] * (i >= len(groups) - NEWEST) + [f"up to {MONTHS} months old"] * (g[-1]["version"] >= limit) + [f"behind {', '.join(editions)}"] * bool(editions)
        out += [(v, why) for v in g]
    keep = {f["key"] for v, why in out for f in v["files"] if why or is_record(f["path"])}
    pages = {f["sha256"] for v in versions for f in v["files"] if is_record(f["path"])}
    return out, list({f["key"]: f for v, why in out if not why for f in v["files"] if f["key"] not in keep and f["sha256"] not in pages}.values())


def listed(release, now=None):
    """Prints what the rules would delete. It is a list and nothing else."""
    versions, now, release = lists(), now or utc_now(), pathlib.Path(release)
    editions = sorted(p.parent.name for p in release.glob("*/index.csv") if p.parent.name != "latest")
    if lost := {p.name.removesuffix(".uploaded.csv").removesuffix(".combined") for p in release.glob("*.uploaded.csv") if p.name[:1].isdigit()} - set(editions):  # map.uploaded.csv is none of an edition
        raise SystemExit(f"{', '.join(sorted(lost))}: was sent, but its index is not in {release}, so nobody can say what it was made from. No list")
    if not editions:
        raise SystemExit(f"no edition in {release}. No list")
    used, how, blind = collections.defaultdict(lambda: collections.defaultdict(set)), collections.Counter(), []
    for e in editions:
        for t in behind(release, e, versions):
            how[t["how"]] += 1
            if not t["source"]:
                blind.append(t["path"])
            for v in t["versions"]:
                used[t["source"]][v].add(e)
    if blind:
        raise SystemExit(f"of {len(blind)} tables nobody can say from which source's files they were made, such as {blind[0]}. No list")
    print(f"{now.strftime(STAMP)}; every edition in {release} counts as online: {', '.join(editions)}\nHow the raw versions of their tables were found: {', '.join(f'{n:,} {k}' for k, n in sorted(how.items()))}. Of `not known` and `read beside it` all versions stay")
    total, n = 0, 0
    for source, vs in sorted(versions.items()):
        rows, go = judged(vs, used[source], now)
        for v, why in rows:
            print(f"{'keep' if why else 'WOULD GO':8}  {source}  {v['version']}  {'; '.join(why) or f'older than {MONTHS} months, two newer ones, behind no edition'}")
        if go:
            print(f"{'':10}{source}: {len(go)} files that no other version needs, {sum(f['bytes'] for f in go) / 1e6:,.1f} MB")
        n, total = n + len(go), total + sum(f["bytes"] for f in go)
    print(f"{n:,} files, {total / 1e9:.2f} GB would go. Nothing was deleted, and no program here can")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = p.add_subparsers(dest="step", required=True)
    a = steps.add_parser("copy")
    a.add_argument("source", nargs="*"), a.add_argument("--dry-run", action="store_true"), a.add_argument("--gone", action="append", default=[]), a.add_argument("--most", type=float, default=20.0)
    steps.add_parser("check").add_argument("source", nargs="*")
    a = steps.add_parser("restore")
    a.add_argument("source"), a.add_argument("version", nargs="?"), a.add_argument("folder", type=pathlib.Path)
    steps.add_parser("look").add_argument("source", nargs="?")
    a = steps.add_parser("aside")
    a.add_argument("source"), a.add_argument("area", nargs="*")
    a = steps.add_parser("edition")
    a.add_argument("release", type=pathlib.Path), a.add_argument("edition")
    steps.add_parser("list").add_argument("release", type=pathlib.Path)
    a = p.parse_args(argv)
    for name in [a.source] if isinstance(getattr(a, "source", None), str) else getattr(a, "source", None) or []:
        provenance.checked.file_name(name, "source")
    if a.step == "copy":
        return 0 if copy(a.source, a.dry_run, a.gone, a.most) else 1
    if a.step == "check":
        return 0 if check(a.source) else 1
    if a.step == "restore":
        restore(a.source, a.version, a.folder)
    if a.step == "look":
        look(a.source)
    if a.step == "aside":
        aside(a.source, a.area)
    if a.step == "edition":
        for t in behind(a.release, a.edition, lists()):
            print(f"{t['path']}  {t['source'] or '?'}  {' '.join(t['versions']) or 'no version'}  by {t['how']}")
    if a.step == "list":
        listed(a.release)
    return 0


if __name__ == "__main__":
    sys.exit(main())
