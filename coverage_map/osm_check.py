"""Are the lines of a converted source OpenStreetMap's? One command for one source, to be run before a table with lines is called ready:

uv run --with pyarrow,numpy,numba,shapely python coverage_map/osm_check.py <source> [--areas US-RI,US-DE]
uv run --with pyarrow,numpy,numba,shapely python coverage_map/osm_check.py <source> [--areas US-PR] --verdict shared|unclear|from_osm --reason "..."

It holds every state or area against the points on Overture's roads that the coverage map keeps ($COVERAGE_MAP/points/world), downloads nothing and changes no table. It writes one row per file into rst/osm_checks.csv, where
publish-check looks for it. The method is that of osm_copies.py: 600 lines spread over the area, each with the constant step between two datums taken off too; and every line that was written with 7 decimals, as OpenStreetMap writes them.
uv run --with pyarrow,numpy,numba,shapely python coverage_map/osm_check.py --sums    writes rst/osm_lines.csv for the tables that rst/osm_checks.csv describes to the last digit and that have no line there yet: with it a table that is converted again on another processor need not be compared again
The second form writes down what a person found out after a `yes`. --all does every source (3 minutes on 2026-12-23: 658 files, 82 million lines, 3 processes); one source takes seconds."""
import argparse, collections, csv, datetime, json, os, pathlib, shutil, sys, tempfile

if __name__ == "__main__":  # osm_copies.py reads these when it is loaded, here and in the processes that it starts
    os.environ |= {"OSM_AREAS": "1", "OSM_LINES": "600", "OSM_RUN": "one", "OSM_COPIES": tempfile.mkdtemp(prefix="osm-check-", dir=os.environ.get("RST_TMP") or None)}
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent), str(pathlib.Path(__file__).resolve().parent.parent)]
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import numpy as np, pyarrow.parquet as pq, shapely
import osm_copies as oc
from rst import osm_checks
from rst.convert import connect

FEW, PCT, LINES, KM = 30, 1.5, 5, 5.0  # fewer lines beside a road tell nothing; from here on a share is no chance (unrelated sources: 0 to 1%); or this many km of lines written as OpenStreetMap writes them


SPAWN = get_context("spawn")  # new processes read OSM_RUN as it is now; Linux's forkserver keeps the value from before, and `net` then overwrote the sample

def on_road(g, near):
    """Whether more than half of the points beside a line are within 3 cm of it, of at least 3: a short line with one point meets it by chance now and then."""
    n = oc.by_points(g, near)[0]; return (n[:, 0] >= 3) & (n[:, 1] * 2 > n[:, 0])


def judge(sampled, near, net=None, km=()):
    """What the sampled lines say, and `net`, the lines written with 7 decimals (None if all of the table is)."""
    r = oc.row_points(sampled, near) if len(sampled) else {"point_lines": 0, "point_lines_3cm_pct": "", "step_m": "", "stepped_lines_3cm_pct": ""}
    share, moved = r["point_lines_3cm_pct"], r["stepped_lines_3cm_pct"]; best = max(share or 0, moved or 0); hits = np.zeros(0, bool)
    if net is not None and len(net):
        hits = on_road(net, near); _, d, line, dx, dy = oc.by_points(net[:20000], near); own_step = oc.common_step(oc.shifted(line, d, dx, dy, len(net)))[0]
        for step in ([float(v) for v in r["step_m"].split()] if r["step_m"] else None, own_step):  # the sample may have too few of them to show the step
            if step is not None and len(step): hits |= on_road(oc.moved(net, step), near)
    far = float(np.nansum(np.asarray(km, float)[hits])) if len(hits) else 0.0
    yes = best >= PCT and best * r["point_lines"] / 100 >= LINES - 0.5 or hits.sum() >= 3 or far >= KM
    return {"tested": r["point_lines"], "on_road_pct": share, "step_m": r["step_m"], "on_road_without_step_pct": moved, "of_them_on_road": int(hits.sum()), "of_them_on_road_km": round(far, 1),
            "finding": "yes" if yes else "too few" if r["point_lines"] < FEW else "no"}, r


def keep(new, old):
    """A person's verdict holds until the lines match clearly more than they did when it was given."""
    top = lambda r: max(float(r["on_road_pct"] or 0), float(r["on_road_without_step_pct"] or 0)); more = lambda a, b, by: a > 1.5 * b + by
    if old and old["verdict"] and new["finding"] == "yes" and not more(top(new), top(old), 1) and not more(float(new["of_them_on_road_km"]), float(old["of_them_on_road_km"] or 0), KM):
        return {"verdict": old["verdict"], "reason": old["reason"]}
    return {"verdict": "", "reason": ""}


