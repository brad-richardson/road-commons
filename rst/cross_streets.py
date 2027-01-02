"""Puts a table of street sections named in words ("Watt Av", "American River to Arden") on the lines of a street network that has node numbers -> the view `raw`, a row per section with its line.

In a config: `cross_streets: {table: SQL with id, street, section and the columns to keep, network: SQL with id, name, full_name, a, b (its nodes), metres, one_way, ours, line}`. The street is found by its full name ("WATT AVE"), a cross street
by its full name or by its name without the type ("ARDEN"), at a node that both share. The section is the shortest way along the street from the one to the other. A section with a street, a crossing or a way that is not found gets no row:
"I-80", "city limits" and "n/o 41st" are not streets, and nothing is guessed. Nor does one that fits in two places: the same names again in another town. `ours` says which lines a section can lie on, such as those the publisher of the table looks after. Column `one_way_share`: the part of the way on one-way lines, where the other side of a divided road is not in the row."""
import collections, heapq, re

from .convert import lit

TYPES = {"AV": "AVE", "AVENUE": "AVE", "BL": "BLVD", "ROAD": "RD", "STREET": "ST", "DRIVE": "DR", "LANE": "LN", "WY": "WAY", "EXPWY": "EXPY", "EXPRESSWAY": "EXPY", "PARKWAY": "PKWY"}


def plain(name):
    words = re.sub(r"[.,]", "", name.upper()).split()
    return " ".join(words[:-1] + [TYPES.get(words[-1], words[-1])]) if words else ""


def ends(section):
    """The two cross streets of "A to B", or None."""
    parts = re.split(r"\s+to\s+", section.strip(), flags=re.I)
    return parts if len(parts) == 2 else None


def places(lines):
    """The lines as groups that hang together: [{node}]"""
    near, left, groups = collections.defaultdict(set), set(), []
    for _, a, b, _ in lines: near[a].add(b); near[b].add(a); left |= {a, b}
    while left:
        todo, group = [min(left)], set()
        while todo:
            at = todo.pop()
            if at not in group: group.add(at); todo += near[at] - group
        groups.append(group); left -= group
    return groups


def way(lines, start, goal):
    """The numbers of the lines on the shortest way from a node of `start` to one of `goal`, or None. lines: [(number, a, b, metres)]"""
    if start & goal: return None  # the two meet the street at the same place, so which way is meant is open
    near = collections.defaultdict(list)
    for n, a, b, m in lines: near[a].append((b, n, m)); near[b].append((a, n, m))
    queue, seen = [(0.0, a, ()) for a in sorted(start)], set()
    while queue:
        metres, at, path = heapq.heappop(queue)
        if at in goal: return list(path)
        if at in seen: continue
        seen.add(at)
        for b, n, m in near[at]:
            if b not in seen: heapq.heappush(queue, (metres + m, b, (*path, n)))


def place(table, network):
    """{id of a section: [numbers of lines, in order]}. table: [(id, street, section)]; network: [(number, name, full_name, a, b, metres, ours)]"""
    streets, names = collections.defaultdict(list), collections.defaultdict(set)
    for n, name, full, a, b, m, ours in network:
        if ours: streets[plain(full or "")].append((n, a, b, m))
        for node in (a, b): names[node] |= {(name or "").upper(), plain(full or "")}
    found = {}
    for i, street, section in table:
        lines, two = streets.get(plain(street)), ends(section)
        if not lines or not two: continue
        nodes = {x for _, a, b, _ in lines for x in (a, b)}
        start, goal = ({x for x in nodes if names[x] & {plain(e), re.sub(r"[.,]", "", e.upper()).strip()} - {""}} for e in two)
        both = [g for g in places(lines) if g & start and g & goal]
        path = way(lines, start & both[0], goal & both[0]) if len(both) == 1 else None
        if path: found[i] = path
    return found


def prepare(con, cfg, area, folder):
    c = cfg["cross_streets"]
    for name in ("table", "network"): con.execute(f"create or replace temp table {name}_ as {c[name].replace('{dir}', str(folder))}")
    found = place(con.execute("select id, street, section from table_ order by id").fetchall(), con.execute("select id, name, full_name, a, b, metres, ours from network_ order by id").fetchall())
    con.execute("create or replace temp table ways_ (id bigint, line_id bigint, i int)")
    con.executemany("insert into ways_ values (?, ?, ?)", [(i, n, k) for i, path in found.items() for k, n in enumerate(path)])
    con.execute(f"""create or replace temp view raw as select {lit(area)} as area, t.*, w.* exclude (id) from table_ t join (select ways_.id, ST_LineMerge(ST_Collect(list(line order by i))) as line, sum(metres) as metres,
        sum(metres) filter (one_way) / sum(metres) as one_way_share, list(line_id order by i) as line_ids, arg_max(other, metres) as other from ways_ join network_ n on n.id = line_id group by 1) w using (id)""")
