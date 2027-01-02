"""Steps 1 and 2 of the map of single roads for every place of the edition, the largest first. It goes on where it stopped: a place whose tiles are there is left out.

STREET_FREE=252 uv run --no-project --with pmtiles,duckdb,pyyaml,numpy,numba,shapely,pyarrow python street_map/every.py            places side by side while they fit in 25 GB of memory together
uv run ... python street_map/every.py --memory 12 --side 3 [place]...    --memory, --side: the most GB and the most places at a time. --list only names them

STREET_FREE: GB that must stay free on the disk of $STREET_MAP; below it no new place is begun, and those at work go on. The text of a place goes as soon as it is packed. What a place took is in places/<place>.json. It runs at low priority. Then join.py.
"""
import csv, json, os, pathlib, shutil, subprocess, sys, threading, time

import shapes

HERE = pathlib.Path(__file__).resolve().parent
NEEDS = lambda mb: 5 + mb / 180  # GB of memory that a place may take, by the MB of its tables; a little more than was measured: France 12.9 (1,852 MB), Sweden 11.6 (1,742), the Netherlands 9.9 (955)


def places_of(data):
    """{place: MB of its tables}, the largest first."""
    with open(shapes.LIST, newline="", encoding="utf-8") as f: taken = [r["source"] for r in csv.DictReader(f) if r["take"] == "yes"]
    size = {}
    for s in taken:
        for f in (data / "out" / s).glob("*/*.parquet"):
            if not f.name.startswith("."): p = shapes.place_of(f.stem); size[p] = size.get(p, 0) + f.stat().st_size / 1e6
    return dict(sorted(size.items(), key=lambda x: -x[1]))


def free(home): return shutil.disk_usage(home).free / 1e9


def one(place, home):
    t, most, low = time.time(), 0, free(home); log = home / "places" / f"{place}.log"; note = home / "places" / f"{place}.json"
    for step in ("shapes.py", "pack.py"):
        with open(log, "a") as f:
            p = subprocess.Popen([sys.executable, str(HERE / step), place], stdout=f, stderr=subprocess.STDOUT)
            while not (done := os.wait4(p.pid, os.WNOHANG))[0]: low = min(low, free(home)); time.sleep(1)
        most = max(most, done[2].ru_maxrss / (1e9 if sys.platform == "darwin" else 1e6)); p.returncode = done[1]  # so that Popen does not wait again
        if done[1]: return f"{step} failed: {log}"
    for f in (home / "lines" / place).glob("*.geojsonl"): f.unlink()
    s = json.loads((home / "lines" / place / "sources.json").read_text(encoding="utf-8")); mb = sum(f.stat().st_size for f in (home / "places").glob(f"{place}.pmtiles")) / 1e6
    note.write_text(json.dumps(x := {"seconds": round(time.time() - t), "rows": sum(r["rows"] for r in s), "km": sum(r["km"] for r in s), "MB": round(mb, 1), "memory_GB": round(most, 1), "lowest_free_GB": round(low)}) + "\n", encoding="utf-8"); log.unlink(); return x


def main(*args):
    value = lambda name, other: float(args[args.index(name) + 1]) if name in args else other; memory, side, least = value("--memory", 25), int(value("--side", 6)), float(os.environ.get("STREET_FREE", 0))
    asked = [a for i, a in enumerate(args) if not a.startswith("--") and (not i or args[i - 1] not in ("--side", "--memory"))]
    home, data = shapes.folder(), shapes.places.folder("RST_DATA"); (home / "places").mkdir(parents=True, exist_ok=True); every = places_of(data); todo = [p for p in every if (not asked or p in asked) and not (home / "places" / f"{p}.json").exists()]
    print(len(every), "places,", len(todo), "to do:", ", ".join(todo), flush=True)
    if "--list" in args: return
    os.nice(10); t, bad, at_work, turn = time.time(), {}, {}, threading.Condition()

    def work(p):
        try: x = one(p, home)
        except Exception as e: x = repr(e)
        with turn: print(p, x, round(time.time() - t), "s", flush=True); isinstance(x, str) and bad.update({p: x}); del at_work[p]; turn.notify()

    while todo:
        with turn:
            fits = lambda p: not at_work or len(at_work) < side and sum(at_work.values()) + NEEDS(every[p]) <= memory
            while not (p := next(filter(fits, todo), None)): turn.wait()  # the largest that fits
            if free(home) < least: bad |= {q: "not begun: too little room on the disk" for q in todo}; print("too little room on the disk:", ", ".join(todo), "not begun", flush=True); break
            todo.remove(p); at_work[p] = NEEDS(every[p]); threading.Thread(target=work, args=(p,)).start()
    with turn:
        while at_work: turn.wait()
    if bad: raise SystemExit(f"{len(bad)} places are not there: {', '.join(bad)}. Start it again for them")


if __name__ == "__main__": main(*sys.argv[1:])
