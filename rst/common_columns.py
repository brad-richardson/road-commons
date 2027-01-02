"""The two columns of released volumes that publishers have under many names: `heavy_share_pct`, heavy vehicles in percent of all, and `count_year`, the year of the count behind the value.

Filled when a release writes a table, from common_columns.yaml; the tables in out/ do not change, and `extra` keeps the publisher's names. A share that cannot be right stays empty and is never cut to fit.

    uv run python -m rst.common_columns [<source> ...]     what the columns get from the tables in out/, by source, and why rows stay empty"""
import functools, pathlib, re, sys

import yaml

from . import places, provenance

FILE = pathlib.Path(__file__).with_name("common_columns.yaml")
NEW = {"heavy_share_pct": "double", "count_year": "integer"}
AFTER = "aadt_combination"  # the released column behind which the new ones stand
# How sure the share is. At most one of them on a row, the first that fits.
FLAGS = ("heavy_share_filled_in_likely", "heavy_share_estimated", "heavy_share_may_be_estimated")
NO_TRUCKS_BELOW = 1000  # vehicles a day. On a busier road a share of 0 stands for "not counted": Connecticut has it at 71,700 vehicles
NOT_STATED = "Definition not stated"


@functools.cache
def entries():
    return {k: v for k, v in yaml.safe_load(FILE.read_text(encoding="utf-8")).items() if k != "defaults"}


def sql(text):
    """extra.name -> that key of `extra` as a number."""
    return re.sub(r"\bextra\.(\w+)", r"""try_cast(extra->>'\1' as double)""", str(text))


def reasons(source):
    """{why a row has no share: SQL}, in the order in which they are asked. Rows that have nothing to work out a share from are in none of them."""
    h = entries().get(source, {}).get("heavy_share", {})
    if "percent" in h:
        value, out = sql(h["percent"]), {}
    elif "number" in h:
        value = f"100 * ({sql(h['number'])}) / nullif(aadt, 0)"
        out = {"no volume": f"({sql(h['number'])}) is not null and coalesce(aadt, 0) = 0", "of another year": f"({sql(h['number'])}) is not null and ({sql(h['when'])}) is not true" if "when" in h else "false"}
    else:
        return None, {}
    return value, out | {"not from 0 to 100": f"({value}) not between 0 and 100", "0 on a busy road": f"({value}) = 0 and aadt >= {NO_TRUCKS_BELOW}"}


def columns(source):
    """{column: SQL} over a table in out/, for every table of volumes, also of a source that the list does not have."""
    value, why_not = reasons(source)
    share = f"case when not ({' or '.join(f'coalesce({w}, false)' for w in why_not.values())}) then round({value}, 2) end" if value else "null"
    y = entries().get(source, {}).get("count_year", {})
    year = {None: "null", "year": f"case when {y.get('when', 'basis = ' + chr(39) + 'counted' + chr(39))} then year end",
            "measured_date": "case when not coalesce(list_contains(flags, 'measured_date_implausible'), false) then year(measured_date) end"}.get(y.get("from")) or f"nullif({sql(y['from'])}, 0)"
    return {"heavy_share_pct": f"({share})::double", "count_year": f"({year})::integer"}


def flags(source):
    """SQL for the list of flags of a row: `flags` of the table in out/, and one of FLAGS where there is a share that nobody may have counted."""
    h = entries().get(source, {}).get("heavy_share", {})
    if not ("percent" in h or "number" in h):
        return "flags"
    share = columns(source)["heavy_share_pct"]
    filled = f"{share} in ({', '.join(map(str, h['filled_in']))})" if h.get("filled_in") else "false"
    return (f"case when {share} is null then flags when {filled} then list_append(flags, '{FLAGS[0]}') when basis = 'estimated' or coalesce({sql(h.get('estimated', 'false'))}, false) then list_append(flags, '{FLAGS[1]}') "
            f"when basis = 'unknown' then list_append(flags, '{FLAGS[2]}') else flags end")


def without(flags_):
    """SQL for the flags as they are in out/."""
    return f"list_filter({flags_}, lambda f: f not in {FLAGS})"


def paper(source):
    """What the papers of a source say about the share: which vehicles its publisher counts, in its own words. Empty where the source gives none."""
    h = entries().get(source, {}).get("heavy_share", {})
    if not ("percent" in h or "number" in h):
        return ""
    stop = lambda s: provenance.american(s) + "." * (not s.endswith("."))  # our words in American spelling, as in all papers; the publisher's stay
    made = "The publisher's own share." if "percent" in h and " + " not in str(h["percent"]) else "Worked out from the publisher's numbers."
    what = f"Heavy vehicles are {stop(h['definition'])} The publisher's words: „{h['words']}“ ({h['read_at']})." if h.get("definition") else NOT_STATED + (f": the publisher only writes „{h['words']}“." if h.get("words") else ".")
    note = h.get("note", "")
    return " ".join(x for x in (what, made, stop(note[:1].upper() + note[1:]) if note else "") if x)


def main():
    from .convert import connect, lit
    out, con = places.folder("RST_DATA") / "out", connect()
    print("source|rows|share|" + "|".join(("no volume", "of another year", "not from 0 to 100", "0 on a busy road")) + "|" + "|".join(FLAGS) + "|count_year|years")
    for folder in sorted(out.glob("*/traffic")):
        source = folder.parent.name
        files = sorted(str(f) for f in folder.glob("*.parquet") if not f.name.startswith("._"))
        if not files or sys.argv[1:] and source not in sys.argv[1:]:
            continue
        if source not in entries():
            print(f"{source}|not in {FILE.name}")
            continue
        src, cols, why = f"read_parquet([{', '.join(map(lit, files))}], union_by_name=true)", columns(source), reasons(source)[1]
        found = [f"count(*) filter ({why.get(w, 'false')})" for w in ("no volume", "of another year", "not from 0 to 100", "0 on a busy road")]
        n, share, *rest = con.execute(f"""select count(*), count(s), {', '.join(f'sum(w{i})::bigint' for i in range(4))}, {', '.join(f"count(*) filter (list_contains(f, '{x}'))" for x in FLAGS)}, count(y), min(y), max(y)
            from (select {cols['heavy_share_pct']} as s, {cols['count_year']} as y, {flags(source)} as f, {', '.join(f"({x.removeprefix('count(*) filter ').strip()})::int as w{i}" for i, x in enumerate(found))} from {src})""").fetchone()
        print("|".join(map(str, (source, n, share, *rest[:-2], f"{rest[-2]}-{rest[-1]}" if rest[-1] else ""))), flush=True)


if __name__ == "__main__":
    main()
