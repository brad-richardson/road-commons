"""python3 rst/publish_map.py <map_files.json> <folder>...             looks for the files of the map in the folders and lists them; sends nothing
python3 rst/publish_map.py <map_files.json> <folder>... --lists <release> --upload    puts those into the bucket, below map/, that are not there yet

<map_files.json> is the one that website/map_files.py wrote. <release> is the folder of the editions; what was sent stands there in map.uploaded.csv. Stands alone with bucket.py beside it, which sends: `aws` and the storage key.
The name of each file has the beginning of its SHA-256, so another map has other names: nothing is sent over, and the files of the site that is online stay. Whether a browser can read them says `website/map_files.py --check`, on any computer."""
import argparse, json, pathlib, re, sys

if __package__:
    from . import bucket
else:  # started as a file, on a computer without the packages of the project
    import bucket

TYPES = {"pmtiles": "application/vnd.pmtiles", "json": bucket.TYPES["json"]}
LARGEST = 500_000_000  # above 512 MB the network in front keeps no copy, and every look at the map would ask the bucket


def plan(setting, folders):
    """[the tiles, the lists that name them], each a list of {key, path, bytes, sha256, type, cache}; SystemExit if one is missing or not the file that was meant."""
    streets = setting.get("streets")  # single roads: many files of tiles, and one list that names them
    turns = [[setting, *(streets["files"] if streets else ())], [streets] if streets else []]
    def file(f):
        name = f["name"]
        if not re.fullmatch(r"[a-z-]+-[0-9a-f]{12}\.(pmtiles|json)", name) or f"-{f['sha256'][:12]}." not in name:
            raise SystemExit(f"{name}: a name without the beginning of its SHA-256. Nothing was sent")
        path = next((p for d in folders for p in sorted(d.glob(f"*{pathlib.Path(name).suffix}")) if p.stat().st_size == f["bytes"] and bucket.sha256(p) == f["sha256"]), None)  # under any name: some get theirs only at the end
        if not path:
            raise SystemExit(f"{name}: not in {', '.join(map(str, folders))} as map_files.json has it. Nothing was sent")
        if f["bytes"] > LARGEST:
            raise SystemExit(f"{name} has {f['bytes'] / 1e6:.0f} MB, more than {LARGEST // 10**6}. Nothing was sent")
        return {"key": f"map/{name}", "path": path, "bytes": f["bytes"], "sha256": f["sha256"], "type": TYPES[name.rpartition(".")[2]], "cache": bucket.FOREVER}
    return [[file(f) for f in t] for t in turns if t]


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("setting", type=pathlib.Path), a.add_argument("folders", type=pathlib.Path, nargs="+")
    a.add_argument("--lists", type=pathlib.Path, help="the folder with every *.uploaded.csv"), a.add_argument("--keys", type=pathlib.Path, default=bucket.KEYS)
    a.add_argument("--base", help="the public address; by itself the one of rst/hosting.yaml"), a.add_argument("--upload", action="store_true")
    a = a.parse_args(argv)
    turns = plan(json.loads(a.setting.read_text(encoding="utf-8")), a.folders)
    files = [f for t in turns for f in t]
    for f in files:
        print(f"{f['bytes'] / 1e6:8.1f} MB  {f['key']}")
    print(f"{len(files)} files, {sum(f['bytes'] for f in files) / 1e9:.2f} GB")
    if not a.upload:
        return print("NOTHING WAS SENT")
    if not a.lists or not list(a.lists.glob("*.uploaded.csv")):
        raise SystemExit("--lists: the folder of the editions, with every *.uploaded.csv. Nothing was sent")
    bucket.ready(a.keys)
    there = bucket.tries(lambda: bucket.listing(a.keys, "map/"))
    same = {f["key"] for f in files if f["key"] in there and there[f["key"]].bytes == f["bytes"] and there[f["key"]].etag in bucket.etags(f["path"]) and f["key"] not in bucket.sent(a.lists, "map")}
    if same:  # such as the tiles that went up in another way
        print(f"there already, with the same content: {', '.join(sorted(same))}")
    bucket.upload([[f for f in t if f["key"] not in same] for t in turns], a.lists, "map", a.base or address(), a.keys, prefix="map/", whole=False)


def address():
    """BASE of rst/hosting.py, which needs a package that this computer may not have."""
    return re.search(r"^base: *(https://\S+)", pathlib.Path(__file__).with_name("hosting.yaml").read_text(encoding="utf-8"), re.M)[1].rstrip("/")


if __name__ == "__main__":
    sys.exit(main())
