"""Step 3 of the map of single roads: the tiles of all places as a few files, and streets.json, which says what is in them.

COVERAGE_MAP=<folder of the squares> uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/join.py [place]...     all of $STREET_MAP/places if none is named

Writes $STREET_MAP/tiles/roads-<part of its hash>.pmtiles, one or more, and streets.json. Stops if a source asks for share-alike: DECISIONS.md, 3.

Every tile is in one file only, so the browser has one source of tiles and asks one file for each view, and borders between places are no edge: a tile on a border has the roads of both sides. The files are cut along the
order in which PMTiles numbers its tiles, at squares of zoom 7, so a list of the first squares is all that the browser needs to know which file to ask. None is larger than LARGEST, as with our tables
(rst/release.py): the upload may refuse more, and Cloudflare keeps no copy of a file over 512 MB (developers.cloudflare.com/cache/concepts/default-cache-behavior, read 2026-12-25).
"""
import bisect, collections, gzip, hashlib, heapq, json, math, os, pathlib, sys, tempfile, time

from pmtiles.reader import MmapSource, Reader, all_tiles
from pmtiles.tile import Compression, TileType, tileid_to_zxy, zxy_to_tileid
from pmtiles.writer import Writer

import every, once, pack, shapes
from rst import license_use

LARGEST = int(os.environ.get("STREET_LARGEST", 290_000_000))
CUT = pack.ZOOMS[0]
LOOK, FEW = 9, 0.01  # late: a place whose tiles of zoom LOOK draw less than this share of its road length as roads of the two first kinds, for a kind shown
MOST = 0.5  # of the roads of a place with data of any kind: then what the tiles lack is hardly there, and the gray squares go when the streets come
START = lambda z: (4**z - 1) // 3  # the number of the first tile of a zoom


def block(number):
    """The square of zoom CUT in which a tile lies, by its place in the order of the tiles of that zoom."""
    z = tileid_to_zxy(number)[0]; return (number - START(z)) >> 2 * (z - CUT)


# ---- joining tiles: the layers of a vector tile are put together by hand, as each has its own list of words
def read(b, i):
    n = s = 0
    while True:
        c = b[i]; i += 1; n |= (c & 127) << s; s += 7
        if c < 128: return n, i


def parts(b):
    """(number of the field, its value: bytes or a number) of a message."""
    i = 0
    while i < len(b):
        k, i = read(b, i)
        if k & 7 == 2: n, i = read(b, i); yield k >> 3, b[i:i + n]; i += n
        elif k & 7 == 0: n, i = read(b, i); yield k >> 3, n
        else: raise ValueError("a field that vector tiles do not have here")


def number(n):
    out = bytearray()
    while n > 127: out.append(n & 127 | 128); n >>= 7
    out.append(n); return bytes(out)


def field(k, data): return number(k << 3 | 2) + number(len(data)) + data if isinstance(data, bytes) else number(k << 3) + number(data)


def joined(all_):
    """Several vector tiles of one place, unpacked, as one."""
    layers = {}
    for data in all_:
        for k, layer in parts(data):
            if k != 3: raise ValueError("not a layer")
            got = list(parts(layer)); name = next(v for f, v in got if f == 1); L = layers.setdefault(name, {"keys": {}, "values": {}, "features": [], "rest": [(f, v) for f, v in got if f in (5, 15)]})
            keys, values = ([L[n].setdefault(bytes(v), len(L[n])) for f, v in got if f == w] for n, w in (("keys", 3), ("values", 4)))
            for f, v in got:
                if f != 2: continue
                out = b""
                for g, w in parts(v):
                    if g == 2:
                        i, tags = 0, bytearray()
                        while i < len(w): a, i = read(w, i); b, i = read(w, i); tags += number(keys[a]) + number(values[b])
                        w = bytes(tags)
                    out += field(g, bytes(w) if not isinstance(w, int) else w)
                L["features"].append(field(2, out))
    return b"".join(field(3, field(1, bytes(n)) + b"".join(L["features"]) + b"".join(field(3, k) for k in L["keys"]) + b"".join(field(4, v) for v in L["values"]) + b"".join(field(f, v) for f, v in L["rest"])) for n, L in layers.items())