def compare(files, today):
    """files: {(source, table, area): path}. The rows for osm_checks.csv, and what helps to tell the direction."""
    jobs = {(s, f"{t}@{a}"): [f] for (s, t, a), f in files.items()}; none = np.empty(0, np.int64)
    with ProcessPoolExecutor(3, mp_context=SPAWN) as ex:
        list(ex.map(oc.one_sample, [(k, v, none) for k, v in jobs.items()])); (oc.RUN / "net").mkdir(parents=True, exist_ok=True)
        # `net` writes its lines where `sample` does, so it gets a folder of its own
        os.environ["OSM_RUN"] = "net"
    with ProcessPoolExecutor(3, mp_context=SPAWN) as ex: N = {(r["source"], r["table"]): r for r in ex.map(oc.one_net, jobs.items())}
    os.environ["OSM_RUN"] = "one"
    for f in (oc.WORK / "net/sample").glob("[!.]*.parquet"): (oc.RUN / "sample").mkdir(parents=True, exist_ok=True); shutil.move(f, oc.RUN / "sample" / f"net+{f.name}")
    if not any((oc.RUN / "sample").glob("[!.]*.parquet")): return {}, {}
    oc.points(); near = oc.near_points() if any((oc.RUN / "near").glob("[!.]*.parquet")) else None; out, more = {}, {}; con = connect()
    if near is None: print("no road of the coverage map near these lines")
    geom = lambda t: np.array([a if a.geom_type != "GeometryCollection" else shapely.multilinestrings([b for b in a.geoms if b.geom_type == "LineString"]) for a in shapely.from_wkb(np.array(t["geometry"].to_pylist(), dtype=object))], dtype=object)
    for (s, t, a), f in files.items():
        r = N[s, f"{t}@{a}"]; p, q = (oc.RUN / "sample" / f"{x}{s}.{t}@{a}.parquet" for x in ("", "net+")); own = r["long_lines"] and r["net_lines"] >= 0.9 * r["long_lines"]
        if not r["lines"]: continue
        lines = geom(pq.read_table(p)) if p.exists() else np.empty(0, object); net = pq.read_table(q) if q.exists() and not own else None
        if near is None: found, more[s, t, a] = {"tested": 0, "finding": "too few"}, {}
        else: found, more[s, t, a] = judge(lines, near, None if net is None else geom(net), [] if net is None else net["km"].to_pylist())
        n, h = osm_checks.lines_of(con, f)
        out[s, t, a] = dict.fromkeys(osm_checks.FIELDS, "") | dict(source=s, table=t, area=a, checked_on=today, lines=str(n), lines_hash=h, written_with_7_decimals="all, its own form" if own else r["net_lines"]) | found
    return out, more


def add_sums(files=None):
    """osm_lines.csv, for `files` or for every converted table. A table whose lines are not those of its row gets nothing: nobody compared them."""
    rows, con, found = osm_checks.read(), connect(), osm_checks.sums()
    for k, r in rows.items():
        f = (files or {}).get(k) if files is not None else oc.OUT / k[0] / k[1] / f"{k[2]}.parquet"
        if f and f.exists() and (*k, r["lines_hash"]) not in found and osm_checks.lines_of(con, f) == (int(r["lines"]), r["lines_hash"]): found[*k, r["lines_hash"]] = osm_checks.sums_of(con, f)
    osm_checks.write_sums(found, rows); return len(osm_checks.sums())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("source", nargs="?"); p.add_argument("--all", action="store_true"); p.add_argument("--sums", action="store_true"); p.add_argument("--areas"); p.add_argument("--verdict", choices=osm_checks.VERDICTS[1:]); p.add_argument("--reason")
    a = p.parse_args(); areas = a.areas.split(",") if a.areas else None
    if a.sums: return print(add_sums(), "tables have their sums in", osm_checks.SUMS)
    if bool(a.source) == a.all or bool(a.verdict) != bool(a.reason) or a.verdict and a.all: p.error("one source, or --all; --verdict and --reason go together")
    rows = osm_checks.read()
    if a.verdict:
        hit = [k for k, r in rows.items() if k[0] == a.source and r["finding"] == "yes" and (not areas or k[2] in areas)]
        if not hit: p.error("no file of this source has a finding to judge")
        for k in hit: rows[k] |= {"verdict": a.verdict, "reason": a.reason}
        osm_checks.write(rows); return print("written for", ", ".join("/".join(k[1:]) for k in hit))
    files = {(f.parts[-3], f.parts[-2], f.stem): f for f in sorted(oc.OUT.glob("*/*/*.parquet" if a.all else f"{a.source}/*/*.parquet"))
             if not f.name.startswith("._") and not f.parts[-3].startswith("release") and "geometry" in pq.read_schema(f).names and (not areas or f.stem in areas)}
    if not files: p.error(f"no table with places in {oc.OUT / (a.source or '')}")
    new, more = compare(files, datetime.date.today().isoformat())
    for k in files: rows.pop(k, None) if k not in new else rows.update({k: new[k] | keep(new[k], rows.get(k))})
    osm_checks.write(rows); add_sums({k: files[k] for k in new})
    show = [k for k in new if a.source or new[k]["finding"] != "no"]
    for k in show:
        r, m = rows[k], more[k]; print(f"{'/'.join(k)}: {r['finding'].upper() if r['finding'] == 'yes' else r['finding']}; {r['tested']} lines tested, on the road {r['on_road_pct'] or 0}%" + (f", {r['on_road_without_step_pct']}% with a step of {r['step_m']} m taken off" if r["step_m"] else "")
              + f"; written with 7 decimals {r['written_with_7_decimals']}, of them on the road {r['of_them_on_road'] or 0} ({r['of_them_on_road_km'] or 0} km)" + (f"; distance {m.get('stepped_cm') or m.get('match_cm')} cm, rounded to 6 decimals {m.get('stepped_rounded_6_cm') or m.get('match_rounded_6_cm')} cm; vertices on the net of 7 decimals {m.get('on_net_pct') or 0}%" if r["finding"] == "yes" else "") + (f"; {r['verdict']}: {r['reason']}" if r["verdict"] else ""))
    print(len(new), "files with lines;", dict(collections.Counter(r["finding"] for r in new.values())), "; written to", osm_checks.FILE)


if __name__ == "__main__":
    try: main()
    finally: shutil.rmtree(os.environ["OSM_COPIES"], ignore_errors=True)
