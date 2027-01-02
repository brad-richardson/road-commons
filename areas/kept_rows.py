"""Which rows of a table stay in a release beside another source, row by row: the lists for rules with `keep_rows` (rst/editions.py).

uv run --frozen --with numpy --with numba --with shapely --with pyarrow python areas/kept_rows.py [--to <folder>] [source ...]    these sources; without a name all that have such a rule
Writes rst/kept_rows/<source>.csv, the ids of the rows that stay, and rst/kept_rows/keys.csv, the tables that they were measured on and the km. A release stops when one of these tables has changed; `rst.release ready` then runs this again (rst/mend.py), with `--to`, which writes both files into another folder, keys.csv with these sources alone.

A row stays if the other table has no value beside at least half of its length. How "beside" is measured stands in areas/overlaps.py: a point every 100 m, the nearest line within 25 m (40 m on wide roads) that runs the same way.
Only rows that the rule's `keep` does not keep already are looked at. So what a release loses are the short ends of rows that the other table has for the most part (`km_lost`), and what it has twice
are the parts of the rows that stay where the other table has a value too (`km_twice`)."""
import argparse, csv, pathlib, sys

import overlaps as O  # sets the paths for the next ones
import duckdb, numpy as np, yaml

sys.path.insert(0, str(O.ROOT))
from rst import editions  # noqa: E402

FOLDER = O.ROOT / editions.KEPT
KEYS = ("source", "instead", "area", "table", "against", "rows", "key", "rows_against", "key_against", "rows_looked_at", "rows_kept", "km_looked_at", "km_kept", "km_lost", "km_twice")


def measure(A, B, wanted, other):
    """Metres of each row of A, and of these the metres that have one of the values `other` of B beside them. wanted, other: places in VALUES."""
    X, Y, U, V, Mt, R = A["points"]; there = np.zeros(len(X), bool); cut = np.flatnonzero(np.r_[True, A["block"][1:] != A["block"][:-1], True])
    for i, j in zip(cut[:-1], cut[1:]):
        P, Q = O.match.strokes_near(B["S"], X[i:j], Y[i:j])
        _, rows = O.beside(X[i:j], Y[i:j], U[i:j], V[i:j], R[i:j], P, Q, A["ramp"], B["ramp"], A["sense"], B["sense"], A["wide"], B["wide"], O.M.REACH, O.M.REACH_WIDE, O.TIE, O.M.ANGLE, O.SLOTS)
        there[i:j] = ((rows >= 0) & (~np.isnan(B["v"][:, other]).all(1))[rows]).any(1)
    has = (~np.isnan(A["v"][:, wanted]).all(1))[R]; n = len(A["v"])
    return np.bincount(R[has], Mt[has], n), np.bincount(R[has & there], Mt[has & there], n)


def rows_that_stay(con, source, folder, area, table, r, against):
    """([ids], the line for keys.csv)"""
    path, other = folder / table / f"{area}.parquet", O.lines.DATA / against
    names, about = O.VALUES[table], r.get("columns")
    if about: wanted = [names.index("lanes" if c in ("lanes_forward", "lanes_backward") else c) for c in about]
    else: wanted = list(range(len(names)))
    family = {k for c in wanted for f in (O.LANES, O.WIDTHS, (names[c],)) if names[c] in f for k in f if k in names}
    scope = f"not coalesce(({r['keep']}), false)" if r.get("keep") else "true"
    ids = [i for i, in con.execute(f"select source_record_id from {O.rows(path)} where {scope} and {editions.value(editions.columns_of(con, path), r, table)}").fetchall()]
    if len(set(ids)) != len(ids): raise SystemExit(f"{path}: ids stand more than once, so a list of them does not say which row")
    A, B = O.one(con, source, table, path, scope), O.one(con, against.split("/")[0], table, other, "true")
    km, both = measure(A, B, sorted(set(wanted)), sorted(names.index(k) for k in family))
    goes = {i for i, m, b in zip(A["id"], km, both) if m > 0 and 2 * b >= m}; at = np.array([i in goes for i in A["id"]], bool); stay = sorted(set(ids) - goes)
    ends = lambda x: round(float(x) / 1000, 1)
    return stay, dict(zip(KEYS, (source, r["id"], area, table, against, *editions.key(con, path, r, table), *editions.key(con, other, r, table), len(ids), len(stay), ends(km.sum()), ends(km[~at].sum()), ends((km - both)[at].sum()), ends(both[~at].sum()))))


def main(only, to=None):
    at = pathlib.Path(to or FOLDER)
    con = O.connect(); records = {r["id"]: r for p in O.ROOT.glob("sources/*.yaml") for r in yaml.safe_load(p.read_text()) or []}
    configs = {p.stem: yaml.safe_load(p.read_text()) for p in O.ROOT.glob("pipelines/*.yaml") if not p.name.startswith(".")}
    home = {i: s for s, c in configs.items() for i in (s, *(c.get("catalogue_ids") or []))}  # of a record, the source whose tables it describes
    keys = editions.read(O.ROOT, "keys.csv") if not to and (at / "keys.csv").exists() else []; at.mkdir(exist_ok=True, parents=True)
    for source, cfg in sorted(configs.items()):
        if only and source not in only: continue
        found, lines = [], []; folder = O.lines.DATA / source
        for table, area in ((t, a) for t in cfg["tables"] for a in cfg["areas"]):
            for r in editions.rules(records.get(source, {}), area, table):
                if not r.get("keep_rows"): continue
                other = O.lines.DATA / home[r["id"]] / table; near = [f for f in other.glob("*.parquet") if not f.name.startswith("._") and (f.stem == area or f.stem.startswith(area + "-") or area.startswith(f.stem + "-"))]
                if len(near) != 1: raise SystemExit(f"{source}, {area}: {len(near)} files of {r['id']} could be meant")
                stay, line = rows_that_stay(con, source, folder, area, table, r, str(near[0].relative_to(O.lines.DATA)))
                print({k: v for k, v in line.items() if "key" not in k}, flush=True); found.append(line); lines += [(r["id"], area, table, i) for i in stay]
        keys = [k for k in keys if k["source"] != source] + found
        if found:
            with open(at / f"{source}.csv", "w", newline="", encoding="utf-8") as f: w = csv.writer(f, lineterminator="\n"); w.writerow(("instead", "area", "table", "source_record_id")); w.writerows(lines)
        else: (at / f"{source}.csv").unlink(missing_ok=True)
    with open(at / "keys.csv", "w", newline="", encoding="utf-8") as f: w = csv.DictWriter(f, KEYS, lineterminator="\n"); w.writeheader(); w.writerows(sorted(keys, key=lambda k: [k[x] for x in KEYS[:4]]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("source", nargs="*"); p.add_argument("--to"); a = p.parse_args(); main(a.source, a.to)
