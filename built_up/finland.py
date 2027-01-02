"""Finland: which side of the town signs is a road on? No file says it; Digiroad has the signs E22 (built-up area begins) and E23 (ends), 4,956 of them without Åland.

    uv run --with duckdb --with scipy --with numpy built_up/finland.py <folder with links_*, signs_*, limits_*.parquet> <converted fi_digiroad_nopeusrajoitus folder> <out.parquet>

Links are cut at the signs. A sign says "inside" of the piece on one side of the cut and "outside" of the other; a piece without a sign gets the side of the nearest one along the roads, without passing a cut.
`reach_m` is that distance. `gap_m` is how much farther the nearest sign that says the opposite is, again without passing a cut (infinite if there is none).
The state's road register says "general limit in built-up areas" or "outside" for some stretches: that is the test, and it is not used for the split.
"""
import glob
import sys

import duckdb
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

folder, converted, out = sys.argv[1:]
db = duckdb.connect(config={"geometry_minimum_shredding_size": -1})
db.execute("set threads = 3; set memory_limit = '4GB'")
# roads for cars: no paths, tracks, service openings; private roads stay in, for they lead on; built and open
db.execute(f"""create table links as select distinct on (id) id, cls, adm, typ, len, x1, y1, x2, y2 from read_parquet('{folder}/links_*.parquet')
    where cls not in (7, 8) and typ not in (8, 9, 12, 13) and state not in (1, 2) and len > 0""")
db.execute(f"""create table signs as select distinct id, round(greatest(0.01, least(m, len - 0.01)), 2) m, (t = 'E22') = (dir = 4) in_after from read_parquet('{folder}/signs_*.parquet') s join links using (id) where t in ('E22', 'E23') and dir in (3, 4)""")
# two signs that contradict each other within 30 m on one link (E23 of one way beside E22 of the other is the normal pair and agrees)
db.execute("""create table parts as with c as (select id, 0.0 m from links union select id, m from signs), n as (select id, m a, lead(m) over (partition by id order by m) nb from c)
    select row_number() over (order by id, a) - 1 pid, id, a, coalesce(nb, len) b, a = 0 first, nb is null last, x1, y1, x2, y2 from n join links using (id)""")
db.execute("""create table nodes as select row_number() over (order by x, y) - 1 nid, x, y from (select x1 x, y1 y from links union select x2, y2 from links)""")
n_nodes = db.execute("select count(*) from nodes").fetchone()[0]
p = db.execute("""select pid, a, b, first, last, n1.nid s, n2.nid e from parts join nodes n1 on n1.x = x1 and n1.y = y1 join nodes n2 on n2.x = x2 and n2.y = y2 order by pid""").fetchnumpy()
label = db.execute("""select p.pid, bool_or(case when s.m = p.a then s.in_after else not s.in_after end) says_in, bool_or(case when s.m = p.a then not s.in_after else s.in_after end) says_out
    from parts p join signs s on s.id = p.id and (s.m = p.a or s.m = p.b) group by 1 order by 1""").fetchnumpy()
n = len(p["pid"])
print("pieces", n, "nodes", n_nodes, "labelled", len(label["pid"]), "of them with both", int((label["says_in"] & label["says_out"]).sum()))
length = p["b"] - p["a"]
# every piece is a node too: half its length to each end that is not a cut
rows, cols, w = [], [], []
for end, open_end in ((p["s"], p["first"]), (p["e"], p["last"])):
    k = np.flatnonzero(open_end)
    rows.append(n_nodes + k), cols.append(end[k]), w.append(length[k] / 2 + 0.01)
size = n_nodes + n + 2
clean = ~(label["says_in"] & label["says_out"])
for source, which in ((size - 2, label["says_in"] & clean), (size - 1, label["says_out"] & clean)):
    k = label["pid"][which].astype(int)
    rows.append(np.full(len(k), source)), cols.append(n_nodes + k), w.append(np.full(len(k), 0.01))
