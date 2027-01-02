"""Settings of a pipeline or a catalogue record on their way into SQL: the one place where they are checked and quoted.

A setting is one of four kinds:
  text        lit() puts it in quotes, whatever it holds
  number      number(), span(): only a real number passes
  name        name(), one_of(), quoted(): of a table, column or extension
  SQL         by design: `read`, `columns`, `where`, `value` and others, see rst/README.md. They go in as they are, so whoever writes one can do all that DuckDB can
What does not fit stops with a message that says which source and which setting. `where` is that name."""
import math, re

BARE = r"-?\d+(?:\.\d+)?|null|true|false"  # what an area's value may be where the SQL has no quotes around it
QUOTES = re.compile(r"""--[^\n]*|/\*.*?\*/|\$(\w*)\$.*?\$\1\$|\b[eE]'(?:[^'\\]|\\.|'')*'|(?P<text>'(?:[^']|'')*')|(?P<name>"(?:[^"]|"")*")""", re.S)


def unfit(where, need, v):
    return ValueError(f"{where} has to be {need}, not {v!r}")


def inner(v):
    """For a place that already stands between single quotes."""
    return str(v).replace("'", "''")


def lit(v):
    return f"'{inner(v)}'"


def code(v, where):
    """A publisher's code as SQL text. YAML reads a bare NO or 2020-01-01 as something else than text, and that would never match."""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        raise unfit(where, "text or a number (put it in quotes)", v)
    return lit(v)


def number(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or isinstance(v, float) and not math.isfinite(v):
        raise unfit(where, "a number", v)
    return v


def span(v, where):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise unfit(where, "two numbers, [lowest, highest]", v)
    return tuple(number(x, where) for x in v)


def name(v, where, pattern=r"[A-Za-z_]\w*", need="a plain name of letters, digits and _"):
    if not isinstance(v, str) or not re.fullmatch(pattern, v, re.A):
        raise unfit(where, need, v)
    return v


def file_name(v, where):
    """Ids of sources and areas: they become parts of paths, which stand in SQL in dozens of places."""
    return name(v, where, r"\w[\w-]*", "a plain name of letters, digits, _ and -")


def one_of(v, words, where):
    if not isinstance(v, str) or v not in words:
        raise unfit(where, f"one of {', '.join(words)}", v)
    return v


def quoted(v, where):
    """A column of the publisher, whatever it is called."""
    if not isinstance(v, str) or not v:
        raise unfit(where, "the name of a column", v)
    return '"' + v.replace('"', '""') + '"'


def area_values(cfg, area):
    """{name: value} of an area in the config; a value that stands alone is called `code`."""
    v = (cfg.get("areas") or {}).get(area)
    return v if isinstance(v, dict) else {"code": v}


def fill(sql, cfg, area):
    """SQL with {code} or {key} replaced by the area's values. Between quotes a value can be any text; elsewhere only a number, null, true or false, or SQL that says so: `{surf: {sql: "j->>'X'"}}`."""
    values = area_values(cfg, area)
    if not values:
        return sql
    holes = re.compile(r"\{(" + "|".join(map(re.escape, map(str, values))) + r")\}")

    def put(kind):
        def value(m):
            v, where = {str(k): v for k, v in values.items()}[m[1]], f"{cfg.get('id')}: the value `{m[1]}` of the area {area}"
            if kind in ("text", "name"):
                if isinstance(v, bool) or not isinstance(v, (str, int, float)):
                    raise unfit(where, "text or a number", v)
                return inner(v) if kind == "text" else str(v).replace('"', '""')
            if isinstance(v, dict) and set(v) == {"sql"}:
                return str(v["sql"])
            if isinstance(v, (dict, list)) or not re.fullmatch(BARE, str(v), re.A | re.I):
                raise unfit(where, "a number, null, true or false, as it stands in the SQL without quotes", v)
            return str(v)
        return value

    out, at = [], 0
    for m in QUOTES.finditer(sql):
        out += [holes.sub(put(None), sql[at:m.start()]), holes.sub(put(m.lastgroup), m[0])]
        at = m.end()
    return "".join([*out, holes.sub(put(None), sql[at:])])
