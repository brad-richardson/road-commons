"""Draws the places of a country's test and lists for each the signs a driver passes last on every way in. The rule is in README.md.

    uv run --with duckdb --with numpy built_up/last_signs.py <NL|FI> <pieces.parquet> <net> <signs> <out.jsonl> [extra SQL condition] [seed] [reach in m]

net: id, x1, y1, x2, y2, len. signs: id, m (metres along the section), up (true: for traffic along the line), what (text). A sign within 15 m of the first one met stands with it.
An end of limit does not stop the walk: what was passed before it matters too.
"""
import collections
import heapq
import json
import sys

import duckdb
import numpy as np

country, pieces, net, signs, out, *more = sys.argv[1:]
WHERE = {"NL": "v not in (general, 15) and not flagged", "FI": "owner = 'municipality' and reach_m < 1000 and v not in (general, 20) and not flagged"}[country]
if more and more[0]:
    WHERE += f" and ({more[0]})"
db = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
db.execute("set threads = 3; set memory_limit = '4GB'")
pop = db.execute(f"select id::varchar, x, y, share, v, general, inside, rid, road_name, {'kind' if country == 'NL' else 'reach_m'} from read_parquet('{pieces}') where {WHERE} order by id, x, rid").fetchall()
weight = np.array([(r[2] - r[1]) * r[3] for r in pop])
rng = np.random.default_rng(int(more[1]) if len(more) > 1 else 20261223)
at = rng.uniform(0, weight.sum(), 100)
index = np.searchsorted(np.cumsum(weight), at)
print("km", round(weight.sum() / 1000, 1))
ends, segment = collections.defaultdict(list), {}
for i, x1, y1, x2, y2, length, name in db.execute(f"select id::varchar, x1, y1, x2, y2, len, name from read_parquet('{net}')").fetchall():
    segment[i] = ((x1, y1), (x2, y2), length, name)
    ends[(x1, y1)].append((i, False)), ends[(x2, y2)].append((i, True))
on = collections.defaultdict(list)
for i, m, up, what in db.execute(f"select id::varchar, m, up, what from read_parquet('{signs}')").fetchall():
    on[i, up].append((m, what))


def walk(i, m, limit):
    """Backwards from metre m of section i along every way in; [(metres, turns off the road's name, signs)], nearest first."""
    found, heap, seen, n = [], [], set(), 0
    for up in (True, False):
        heapq.heappush(heap, (0.0, n := n + 1, i, up, m, 0, ""))
    home = segment[i][3]
    while heap and len(found) < 12:
        d, _, i, up, m, turns, before = heapq.heappop(heap)
        if (i, up) in seen and d > 0 or d > limit:
            continue
        seen.add((i, up))
        a, b, length, name = segment[i]
        turns += name != home
        behind = sorted(((d + (m - s if up else s - m), what) for s, what in on[i, up] if (s <= m if up else s >= m)), key=lambda t: t[0])
        stop = False
        while behind:
            here = [w for q, w in behind if q <= behind[0][0] + 15]
            text = before + " + ".join(sorted(set(here)))
            if all(w.startswith("end") for w in here):
                before, behind = text + " < ", [t for t in behind if t[0] > behind[0][0] + 15]
                continue
            found.append((round(behind[0][0]), turns, text))
            stop = True
            break
        if stop:
            continue
        node, d = (a, d + m) if up else (b, d + length - m)
        for j, at_end in ends[node]:
            if j != i:
                heapq.heappush(heap, (d, n := n + 1, j, at_end, segment[j][2] if at_end else 0.0, turns, before))
    return found


with open(out, "w") as fh:
    for q, k in enumerate(index, 1):
        i, x, y, _, v, general, inside, rid, name, kind = pop[k]
        m = rng.uniform(x, y)
        far = int(more[2]) if len(more) > 2 else 5000 if kind in ("autosnelweg", "autoweg") else 3000
        a, b, length, _ = segment[i]
        fh.write(json.dumps({"q": q, "id": i, "m": round(m), "len": round(length), "v": v, "general": general, "inside": inside, "kind": kind, "name": name, "start": a, "ways": walk(i, min(m, length), far)}, ensure_ascii=False) + "\n")
