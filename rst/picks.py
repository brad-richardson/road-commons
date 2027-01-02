"""Finds picks without an order in the SQL that makes the tables. tests/test_same_again.py runs it over all configs.

DuckDB works in threads, so `any_value(x)`, `list(x)` or `limit 1` can give another row each time, and the same raw files another table. Write instead
  the_one(x)                      where a group can have only one value: the conversion stops if it has two (see convert.connect)
  first(x order by a, b)          where one has to be picked; the order must leave no ties that matter
  list(x order by x)              also string_agg, mode, ST_Union_Agg, and sum or avg of fractions, whose last digit depends on the order
  arg_max(x, (a, x))              where two rows can have the same a
`row_number() over ()` is the line number only right after a file reader, never after a join or a group."""
import re

ORDERED = "any_value|arbitrary|first|last|list|array_agg|string_agg|group_concat|mode|ST_Union_Agg|ST_Collect_Agg|row_number|lag|lead|first_value|last_value|nth_value"
CALL = re.compile(rf"(?<![\w.])({ORDERED}|json_group_object|json_group_array)\s*\(|\blimit\s+\d|\bdistinct\s+on\b", re.I)
READER = re.compile(r"\s*over\s*\(\s*\)(?: as \w+)?(?:, [\w*' ]+)* from read_\w+\(", re.I)
CONVERT = ("read", "from_members", "columns", "extra", "flags", "geometry", "overlay", "events", "members")


def closed(sql, i):
    """The place after the bracket that closes the one at i."""
    deep = 0
    for j in range(i, len(sql)):
        deep += (sql[j] == "(") - (sql[j] == ")")
        if not deep:
            return j + 1
    return len(sql)


def texts(cfg):
    """All SQL of a config that makes rows, not the SQL that checks them (`expected`, `sample`)."""
    def walk(v):
        if isinstance(v, dict):
            for x in v.values(): yield from walk(x)
        elif isinstance(v, list):
            for x in v: yield from walk(x)
        elif isinstance(v, str):
            yield re.sub(r"\s+", " ", v)
    for k in CONVERT:
        yield from walk(cfg.get(k))
    for t in (cfg.get("tables") or {}).values():
        yield from walk({k: v for k, v in t.items() if k not in ("expected", "sample", "note", "notes")})


def unordered(sql):
    """The picks in a piece of SQL that have no order."""
    out = []
    for m in CALL.finditer(sql):
        name = (m[1] or m[0]).lower()
        if not m[1]:
            rest = sql[m.end():]
            before = sql[:m.start()]
            if name.startswith("limit") and re.search(r"order by [^()]*(?:\([^()]*(?:\([^()]*\)[^()]*)*\)[^()]*)*$", before, re.I): continue
            if name.startswith("distinct") and re.match(r"[^;]*?\border by\b", rest, re.I): continue
            out.append(sql[max(0, m.start() - 20):m.end() + 40])
            continue
        end = closed(sql, m.end() - 1)
        call, rest = sql[m.start():end], sql[end:]
        if over := re.match(r"\s*over\s*(\(|\w+)", rest, re.I):
            window = rest[over.start(1):closed(rest, over.start(1))] if over[1] == "(" else (re.search(rf"\bwindow\b.*?\b{over[1]} as (\(.*)", sql, re.I) or [""] * 2)[1]
            if "order by" in window[:closed(window, 0) if window else 0].lower() or name == "row_number" and READER.match(rest): continue
        elif re.search(r"\border by\b", call, re.I) or name == "list" and (re.search(r"list_sort\($", sql[:m.start()], re.I) or re.search(r"list_sort\(list_distinct\(flatten\($", sql[:m.start()], re.I)): continue
        out.append(call + rest[:12])
    return out


def found(cfg):
    return [p for t in texts(cfg) for p in unordered(t)]