g = coo_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))), shape=(size, size)).tocsr()
near = {}
for name, source in (("inside", size - 2), ("outside", size - 1)):
    other = size - 1 if source == size - 2 else size - 2
    h = g.copy()
    h.data[h.indptr[other]:h.indptr[other + 1]] = np.inf  # no way through the other source
    near[name] = dijkstra(h, directed=False, indices=source)[n_nodes:n_nodes + n]
db.register("near", {"pid": p["pid"], "d_in": near["inside"], "d_out": near["outside"]})
db.execute(f"""copy (select id, a, b, d_in, d_out, case when isinf(d_in) and isinf(d_out) then null else d_in < d_out end inside, least(d_in, d_out) reach_m, abs(d_in - d_out) gap_m
    from parts join near using (pid)) to '{out}' (format parquet)""")
files = [f for f in glob.glob(f"{converted}/speed_limits/*.parquet") if "/._" not in f]
db.execute("""create table truth as select route_id id, route_from a, route_to b, json_extract_string(extra, '$.register_class') c from read_parquet(?)
    where json_extract_string(extra, '$.register_class') in ('Yleisrajoitus taajamassa', 'Yleisrajoitus taajaman ulkopuolella') and applies_when is null""", [files])
db.execute(f"create view split as from read_parquet('{out}')")
print("register | split says | km | by distance to the sign")
print(db.execute("""select c, inside, case when reach_m < 1000 then '< 1 km' when reach_m < 5000 then '1-5 km' else 'farther' end reach, round(sum(least(t.b, s.b) - greatest(t.a, s.a)) / 1000) km
    from truth t join split s on s.id = t.id and least(t.b, s.b) > greatest(t.a, s.a) group by all order by 1, 2, 3""").fetchall())


def km(when="true"):
    return f"coalesce(sum((y - x) * share) filter ({when}), 0) / 1000"


# the limits themselves: basis unknown, the state's, the municipalities' and private roads; each direction with a row of its own counts half
db.execute("""create table lim as select source_record_id rid, route_id id, route_from a, route_to b, direction, round(speed_limit_kmh)::int v, list_contains(flags, 'differs_from_general_limit') flagged,
        json_extract_string(extra, '$.road_authority') owner, road_name, filename from read_parquet(?, filename = true) where basis = 'unknown' and speed_limit_kmh is not null and applies_when is null and route_to > route_from and filename not like '%FI-01%'""", [files])
db.execute("""create table pieces as with e as (select id, x, lead(x) over (partition by id order by x) y from (select distinct id, round(x, 2) x from (select id, unnest([a, b]) x from lim union all select id, unnest([a, b]) from split semi join lim using (id)))),
    p as (select id, x, y, (x + y) / 2 m from e where y - x > 0.05)
    select p.id, p.x, p.y, l.* exclude (id, a, b, filename), s.inside, s.reach_m, s.gap_m, 1.0 / count(*) over (partition by p.id, p.x) share, if(s.inside, 50, 80) general
    from p join lim l on l.id = p.id and p.m between l.a and l.b left join split s on s.id = p.id and p.m between s.a and s.b""")
db.execute(f"copy pieces to '{out.replace('.parquet', '_pieces.parquet')}' (format parquet)")
print("owner | sign within | side | km | exactly the general limit | 20 | another | of these, not flagged today")
for r in db.execute(f"""select owner, case when reach_m < 1000 then '1 km' when reach_m < 5000 then '5 km' else 'farther' end reach, if(inside, 'inside', 'outside') side, {km()}, {km('v = general')}, {km('v = 20')}, {km('v not in (general, 20)')},
        {km('v not in (general, 20) and not flagged')} from pieces group by all order by 1, 2, 3""").fetchall():
    print(*r[:3], *(f"{x:,.0f}" for x in r[3:]), sep=" | ")
print("1 km, municipal, not flagged though another:", db.execute(f"select inside, v, round({km()}, 1) from pieces where reach_m < 1000 and owner = 'municipality' and v not in (general, 20) and not flagged group by all order by 3 desc").fetchall())