def merged(files):
    """(number of a tile, its bytes as they are in the file) of all files in order; tiles that several files have are joined."""
    streams = [((zxy_to_tileid(*at), i, d) for at, d in all_tiles(MmapSource(open(f, "rb")))) for i, f in enumerate(files)]; held = None
    for n, _, d in heapq.merge(*streams, key=lambda x: x[:2]):
        if held and held[0] == n: held[1].append(d); continue
        if held: yield held[0], held[1]
        held = (n, [d])
    if held: yield held


def cuts(files, largest):
    """The first square of each file, so that none gets larger. A square is never cut in two. A file also has a list of its tiles, 2 to 3 bytes for each: 8 are counted."""
    size = {}
    for f in files:
        for at, d in all_tiles(MmapSource(open(f, "rb"))): b = block(zxy_to_tileid(*at)); size[b] = size.get(b, 0) + len(d) + 8
    out, now = [0], 0
    for b in sorted(size):
        if now and now + size[b] > largest: out.append(b); now = 0
        now += size[b]
    return out


ROADS = {"name": "Road Commons roads", "vector_layers": [{"id": l, "fields": {}} for l in shapes.THEMES.values()]}


def write(files, out, name, largest=None, about=ROADS, zooms=pack.ZOOMS):
    """Makes the files, and gives [{name, from, bytes, sha256}]: from is the first square of zoom CUT that a file is asked for. What tippecanoe notes in a file, its command with folders of this computer, is left out: these go online as they are."""
    first = cuts(files, largest or LARGEST); temps = [open(out / f"{name}.{i}.new", "wb") for i in range(len(first))]; writers = [Writer(t) for t in temps]; boxes, told = [[180, 90, -180, -90] for _ in first], []; tempfile.tempdir = str(out)
    for f in files:
        h = Reader(MmapSource(open(f, "rb"))).header(); b = [h[k] / 1e7 for k in ("min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7")]
        boxes = [[min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3])] for o in boxes]
    for n, data in merged(files): writers[bisect.bisect_right(first, block(n)) - 1].write_tile(n, data[0] if len(data) == 1 else gzip.compress(joined([gzip.decompress(d) for d in data]), 9, mtime=0))
    for f, w, t, b in zip(first, writers, temps, boxes):
        e7 = [round(v * 1e7) for v in b]
        w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, "min_zoom": zooms[0], "max_zoom": zooms[1], "min_lon_e7": e7[0], "min_lat_e7": e7[1], "max_lon_e7": e7[2], "max_lat_e7": e7[3], "center_zoom": zooms[0], "center_lon_e7": (e7[0] + e7[2]) // 2, "center_lat_e7": (e7[1] + e7[3]) // 2},
                   about)
        t.close(); path = pathlib.Path(t.name); sha = hashlib.file_digest(open(path, "rb"), "sha256").hexdigest(); path = path.rename(out / f"{name}-{sha[:12]}.pmtiles"); told.append({"name": path.name, "from": f, "bytes": path.stat().st_size, "sha256": sha})
    return told


def asked_or_all(asked, here):
    """The places to join, and those of the edition that are not there. Without names: all that every.py finished; a file without its note may be half written."""
    if asked: return sorted(asked), []
    names = sorted(p.stem for p in here.glob("[!.]*.json")); missing = sorted(set(every.places_of(shapes.places.folder("RST_DATA"))) - set(names))
    if missing: print("NOT THERE:", ", ".join(missing), "- so the squares stay from near, also beside the roads", flush=True)
    return names, missing


def drawn(home, names):
    """{(source, theme)} of the lines and points in the files of these places, and the records of all sources. Stops if one of them asks for share-alike: such data does not go on the map; and if a place has other numbers for its sources."""
    told = [(p, s) for p in names for s in json.loads((home / "lines" / p / "sources.json").read_text(encoding="utf-8"))]
    if wrong := sorted({p for p, s in told if s["number"] != shapes.numbers().get((s["id"], s["theme"]))}): raise SystemExit(f"the tiles of these places have other numbers for their sources than street_map/numbers.csv, so roads would get the wrong agency; make them again: {', '.join(wrong)}")
    used = {(s["id"], s["theme"]) for _, s in told if s["drawn"]}; records = {r["id"]: r for _, _, records in shapes.configs() for r in records}
    if bad := sorted({i for i, _ in used if (lic := records[i]["license"])["share_alike"] == "yes" or license_use.facts(i, lic["spdx"])["share_alike"] == "true"}): raise SystemExit(f"share-alike sources do not go on the map: {', '.join(bad)}")
    return used, records


def main_km(file):
    """{the letters of z: km} of the lines of the two first kinds in a place's tiles of zoom LOOK: the main roads that the map has to draw there, by the kinds for which a line is not drawn."""
    got = collections.Counter(); zig = lambda n: (n >> 1) ^ -(n & 1)
    def value(b):  # of a property: text or a whole number; nothing else is asked for here
        k, i = read(b, 0)
        if k & 7 == 2: n, i = read(b, i); return b[i:i + n].decode("utf-8")
        return (zig(read(b, i)[0]) if k >> 3 == 6 else read(b, i)[0]) if k & 7 == 0 else None
    with open(file, "rb") as f:
        for (z, x, y), data in all_tiles(MmapSource(f)):  # in the order of the zooms
            if z > LOOK: break
            if z < LOOK: continue
            if data[:2] == b"\x1f\x8b": data = gzip.decompress(data)
            lat = math.atan(math.sinh(math.pi * (1 - 2 * (y + 0.5) / 2 ** z)))
            for _, layer in parts(data):
                keys, values, features, extent = [], [], [], 4096
                for k, v in parts(layer):
                    if k == 2: features.append(v)
                    elif k == 3: keys.append(v.decode("utf-8"))
                    elif k == 4: values.append(v)
                    elif k == 5: extent = v
                km = 40075.016686 * math.cos(lat) / 2 ** z / extent
                for feature in features:
                    tags, kind, shape = b"", 0, b""
                    for k, v in parts(feature):
                        if k == 2: tags = v
                        elif k == 3: kind = v
                        elif k == 4: shape = v
                    if kind != 2: continue
                    i, t = 0, []
                    while i < len(tags): n, i = read(tags, i); t.append(n)
                    says = {keys[a]: value(values[b]) for a, b in zip(t[::2], t[1::2]) if keys[a] in ("c", "z")}
                    if not isinstance(says.get("c"), int) or says["c"] > 2: continue
                    i, px, py, length = 0, 0, 0, 0.0
                    while i < len(shape):
                        c, i = read(shape, i)
                        for _ in range(c >> 3 if c & 7 != 7 else 0):
                            dx, i = read(shape, i); dy, i = read(shape, i); dx, dy = zig(dx), zig(dy)
                            if c & 7 == 2: length += math.hypot(dx, dy)
                            px, py = px + dx, py + dy
                    got[says.get("z") or ""] += length * km
    return got


def short(name): return name if len(name) <= 30 else "license"  # beside each value in the panel, where a long name would push the rest away


def main(*asked):
    t0, home = time.time(), shapes.folder(); out, here = home / "tiles", home / "places"; out.mkdir(exist_ok=True); names, missing = asked_or_all(asked, here)
    old = json.loads((out / "streets.json").read_text(encoding="utf-8")) if (out / "streets.json").exists() else {}; told = {"zooms": pack.ZOOMS, "cut": CUT, "every": not asked and not missing}  # every: these are all places that the edition has, so the squares can go everywhere
    used, records = drawn(home, names)
    files = [f for p in names if (f := here / f"{p}.pmtiles").exists()]; told["files"] = write(files, out, "roads"); print(len(files), "places,", [round(f["bytes"] / 1e6, 1) for f in told["files"]], "MB", round(time.time() - t0), "s", flush=True)
    km = json.loads((shapes.places.folder("COVERAGE_MAP") / "page/coverage.json").read_text(encoding="utf-8"))["places"]; on_map = {"GB": "UK"}
    told["places"] = [k for p in names if (k := on_map.get(p, p)) in km and km[k].get("ua", 0) >= MOST * km[k]["a"]]
    main = {on_map.get(p, p): main_km(f) if (f := here / f"{p}.pmtiles").exists() else {} for p in names}
    told["late"] = {l: sorted(k for k, got in main.items() if k in km and sum(v for z, v in got.items() if l not in z) < FEW * km[k]["a"]) for l in once.KINDS if l != "m"}
    told["sources"] = [{"id": i, "publisher": (r := records[i])["publisher"], "page": r["landing_url"], "license": short(r["license"]["name"]), "terms": r["license"]["url"]} if (i, t) in used else None for i, t in shapes.numbers()]
    if "ground" in old: told["ground"] = old["ground"]
    (out / "streets.json").write_text(json.dumps(told, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"); print(len(names), "places, streets.json", (out / "streets.json").stat().st_size // 1000, "KB", round(time.time() - t0), "s")


if __name__ == "__main__": main(*sys.argv[1:])
